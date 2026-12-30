#include "service.hpp"
#include "network_profile.hpp"
#include "../../libraries/sch/request_id.hpp"
#include "registry_generated.hpp"

#include <google/protobuf/message.h>
#include <algorithm>
#include <iostream>
#include <limits>
#include <set>
#include <stdexcept>
#include <utility>
#include <vector>

namespace yorik::sch {
// The SDH read-only projection is an implementation dependency of SCH, not
// part of its public headers or the include namespace of its IPC probes.
NetworkMaintenance::View NetworkMaintenance::view() {
    const auto s=system_monitor::read_network_profile();
    if(s.validity!=sdh::Validity::Valid) return {};
    const auto& obj=std::get<sdh::Value::Object>(s.value.data);
    return {std::get<std::string>(obj.at("phase").data),
            std::get<std::string>(obj.at("status_revision").data)};
}

namespace {
constexpr std::size_t command_wire_limit = 8192;
constexpr std::size_t ownership_notice_limit = 512;
constexpr Ns ownership_announcement_ns = 1000000000ULL;
Bindings validate(Bindings value) {
    std::set<std::string> ids{value.operator_instance, value.protection_instance,
                              value.normal_executor, value.protection_executor};
    if (ids.size() != 4) throw std::invalid_argument("SCH duplicate instance bindings");
    for (const auto& id : ids)
        if (!ycl::valid_id(id)) throw std::invalid_argument("SCH invalid instance binding");
    return value;
}
std::optional<AdapterSupervisor> validate_supervisor(
        const std::optional<NativeOwnershipConfig>& native, const Bindings& bindings) {
    if (!native || !native->supervisor) return std::nullopt;
    const auto& s = *native->supervisor;
    if (!ycl::valid_id(s.instance) || s.instance == bindings.operator_instance ||
        s.instance == bindings.protection_instance || s.instance == bindings.normal_executor ||
        s.instance == bindings.protection_executor || s.access.owner != native->web_access.owner ||
        s.access.group == native->web_access.group ||
        s.lifecycle_path.parent_path() == native->command_path.parent_path())
        throw std::invalid_argument("SCH supervisor capability must be distinct");
    return s;
}
bool known_fields(const google::protobuf::Message& msg) {
    const auto* reflection = msg.GetReflection();
    if (reflection->GetUnknownFields(msg).field_count()) return false;
    std::vector<const google::protobuf::FieldDescriptor*> fields;
    reflection->ListFields(msg, &fields);
    for (const auto* f : fields) {
        if (f->cpp_type() != google::protobuf::FieldDescriptor::CPPTYPE_MESSAGE) continue;
        if (f->is_repeated()) {
            for (int i = 0; i < reflection->FieldSize(msg, f); ++i)
                if (!known_fields(reflection->GetRepeatedMessage(msg, f, i))) return false;
        } else if (!known_fields(reflection->GetMessage(msg, f))) return false;
    }
    return true;
}
v1::State wire_state(State value) {
    switch (value) {
    case State::Queued: return v1::QUEUED;
    case State::Dispatched: return v1::DISPATCHED;
    case State::Preparing: return v1::PREPARING;
    case State::Executing: return v1::EXECUTING;
    case State::Completed: return v1::COMPLETED;
    case State::Rejected: return v1::REJECTED;
    case State::Expired: return v1::EXPIRED;
    case State::Failed: return v1::FAILED;
    case State::Cancelled: return v1::CANCELLED;
    case State::Uncertain: return v1::UNCERTAIN;
    }
    throw std::logic_error("SCH unknown state");
}
void encode_configuration(const ConfigurationValue& value,v1::ConfigurationValue* out) {
    out->set_preset_id(value.preset);
    out->set_preset_revision(value.preset_revision);
    out->set_revision(value.revision);
    out->set_request_id(value.request_id);
}
std::optional<ConfigurationValue> decode_configuration(const v1::ConfigurationValue& p) {
    const bool registered=std::any_of(registry::configuration_presets.begin(),registry::configuration_presets.end(),
        [&](const auto& value){return value.id==p.preset_id() && value.revision==p.preset_revision();});
    if (!registered ||
        !p.revision() || p.revision()>9007199254740991ULL ||
        (p.request_id()!="PROVISION" && !parse_request_id(p.request_id())))
        return std::nullopt;
    return ConfigurationValue{p.preset_id(),p.request_id(),p.preset_revision(),p.revision()};
}
void encode(const Result& value, v1::Result* out) {
    out->set_code(value.code);
    out->set_replay(value.replay);
    if (value.operation && value.operation->operational_capture) {
        if (value.operation->state==State::Preparing)
            out->set_capture_prepare_until_monotonic_ns(value.permit_until);
        else if (value.operation->state==State::Executing)
            out->set_capture_exposure_until_monotonic_ns(value.permit_until);
    } else if (value.operation && value.operation->configuration)
        out->set_configuration_permit_until_monotonic_ns(value.permit_until);
    else if (value.operation && value.operation->operational_logic)
        out->set_logical_permit_until_monotonic_ns(value.permit_until);
    else out->set_test_permit_until_monotonic_ns(value.permit_until);
    if (!value.operation) return;
    const auto& op = *value.operation;
    auto* p = out->mutable_operation();
    p->set_request_id(op.request_id); p->set_operation_id(op.operation_id);
    p->set_command_id(op.command_id);
    p->set_lane(op.lane == Lane::Normal ? v1::NORMAL : v1::PROTECTION);
    if (op.configuration) {
        auto* configuration=p->mutable_configuration();
        configuration->set_preset_id(op.configuration->preset);
        configuration->set_preset_revision(op.configuration->preset_revision);
        configuration->set_expected_revision(op.configuration->expected_revision);
        p->set_configuration_source(op.context.session);
        p->set_configuration_role(op.configuration_role==Role::Inspector?v1::INSPECTOR:v1::DEVELOPER);
        if (op.configuration_before) encode_configuration(*op.configuration_before,p->mutable_configuration_before());
        if (op.configuration_result) encode_configuration(*op.configuration_result,p->mutable_configuration_result());
    } else if (op.power) {
        p->mutable_power()->set_action(*op.power==PowerAction::Shutdown?v1::SHUTDOWN:v1::REBOOT);
    } else if (op.program) {
        auto* program=p->mutable_program();
        program->set_action(static_cast<v1::ProgramAction>(static_cast<int>(op.program->action)+1));
        program->set_expected_revision(op.program->expected_revision);
        program->set_expected_logic_instance(op.program->expected_instance);
    } else if (op.lane == Lane::Normal) {
        auto* c = p->mutable_capture();
        c->set_camera_id(op.capture.camera); c->set_preset_id(op.capture.preset);
        c->set_preset_revision(op.capture.revision);
    } else p->set_trigger(op.trigger == Trigger::Emergency ? v1::EMERGENCY : v1::PROTECTIVE);
    p->set_state(wire_state(op.state)); p->set_reason(op.reason);
    p->set_admitted_monotonic_ns(op.admitted); p->set_start_by_monotonic_ns(op.start_by);
    p->set_dispatched_monotonic_ns(op.dispatched); p->set_started_monotonic_ns(op.started);
    p->set_result_by_monotonic_ns(op.result_by); p->set_updated_monotonic_ns(op.updated);
    p->set_test_confirmation(op.test_confirmation);
    p->set_operational_logic(op.operational_logic);
    p->set_logical_confirmation(op.logical_confirmation);
    p->set_operational_capture(op.operational_capture);
    p->set_prepared_monotonic_ns(op.prepared);
    p->set_storage_operation_id(op.storage_operation);
    p->set_confirmed_unstarted(op.confirmed_unstarted);
    p->set_capture_retired(op.capture_retired);
    if (op.storage_receipt) {
        const auto& r=*op.storage_receipt;
        auto* receipt=p->mutable_storage_receipt();
        receipt->set_operation_id(r.operation); receipt->set_frame_id(r.frame);
        receipt->set_original_media_id(r.original); receipt->set_metadata_media_id(r.metadata);
        receipt->set_original_metadata_revision(r.original_revision);
        receipt->set_sidecar_metadata_revision(r.metadata_revision);
        receipt->set_committed_realtime_ns(r.committed_realtime_ns);
    }
}
bool valid_ref(const v1::OperationRef& r, Lane lane) {
    return (lane == Lane::Normal ? parse_request_id(r.request_id()).has_value() : ycl::valid_id(r.request_id()))
        && ycl::valid_id(r.operation_id()) && r.storage_operation_id().empty(); // existing TEST/logical route only
}
std::optional<OwnershipEvent> decode_event(const v1::OwnershipEvent& p) {
    OwnershipEvent e{};
    switch (p.action()) {
    case v1::REGISTER: e.action = OwnershipAction::Register; break;
    case v1::ROTATE: e.action = OwnershipAction::Rotate; break;
    case v1::BIND: e.action = OwnershipAction::Bind; break;
    case v1::SYNCHRONIZE: e.action = OwnershipAction::Synchronize; break;
    case v1::HEARTBEAT: e.action = OwnershipAction::Heartbeat; break;
    case v1::LOST: e.action = OwnershipAction::Lost; break;
    case v1::LOGOUT: e.action = OwnershipAction::Logout; break;
    case v1::TAKEOVER: e.action = OwnershipAction::Takeover; break;
    case v1::COMPLETE_TAKEOVER: e.action = OwnershipAction::Complete; break;
    case v1::RELEASE: e.action = OwnershipAction::Release; break;
    case v1::REQUEST_CONTROL: e.action = OwnershipAction::Request; break;
    default: return std::nullopt;
    }
    switch (p.role()) {
    case v1::TERMINAL_ROLE_UNSPECIFIED: e.role = Role::None; break;
    case v1::INSPECTOR: e.role = Role::Inspector; break;
    case v1::DEVELOPER: e.role = Role::Developer; break;
    case v1::OBSERVER: e.role = Role::Observer; break;
    default: return std::nullopt;
    }
    if (!ycl::valid_id(p.session_id()) || !ycl::valid_id(p.credential_epoch()))
        return std::nullopt;
    for (const auto* id : {&p.state_stream_id(), &p.control_stream_id(),
                          &p.ownership_generation(), &p.lease_id(), &p.new_credential_epoch()})
        if (!id->empty() && !ycl::valid_id(*id)) return std::nullopt;
    e.ref = {p.session_id(), p.credential_epoch(), p.state_stream_id(), p.control_stream_id()};
    e.sequence = p.adapter_sequence(); e.observed = p.observed_monotonic_ns();
    e.generation = p.ownership_generation(); e.lease = p.lease_id();
    e.new_credential = p.new_credential_epoch(); e.expires = p.session_expires_monotonic_ns();
    e.heartbeat_sequence = p.heartbeat_sequence();
    return e;
}
void encode_ownership(const OwnershipView& v, const std::string& code, bool logical_authority,
                      v1::OwnershipSnapshot* p) {
    p->set_code(code);
    switch (v.state) {
    case OwnershipState::Free: p->set_state(v1::FREE); break;
    case OwnershipState::Held: p->set_state(v1::HELD); break;
    case OwnershipState::Inhibited: p->set_state(v1::INHIBITED); break;
    case OwnershipState::TransferPending: p->set_state(v1::TRANSFER_PENDING); break;
    case OwnershipState::Reserved: p->set_state(v1::RESERVED); break;
    }
    switch (v.role) {
    case Role::None: p->set_subject_role(v1::TERMINAL_ROLE_UNSPECIFIED); break;
    case Role::Inspector: p->set_subject_role(v1::INSPECTOR); break;
    case Role::Developer: p->set_subject_role(v1::DEVELOPER); break;
    case Role::Observer: p->set_subject_role(v1::OBSERVER); break;
    }
    p->set_generation(v.generation); p->set_lease_id(v.lease);
    p->set_subject_session_id(v.subject); p->set_reason(v.reason);
    p->set_deadline_monotonic_ns(v.deadline); p->set_link_warning(v.warning);
    p->set_protection_active(v.protection); p->set_adapter_retired(v.adapter_fault);
    p->set_adapter_sequence(v.sequence); p->set_last_event_code(v.last_event_code);
    p->set_logical_authority(logical_authority);
    if (v.motion_speed_revision) {
        auto* profile=p->mutable_motion_speed();
        profile->set_revision(v.motion_speed_revision);
        profile->set_selected_percent(v.motion_speed_percent);
        for (auto speed:MotionSpeed::options) profile->add_options_percent(speed);
        profile->set_wheel_ceiling_rpm(motion::Mecanum::max_command_rpm);
    }
}
} // namespace

Service::Service(const std::filesystem::path& root, Bindings bindings, AuthorityReader reader,
                 std::uint32_t timeout, std::optional<NativeOwnershipConfig> native,
                 std::optional<SafetyIngress> safety, std::optional<LogicIngress> logic,
                 std::optional<CaptureIngress> capture, std::optional<std::filesystem::path> power_marker,
                 logger::Sink* event_sink, std::optional<MotionBindingConfig> motion)
    : bindings_(validate(std::move(bindings))), authority_(std::move(reader)),
      generation_(motion ? motion->sch_instance : ycl::uuid4()), core_(generation_, ycl::uuid4, timeout), event_sink_(event_sink),
      ownership_(native ? std::optional<Ownership>(std::in_place, ycl::uuid4, event_sink) : std::nullopt),
      supervisor_(validate_supervisor(native, bindings_)),
      safety_config_(std::move(safety)), logic_config_(std::move(logic)), capture_config_(std::move(capture)),
      cmd_(native ? native->command_path : root / "cmd.sock",
           native ? std::optional<ycl::SharedAccess>(native->web_access) : std::nullopt),
      protect_(root / "protect.sock"), exec_(root / "exec.sock"),
      protect_exec_(root / "protect-exec.sock") {
    core_.set_logger(event_sink_);
    if (static_cast<bool>(authority_) == static_cast<bool>(ownership_))
        throw std::invalid_argument("SCH requires exactly one authority owner");
    if (safety_config_) {
        const auto& s=*safety_config_;
        if (!supervisor_ || !native ||
            s.access.owner != native->web_access.owner || s.access.group == native->web_access.group ||
            s.access.group == supervisor_->access.group || s.access.group == 0 ||
            s.path.parent_path() == root || s.path.parent_path() == native->command_path.parent_path() ||
            s.path.parent_path() == supervisor_->lifecycle_path.parent_path())
            throw std::invalid_argument("Invalid SSM capability");
        safety_router_ = std::make_unique<ycl::LocalRouter>(s.path,s.access);
    }
    if (logic_config_) {
        const auto& l=*logic_config_;
        if (!supervisor_ || !native || !safety_config_ ||
            l.access.owner!=native->web_access.owner || !l.access.group ||
            l.access.group==native->web_access.group || l.access.group==supervisor_->access.group ||
            l.access.group==safety_config_->access.group ||
            l.path.parent_path()==root || l.path.parent_path()==native->command_path.parent_path() ||
            l.path.parent_path()==supervisor_->lifecycle_path.parent_path() ||
            l.path.parent_path()==safety_config_->path.parent_path())
            throw std::invalid_argument("Invalid Robot Logic capability");
        logic_router_=std::make_unique<ycl::LocalRouter>(l.path,l.access);
    }
    if (capture_config_) {
        const auto& c=*capture_config_;
        if (!logic_config_ || !safety_config_ || !supervisor_ || !native ||
            c.access.owner!=native->web_access.owner || !c.access.group ||
            c.access.group==native->web_access.group || c.access.group==supervisor_->access.group ||
            c.access.group==safety_config_->access.group || c.access.group==logic_config_->access.group ||
            c.path.parent_path()==root || c.path.parent_path()==native->command_path.parent_path() ||
            c.path.parent_path()==supervisor_->lifecycle_path.parent_path() ||
            c.path.parent_path()==safety_config_->path.parent_path() ||
            c.path.parent_path()==logic_config_->path.parent_path())
            throw std::invalid_argument("Invalid Vision capture capability");
        capture_router_=std::make_unique<ycl::LocalRouter>(c.path,c.access);
        capture_notice_=std::make_unique<ycl::LocalPublisher>(c.path.parent_path()/"work.sock",c.access);
    }
    if (power_marker) {
        if (!capture_config_ || *power_marker!=root/"power.fence")
            throw std::invalid_argument("Invalid bench power configuration");
        power_executor_.emplace(*power_marker);
        if(root=="/run/yorik-sch/private") network_.emplace(root/"network.fence");
        if (power_executor_->fenced()) core_.restore_power_fence();
    }
    if (supervisor_)
        admin_ = std::make_unique<ycl::LocalRouter>(supervisor_->lifecycle_path, supervisor_->access);
    if (motion) {
#ifdef YORIK_SCH_ISOLATED_MOTION_PROBE
        // This translation unit is separately compiled only for the disposable
        // fake-port probe. It must not open production capability endpoints.
        if (safety_config_ || logic_config_ || capture_config_ || power_marker ||
            root.parent_path().parent_path()!="/run" ||
            root.parent_path().filename().string().rfind("yr-sch-",0)!=0 ||
            root.filename()!="sch-private")
            throw std::invalid_argument("Isolated TEST Motion probe required");
        qualification_until_=ycl::monotonic_ns()+60000000000ULL;
        if (!supervisor_ || !native ||
#else
        if (!supervisor_ || !native || !safety_config_ || !logic_config_ ||
#endif
            !ycl::valid_id(generation_) || !ycl::valid_id(motion->motion_instance) ||
            generation_==motion->motion_instance || !motion->factory)
            throw std::invalid_argument("Invalid Motion binding");
        motion_telemetry_only_=motion->telemetry_only;
        // Explicit control binding uses the profile-linked commissioning turn ceiling; not a
        // loaded-motion qualification or authorization to arm.
        if (!motion_telemetry_only_ && logic_config_)
            configured_yaw_radps_=MotionSpeed::turn_max_radps;
        motion_=std::make_unique<MotionOwner>(generation_,motion->motion_instance,std::move(motion->factory));
    }
    if (native)
        ownership_notice_ = std::make_unique<ycl::LocalPublisher>(
            native->command_path.parent_path() / "ownership.sock", native->web_access);
}

Service::ObservedOwnership Service::observe_ownership(Ns now) {
    auto view = ownership_->view(now);
    view.power_available=power_executor_.has_value();
    view.power_block_reason=power_block(now);
    // Installed telemetry-only owner and isolated historic TEST probe do
    // not advertise a live configuration capability.
    if (motion_ && !motion_telemetry_only_ && logic_config_) {
        view.motion_speed_revision=motion_speed_.revision();
        view.motion_speed_percent=motion_speed_.selected_percent();
    }
    if (const auto& op=core_.power_operation()) {
        view.power_request_id=op->request_id; view.power_state=op->state; view.power_reason=op->reason;
    }
    const bool logical = ownership_->authority(now).role != Role::None;
    const auto revision = ownership_revision_.observe(view, logical, notice_active(), notice_instance());
    return {view, logical, revision};
}
void Service::publish_ownership_if_due() {
    if (!ownership_) return;
    reconcile_ownership();
    const auto now = ycl::monotonic_ns();
    const auto observed = observe_ownership(now);
    if (!ownership_notice_ ||
        (published_ownership_revision_ == observed.revision && published_capture_revision_ == core_.capture_revision() && now < next_ownership_announcement_))
        return;
    if (ownership_notice_sequence_ == std::numeric_limits<std::uint64_t>::max())
        throw std::overflow_error("Ownership notice sequence exhausted");
    v1::OwnershipNotice notice;
    notice.set_protocol_version(ycl::version);
    notice.set_sch_generation(generation_);
    notice.set_adapter_instance(notice_instance());
    notice.set_adapter_active(notice_active());
    notice.set_namespace_id(logic_config_ ? "LIVE" : "TEST");
    notice.set_ownership_revision(observed.revision);
    notice.set_capture_revision(core_.capture_revision());
    notice.set_publication_sequence(++ownership_notice_sequence_);
    notice.set_published_monotonic_ns(now);
    std::string bytes;
    if (!notice.SerializeToString(&bytes) || bytes.size() > ownership_notice_limit)
        throw std::logic_error("Ownership notice budget");
    try {
        ownership_notice_->publish(bytes);  // existing nonblocking YCL PUB
    } catch (const ycl::Error& error) {
        // Visibility channel loss cannot stop SCH's command/protection lanes.
        // No false announcement or reconnect loop; the reader detects silence.
        std::cerr << "SCH_OWNERSHIP_NOTICE_UNAVAILABLE " << error.what() << '\n';
        ownership_notice_.reset();
        return;
    }
    published_ownership_revision_ = observed.revision;
    published_capture_revision_ = core_.capture_revision();
    next_ownership_announcement_ = now + ownership_announcement_ns;
}

void Service::publish_capture_if_due() {
    if (!capture_notice_) return;
    const auto now=ycl::monotonic_ns();
    const auto pending=core_.capture_work_pending();
    const bool evidence=capture_active_ && logic_ready(now) && diagnostic_manual_idle_ && safety_.capture_allowed(now);
    if (now<next_capture_notice_ && capture_notice_instance_==capture_instance_ &&
        capture_notice_active_==capture_active_ && capture_notice_pending_==pending &&
        capture_notice_evidence_==evidence) return;
    if (capture_notice_sequence_==std::numeric_limits<Ns>::max()) throw std::overflow_error("Capture notice sequence");
    v1::CaptureNotice notice;
    notice.set_protocol_version(ycl::version); notice.set_sch_generation(generation_);
    notice.set_instance(capture_instance_); notice.set_active(capture_active_);
    notice.set_sequence(++capture_notice_sequence_); notice.set_published_monotonic_ns(now);
    notice.set_work_pending(pending); notice.set_evidence_current(evidence);
    std::string bytes;
    if (!notice.SerializeToString(&bytes) || bytes.size()>ownership_notice_limit)
        throw std::logic_error("Capture notice budget");
    try { capture_notice_->publish(bytes); }
    catch (const ycl::Error& error) {
        std::cerr << "SCH_CAPTURE_NOTICE_UNAVAILABLE " << error.what() << '\n';
        capture_notice_.reset(); // no grants are carried here; other lanes unaffected
        return;
    }
    capture_notice_instance_=capture_instance_; capture_notice_active_=capture_active_;
    capture_notice_pending_=pending; capture_notice_evidence_=evidence;
    next_capture_notice_=now+ownership_announcement_ns;
}

void Service::reconcile_ownership() {
    if (!ownership_) return;
    const auto d = core_.diagnostics();
    if (d.protective_latched || d.emergency_latched || core_.power_fenced()) ownership_->inhibit();
    ownership_->advance(ycl::monotonic_ns());
}

bool Service::logic_ready(Ns now) const {
    return logic_active_ && logic_observed_ && now>=logic_observed_ && now-logic_observed_<3000000000ULL;
}

// NetworkMaintenance::fenced() may reconcile a settled root revision.
MotionPolicy Service::motion_policy(Ns now) {
    const auto d=core_.diagnostics();
    MotionPolicy policy;
    // IDLE is independent of the selected future program (MAN/AUTO).
    // Only the fresh native Logic owner can assert this state.
    policy.manual=logic_ready(now) && program_idle_;
    policy.evidence_until=safety_.motion_deadline(now);
    policy.limits=motion_speed_.limits(configured_yaw_radps_);
    policy.inhibited=d.protective_latched || d.emergency_latched ||
        core_.power_fenced() || !safety_active_ || !adapter_active_ ||
        core_.program_motion_transition_pending() || (network_ && network_->fenced());
#ifdef YORIK_SCH_ISOLATED_MOTION_PROBE
    // Compiled exclusively into sch_motion_ingress_probe (no device library).
    // Synthetic policy for testing the real owner/typed routing, not a SSM
    // implementation or a hardware permit. Normal lease and stop fences apply.
    policy.manual=true;
    policy.inhibited=d.protective_latched || d.emergency_latched ||
        core_.power_fenced() || !adapter_active_;
    policy.evidence_until=qualification_until_;
    policy.limits={0.25,0.65,30};
#endif
    // Speed selection is not a drive permit. The telemetry-only binding
    // independently denies any motion, regardless of other policy inputs.
    if (motion_telemetry_only_) {
        policy.inhibited=true;
        policy.evidence_until=0;
    }
    return policy;
}

void Service::advance_motion(Ns now) {
    if (!motion_) return;
    const auto d=core_.diagnostics();
    const bool protection=d.protective_latched || d.emergency_latched;
    if (protection && !motion_protection_latched_) motion_->protect(now);
    motion_protection_latched_=protection;
    motion_->advance_background(now,[&] {
        auto authority=read_authority();
        return std::pair{std::move(authority),motion_policy(now)};
    });
}

std::string Service::power_block(Ns now) const {
    if (!power_executor_) return "POWER_DISABLED";
    if (core_.power_fenced()) return "POWER_FENCED";
    if (!logic_ready(now) || !program_idle_) return "PROGRAM_NOT_IDLE";
    if (core_.unsettled_normal()) return "OPERATIONS_PENDING";
    if (!safety_.storage_settled(now)) return "STORAGE_UNSETTLED_OR_STALE";
    return {};
}
void Service::advance_power(Ns now) {
    if (!power_executor_ || !core_.power_operation()) return;
    const auto& op=*core_.power_operation();
    const auto previous=op.state;
    if (op.state==State::Preparing) {
        if (now>=op.result_by) {
            core_.power_result(State::Failed,"POWER_STORAGE_UNCONFIRMED",now);
        } else if (logic_ready(now) && program_idle_ && !core_.unsettled_normal() &&
                   safety_.storage_settled(now,op.admitted)) {
            const bool evidence=power_motion_evidence(now);
            if (!power_motion_wait_complete(op.admitted,now,evidence)) return;
            if (!evidence) {
                // Power admission already fenced motion. OS shutdown retires
                // the CAN owner even when DJI cannot provide stop evidence.
                std::cerr << "SCH_POWER " << op.request_id << " POWER_MOTION_UNCONFIRMED\n";
                if (event_sink_) event_sink_->offer({now,logger::Severity::Critical,logger::Phase::Uncertain,
                    logger::Role::System,"SCH_SYSTEM_POWER","POWER_MOTION_UNCONFIRMED",op.request_id,op.operation_id});
            }
            if (power_executor_->start(*op.power)) core_.power_started(now);
            else core_.power_result(State::Failed,"OS_REQUEST_NOT_STARTED",now);
        }
    } else if (op.state==State::Executing) {
        if (const auto result=power_executor_->poll())
            core_.power_result(*result?State::Completed:State::Uncertain,
                *result?"OS_REQUEST_ACCEPTED":"OS_REQUEST_UNCONFIRMED",now);
        else if (now>=op.result_by) {
            power_executor_->cancel_wait();
            core_.power_result(State::Uncertain,"OS_REQUEST_UNCONFIRMED",now);
        }
    } else if (op.state==State::Uncertain) {
        // Reap a timed-out child if it exits; never revise or retry an uncertain call.
        power_executor_->poll();
    }
    if (op.state!=previous)
        std::cerr << "SCH_POWER " << op.request_id << " " << op.reason << '\n';
}

Authority Service::read_authority() {
    if (ownership_) {
        reconcile_ownership();
        auto a = ownership_->authority(ycl::monotonic_ns());
        a.logic_ready=logic_ready(ycl::monotonic_ns());
        a.logic_instance=logic_instance_;
        a.power_ready=power_block(ycl::monotonic_ns()).empty();
        a.program_idle=a.logic_ready && program_idle_;
        a.program_motion_settled=!motion_ || motion_telemetry_only_ || motion_settled(ycl::monotonic_ns());
        if (capture_config_) {
            if (capture_active_) a.capture_instance=capture_instance_;
            a.manual=a.logic_ready && diagnostic_manual_idle_;
            // SSM observed actual provider ownership and writer readiness.
            a.configuration=capture_active_?configuration_:std::nullopt;
            a.capture_ready=capture_active_ && a.configuration.has_value();
            a.safety_allows_capture=safety_.capture_allowed(ycl::monotonic_ns());
            if (a.configuration)
                a.ready_profile={"CAM01",a.configuration->preset,a.configuration->preset_revision};
        }
        // Explicit TEST qualification, never a physical permit. R02.E/F must
        // supply independent protection and actual readiness before actuation.
        if (!supervisor_ && a.role != Role::None) {
            a.manual = true; a.capture_ready = true; a.safety_allows_capture = true;
            a.ready_profile = {"CAM01", "TEST_PROFILE", 1};
        }
        return a;
    }
    // Invalid/missing provider is not readiness. Do not retain a last-good grant.
    try { return authority_(); }
    catch (...) { return {}; }
}
v1::Reply Service::respond(const v1::Request& req, Channel ch, Ns now) {
    const auto& h = req.header();
    auto code = ycl::validate_request_header(h, generation_, now);
    v1::Reply reply;
    auto finish = [&](ycl::v1::ResultCode result, const char* error = "") {
        *reply.mutable_header() = ycl::make_reply_header(h, generation_, result);
        if (result != ycl::v1::OK) {
            ++protocol_rejected_;
            reply.clear_payload(); reply.clear_namespace_id(); reply.set_error_code(error);
        } else reply.set_namespace_id(logic_config_ ? "LIVE" : "TEST");
        return reply;
    };
    if (code != ycl::v1::OK) return finish(code);
    if (!known_fields(req)) return finish(ycl::v1::INVALID_REQUEST, "UNKNOWN_FIELDS");
    if (supervisor_ && ch == Channel::Cmd && !adapter_active_)
        return finish(ycl::v1::INVALID_REQUEST, "ADAPTER_INACTIVE");
    if (ch == Channel::Safety && !safety_active_)
        return finish(ycl::v1::INVALID_REQUEST, "SSM_INACTIVE");
    if (ch==Channel::Logic && !logic_active_) return finish(ycl::v1::INVALID_REQUEST,"LOGIC_INACTIVE");
    if (ch==Channel::Camera && !capture_active_) return finish(ycl::v1::INVALID_REQUEST,"VISION_INACTIVE");
    const auto& source = ch==Channel::Camera ? capture_instance_ : ch==Channel::Logic ? logic_instance_ : ch == Channel::Safety ? safety_instance_ :
                         ch == Channel::Admin ? supervisor_->instance :
                         ch == Channel::Cmd ? (supervisor_ ? adapter_instance_ : bindings_.operator_instance) :
                         ch == Channel::Protect ? bindings_.protection_instance :
                         ch == Channel::Exec ? bindings_.normal_executor : bindings_.protection_executor;
    if (source != h.source_instance_id()) return finish(ycl::v1::INVALID_REQUEST, "INSTANCE_FENCE");
    if (ch == Channel::Admin && req.has_adapter_lifecycle()) {
        now = ycl::monotonic_ns();
        if (now >= h.deadline_monotonic_ns()) return finish(ycl::v1::DEADLINE_EXPIRED);
        const auto& action = req.adapter_lifecycle();
        if (action.action() == v1::ADAPTER_STATUS) {
            if (!action.expected_adapter_instance().empty())
                return finish(ycl::v1::INVALID_REQUEST, "INVALID_STATUS_QUERY");
        } else {
            if (!h.has_expected_worker_generation())
                return finish(ycl::v1::INVALID_REQUEST, "GENERATION_REQUIRED");
            if (action.expected_adapter_instance() != adapter_instance_)
                return finish(ycl::v1::INVALID_REQUEST, "ADAPTER_FENCE");
            if (action.action() == v1::ADAPTER_ACTIVATE && !adapter_active_) {
                // Only the external trusted supervisor may confirm the former
                // process has stopped. A new instance never inherits sessions.
                adapter_instance_ = ycl::uuid4();
                ownership_.emplace(ycl::uuid4, event_sink_);
                adapter_active_ = true;
            } else if (action.action() == v1::ADAPTER_RETIRE && adapter_active_) {
                adapter_active_ = false;
                ownership_.emplace(ycl::uuid4, event_sink_);
            } else return finish(ycl::v1::INVALID_REQUEST, "ADAPTER_TRANSITION_DENIED");
        }
        reconcile_ownership();
        auto* status = reply.mutable_adapter_status();
        status->set_adapter_instance(adapter_instance_);
        status->set_active(adapter_active_);
        status->set_adapter_fault(ownership_->view(now).adapter_fault);
        return finish(ycl::v1::OK);
    }
    if (ch == Channel::Admin && req.has_safety_lifecycle()) {
        if (!safety_config_) return finish(ycl::v1::INVALID_REQUEST, "SSM_NOT_CONFIGURED");
        now = ycl::monotonic_ns();
        if (now >= h.deadline_monotonic_ns()) return finish(ycl::v1::DEADLINE_EXPIRED);
        const auto& action = req.safety_lifecycle();
        if (action.action() == v1::ADAPTER_STATUS) {
            if (!action.expected_instance().empty())
                return finish(ycl::v1::INVALID_REQUEST, "INVALID_STATUS_QUERY");
        } else {
            if (!h.has_expected_worker_generation())
                return finish(ycl::v1::INVALID_REQUEST, "GENERATION_REQUIRED");
            if (action.expected_instance() != safety_instance_)
                return finish(ycl::v1::INVALID_REQUEST, "SSM_INSTANCE_FENCE");
            if (action.action() == v1::ADAPTER_ACTIVATE && !safety_active_) {
                safety_instance_ = ycl::uuid4();
                safety_active_ = true;
            } else if (action.action() == v1::ADAPTER_RETIRE && safety_active_) {
                safety_active_ = false;
            } else return finish(ycl::v1::INVALID_REQUEST, "SSM_TRANSITION_DENIED");
            // An observation never survives retirement or instance rotation.
            safety_ = SafetyFence{};
        }
        auto* status = reply.mutable_safety_status();
        status->set_instance(safety_instance_);
        status->set_active(safety_active_);
        return finish(ycl::v1::OK);
    }
    if (ch==Channel::Admin && req.has_logic_lifecycle()) {
        if (!logic_config_) return finish(ycl::v1::INVALID_REQUEST,"LOGIC_NOT_CONFIGURED");
        now=ycl::monotonic_ns();
        if (now>=h.deadline_monotonic_ns()) return finish(ycl::v1::DEADLINE_EXPIRED);
        const auto& a=req.logic_lifecycle();
        if (a.action()==v1::ADAPTER_STATUS) {
            if (!a.expected_instance().empty()) return finish(ycl::v1::INVALID_REQUEST,"INVALID_STATUS_QUERY");
        } else {
            if (!h.has_expected_worker_generation() || a.expected_instance()!=logic_instance_)
                return finish(ycl::v1::INVALID_REQUEST,"LOGIC_INSTANCE_FENCE");
            // Retirement is a trusted supervisor assertion that the old process has stopped.
            if (a.action()==v1::ADAPTER_ACTIVATE && !logic_active_) {
                logic_instance_=ycl::uuid4(); logic_active_=true;
            } else if (a.action()==v1::ADAPTER_RETIRE && logic_active_) {
                logic_active_=false;
            } else return finish(ycl::v1::INVALID_REQUEST,"LOGIC_TRANSITION_DENIED");
            logic_observed_=logic_sequence_=0; diagnostic_manual_idle_=false; program_idle_=false;
            core_.advance(read_authority(),now);
            if (!logic_active_) core_.retire_logic(logic_instance_,now);
        }
        auto* status=reply.mutable_logic_status();
        status->set_instance(logic_instance_); status->set_active(logic_active_); status->set_ready(logic_ready(now));
        return finish(ycl::v1::OK);
    }
    if (ch==Channel::Admin && req.has_capture_lifecycle()) {
        if (!capture_config_) return finish(ycl::v1::INVALID_REQUEST,"VISION_NOT_CONFIGURED");
        now=ycl::monotonic_ns();
        if (now>=h.deadline_monotonic_ns()) return finish(ycl::v1::DEADLINE_EXPIRED);
        const auto& a=req.capture_lifecycle();
        if (a.action()==v1::ADAPTER_STATUS) {
            if (!a.expected_instance().empty()) return finish(ycl::v1::INVALID_REQUEST,"INVALID_STATUS_QUERY");
        } else {
            if (!h.has_expected_worker_generation() || a.expected_instance()!=capture_instance_)
                return finish(ycl::v1::INVALID_REQUEST,"VISION_INSTANCE_FENCE");
            if (a.action()==v1::ADAPTER_ACTIVATE && !capture_active_) {
                capture_instance_=ycl::uuid4(); capture_active_=true; configuration_.reset(); configuration_observed_=false;
            } else if (a.action()==v1::ADAPTER_RETIRE && capture_active_) {
                // Supervisor certifies that the old native owner has exited.
                capture_active_=false; configuration_.reset(); configuration_observed_=false;
                core_.advance(read_authority(),now);
                core_.retire_capture(capture_instance_,now);
            } else return finish(ycl::v1::INVALID_REQUEST,"VISION_TRANSITION_DENIED");
        }
        auto* status=reply.mutable_capture_status();
        status->set_instance(capture_instance_); status->set_active(capture_active_);
        return finish(ycl::v1::OK);
    }
    if (req.has_health()) {
        reply.mutable_health();
        return finish(ycl::v1::OK);
    }
    if (!h.has_expected_worker_generation())
        return finish(ycl::v1::INVALID_REQUEST, "GENERATION_REQUIRED");
    if (ch == Channel::Safety) {
        if (!req.has_safety_restriction())
            return finish(ycl::v1::INVALID_REQUEST,"ENDPOINT_PAYLOAD_DENIED");
        const auto& r=req.safety_restriction();
        const auto observed=ycl::monotonic_ns();
        if (observed >= h.deadline_monotonic_ns()) return finish(ycl::v1::DEADLINE_EXPIRED);
        if (!safety_.receive(r.sequence(),r.observed_monotonic_ns(),
                v1::SafetyRestriction_Cause_Name(r.cause()),observed,r.diagnostic_capture_evidence_until_monotonic_ns(),
                r.storage_settled_observation_ns(),r.storage_settled_until_ns(),
                r.motion_evidence_until_ns()))
            return finish(ycl::v1::INVALID_REQUEST,"SAFETY_FENCE");
        reply.mutable_safety_receipt()->set_sequence(r.sequence());
        return finish(ycl::v1::OK);
    }
    if (ch==Channel::Logic && req.has_logic_pulse()) {
        now=ycl::monotonic_ns();
        const auto& p=req.logic_pulse();
        if (now>=h.deadline_monotonic_ns()) return finish(ycl::v1::DEADLINE_EXPIRED);
        if ((logic_observed_ && !logic_ready(now)) || !p.sequence() || p.sequence()<=logic_sequence_ ||
            !p.observed_monotonic_ns() || p.observed_monotonic_ns()<=logic_observed_ ||
            p.observed_monotonic_ns()>now || now-p.observed_monotonic_ns()>=3000000000ULL)
            return finish(ycl::v1::INVALID_REQUEST,"LOGIC_PULSE_FENCE");
        logic_sequence_=p.sequence(); logic_observed_=p.observed_monotonic_ns();
        diagnostic_manual_idle_=p.diagnostic_manual_idle(); program_idle_=p.program_idle();
        reply.mutable_logic_receipt()->set_sequence(logic_sequence_);
        return finish(ycl::v1::OK);
    }
    // Real logical program only. Physical commands require their separately
    // implemented executors and applicable restrictions, never a fixture.
    if (supervisor_) {
        const bool cmd_ok=ch==Channel::Cmd && (req.has_ownership_event() || req.has_ownership_query() ||
            req.has_registry() || req.has_diagnostics() || req.has_motion_input() || req.has_motion_speed_select() || req.has_motion_fault_reset() ||
            (logic_config_ && ((req.has_submit() && (req.submit().has_program() ||
                (capture_config_ && (req.submit().has_capture() || req.submit().has_configuration())) || (power_executor_ && req.submit().has_power()) || (network_ && req.submit().has_network()))) || req.has_lookup())));
        const bool logic_ok=ch==Channel::Logic && (req.has_program_guard() || req.has_claim() ||
            req.has_begin() || req.has_report());
        const bool camera_ok=ch==Channel::Camera && (req.has_claim() || req.has_capture_prepare() ||
            req.has_begin() || req.has_capture_report() || req.has_lookup() ||
            req.has_configuration_observe() || req.has_configuration_begin() || req.has_configuration_report());
        if (!cmd_ok && !logic_ok && !camera_ok) return finish(ycl::v1::INVALID_REQUEST,"LOGICAL_ONLY");
    }
    const bool protective = ch == Channel::Protect || ch == Channel::ProtectExec;
    // No lease or authority-provider dependency for the protective lanes.
    const auto authority = protective ? Authority{} : read_authority();
    // Refresh the clock after reading external facts, before any mutation.
    now = ycl::monotonic_ns();
    if (now >= h.deadline_monotonic_ns()) return finish(ycl::v1::DEADLINE_EXPIRED);
    if (protective) core_.advance_protection(now);
    else core_.advance(authority, now);
    if (ch == Channel::Cmd && ownership_ && (req.has_ownership_event() || req.has_ownership_query())) {
        std::string result = "OK";
        if (req.has_ownership_event()) {
            auto event = decode_event(req.ownership_event());
            if (!event) return finish(ycl::v1::INVALID_REQUEST, "INVALID_OWNERSHIP_EVENT");
            result = ownership_->apply(*event, now);
            core_.advance(read_authority(), ycl::monotonic_ns());
        }
        const auto observed = observe_ownership(ycl::monotonic_ns());
        encode_ownership(observed.view, result, observed.logical, reply.mutable_ownership());
        reply.mutable_ownership()->set_ownership_revision(observed.revision);
        reply.mutable_ownership()->set_power_available(observed.view.power_available);
        reply.mutable_ownership()->set_power_block_reason(observed.view.power_block_reason);
        if (const auto& op=core_.power_operation()) {
            v1::Result result; encode(core_.status(Lane::Normal,op->request_id),&result);
            *reply.mutable_ownership()->mutable_power_operation()=result.operation();
        }
    } else if (ch == Channel::Cmd && req.has_motion_speed_select()) {
        const auto& m=req.motion_speed_select();
        if (!m.has_context() || !ycl::valid_id(m.context().session_id()) ||
            !ycl::valid_id(m.context().lease_id()) || !ycl::valid_id(m.context().epoch()) ||
            !ycl::valid_id(m.credential_epoch()) || !ycl::valid_id(m.state_stream_id()) ||
            !ycl::valid_id(m.control_stream_id()))
            return finish(ycl::v1::INVALID_REQUEST,"INVALID_MOTION_SPEED_INPUT");
        if (!supervisor_ || !ownership_ || !motion_ || !logic_config_ || motion_telemetry_only_)
            return finish(ycl::v1::INVALID_REQUEST,"MOTION_NOT_CONFIGURED");
        const Context context{m.context().session_id(),m.context().lease_id(),m.context().epoch()};
        const SessionRef ref{context.session,m.credential_epoch(),m.state_stream_id(),m.control_stream_id()};
        const bool current=ownership_->matches_motion_source(ref,context,now) &&
            authority.context==context && authority.expires>now &&
            (authority.role==Role::Inspector || authority.role==Role::Developer);
        const auto policy=motion_policy(now);
        const bool configurable=current && policy.manual && !policy.inhibited &&
            !core_.unsettled_normal() && !(network_ && network_->fenced()) && motion_->configuration_idle(now);
        // This is configuration, not motion admission. No motion-specific
        // readiness or STOP evidence required; retain all authority fences.
        const auto checked=ycl::monotonic_ns();
        if (checked>=h.deadline_monotonic_ns()) return finish(ycl::v1::DEADLINE_EXPIRED);
        reply.mutable_motion_speed_receipt()->set_code(motion_speed_.select(
            m.max_speed_percent(),m.expected_revision(),current && authority.expires>checked &&
                ownership_->matches_motion_source(ref,context,checked),
            configurable && logic_ready(checked) && program_idle_ && motion_->configuration_idle(checked)));
    } else if (ch == Channel::Cmd && req.has_motion_fault_reset()) {
        const auto& m=req.motion_fault_reset();
        if (!m.has_context() || !ycl::valid_id(m.context().session_id()) ||
            !ycl::valid_id(m.context().lease_id()) || !ycl::valid_id(m.context().epoch()) ||
            !ycl::valid_id(m.credential_epoch()) || !ycl::valid_id(m.state_stream_id()) ||
            !ycl::valid_id(m.control_stream_id()))
            return finish(ycl::v1::INVALID_REQUEST,"INVALID_MOTION_RESET_INPUT");
        if (!supervisor_ || !ownership_ || !motion_ || motion_telemetry_only_)
            return finish(ycl::v1::INVALID_REQUEST,"MOTION_NOT_CONFIGURED");
        const Context context{m.context().session_id(),m.context().lease_id(),m.context().epoch()};
        const SessionRef ref{context.session,m.credential_epoch(),m.state_stream_id(),m.control_stream_id()};
        auto policy=motion_policy(now);
        const auto checked=ycl::monotonic_ns();
        if (checked>=h.deadline_monotonic_ns()) return finish(ycl::v1::DEADLINE_EXPIRED);
        if (h.deadline_monotonic_ns()-checked>100000000ULL)
            return finish(ycl::v1::INVALID_REQUEST,"INVALID_MOTION_RESET_INPUT");
        const bool current=ownership_->matches_motion_source(ref,context,checked) &&
            authority.context==context && authority.expires>checked &&
            (authority.role==Role::Inspector || authority.role==Role::Developer);
        // Owner and worker recheck stopped evidence; admission is not a
        // physical outcome. Do not wait, retry, or Arm on this request.
        const char* result=!current?"MOTION_CONTEXT_FENCE":
            motion_->reset_fault(context,authority,policy,h.deadline_monotonic_ns(),checked)?
                "ADMITTED":"MOTION_RESET_NOT_READY";
        reply.mutable_motion_fault_reset_receipt()->set_code(result);
    } else if (ch == Channel::Cmd && req.has_motion_input()) {
        // This is the existing Web capability, not a new socket or command
        // registry entry. No authority or policy fields are accepted here.
        const auto& m=req.motion_input();
        if (!m.has_context() || !ycl::valid_id(m.context().session_id()) ||
            !ycl::valid_id(m.context().lease_id()) || !ycl::valid_id(m.context().epoch()) ||
            !ycl::valid_id(m.credential_epoch()) || !ycl::valid_id(m.state_stream_id()) ||
            !ycl::valid_id(m.control_stream_id()) ||
            (!m.has_axes() && !m.has_release()) ||
            (m.has_axes() && (!m.axes().has_drive() || !m.axes().has_slide() || !m.axes().has_turn())))
            return finish(ycl::v1::INVALID_REQUEST,"INVALID_MOTION_INPUT");
        if (!supervisor_ || !ownership_ || !motion_)
            return finish(ycl::v1::INVALID_REQUEST,"MOTION_NOT_CONFIGURED");
        const Context context{m.context().session_id(),m.context().lease_id(),m.context().epoch()};
        const SessionRef ref{context.session,m.credential_epoch(),m.state_stream_id(),m.control_stream_id()};
        const bool current=ownership_->matches_motion_source(ref,context,now);
        MotionInput input{context,m.gesture(),0,m.issued_monotonic_ns(),h.deadline_monotonic_ns()};
        if (m.has_axes()) {
            input.sequence=m.axes().sequence();
            input.drive=m.axes().drive(); input.slide=m.axes().slide(); input.turn=m.axes().turn();
        }
        if (m.has_release()) {
            input.release=true;
            input.sequence=m.release().sequence();
        }
        reply.mutable_motion_input_receipt()->set_code(
            admit_motion_input(*motion_,input,authority,motion_policy(now),current,now));
    } else if (ch == Channel::Cmd && req.has_registry()) {
        auto* r = reply.mutable_registry();
        r->set_revision(registry::revision); r->set_canonical_json(registry::json);
    } else if (ch == Channel::Cmd && req.has_diagnostics()) {
        const auto d = core_.diagnostics();
        auto* p = reply.mutable_diagnostics();
        p->set_admitted(d.admitted); p->set_rejected(d.rejected); p->set_dispatched(d.dispatched);
        p->set_begun(d.begun); p->set_completed(d.completed); p->set_expired(d.expired);
        p->set_uncertain(d.uncertain); p->set_overflow(d.overflow);
        p->set_queued(static_cast<std::uint32_t>(d.queued)); p->set_retained(static_cast<std::uint32_t>(d.retained));
        p->set_protective_latched(d.protective_latched); p->set_emergency_latched(d.emergency_latched);
        p->set_safety_restriction(safety_.status(now));
        p->set_normal_active(d.normal_active); p->set_malformed(malformed_);
        p->set_reply_unavailable(reply_unavailable_); p->set_protocol_rejected(protocol_rejected_);
        if (motion_) {
            const auto snapshot=motion_->snapshot(now);
            const auto& v=snapshot.bridge;
            const auto& e=v.evidence;
            const auto observed=ycl::monotonic_ns();
            const bool fresh=e.esc_fresh && e.measured && e.measured<=observed &&
                observed-e.measured<MotionLane::ttl;
            auto* m=p->mutable_motion();
            m->set_target_instance(e.instance);
            m->set_phase(bridge_phase_name(e.phase));
            m->set_active(v.active); m->set_stop_required(v.stop_required);
            m->set_bridge_fault(v.fault); m->set_target_healthy(e.healthy);
            const bool control_fresh=e.observed && e.observed<=observed && observed-e.observed<MotionLane::ttl;
            m->set_feedback_fresh(fresh); m->set_target_ready(e.ready && e.running && e.healthy && control_fresh && !v.fault);
            m->set_enabled(e.enabled); m->set_stop_observed(e.stop_observed && fresh);
            m->set_esc_measured_monotonic_ns(e.measured);
            m->set_stationary_since_monotonic_ns(e.stationary_since);
            m->set_stop_requested_monotonic_ns(e.stop_requested);
            m->set_settled(snapshot.settled && fresh);
        }
    } else if (ch == Channel::Cmd && req.has_submit()) {
        const auto& s = req.submit();
        if (s.registry_revision() != registry::revision)
            return finish(ycl::v1::INVALID_REQUEST, "REGISTRY_MISMATCH");
        if (!parse_request_id(s.request_id()) || !s.has_context() || (!s.has_capture() && !s.has_program() && !s.has_power() && !s.has_configuration() && !s.has_network()) ||
            !ycl::valid_id(s.context().session_id()) || !ycl::valid_id(s.context().lease_id()) ||
            !ycl::valid_id(s.context().epoch()))
            return finish(ycl::v1::INVALID_REQUEST, "INVALID_IDENTITY");
        const Context context{s.context().session_id(),s.context().lease_id(),s.context().epoch()};
        if (s.has_network()) {
            const auto identity=parse_request_id(s.request_id());
            const auto d=core_.diagnostics();
            std::string code="NETWORK_AUTHORITY_DENIED";
            if(network_ && s.command_id()=="network.profile" && identity &&
               (s.network().action()==v1::NetworkMaintenanceRequest::SWITCH ||
                s.network().action()==v1::NetworkMaintenanceRequest::CONFIRM) &&
               identity->generation==generation_ && identity->start_by==s.start_by_monotonic_ns() &&
               identity->start_by>now && identity->start_by-now<=5000000000ULL &&
               core_.status(Lane::Normal,s.request_id()).code=="NOT_FOUND" &&
               authority.role==Role::Developer && authority.context==context && authority.expires>now &&
               !d.protective_latched && !d.emergency_latched && !core_.power_fenced()) {
                if(!logic_ready(now)||!program_idle_||core_.unsettled_normal()||!safety_.storage_settled(now))
                    code="NETWORK_NOT_READY";
                else if (!motion_settled(now)) code="MOTION_STOP_UNCONFIRMED";
                else code=network_->start(s.network().action()==v1::NetworkMaintenanceRequest::CONFIRM,s.network().value(),
                    s.network().status_revision(),s.request_id(),identity->start_by,now);
            }
            reply.mutable_result()->set_code(code);
            if(event_sink_) event_sink_->offer({now,code=="NETWORK_ACCEPTED"?logger::Severity::Notice:logger::Severity::Warning,
                code=="NETWORK_ACCEPTED"?logger::Phase::Admitted:code=="NETWORK_OUTCOME_UNKNOWN"?logger::Phase::Uncertain:logger::Phase::Rejected,logger::Role::System,
                "SCH_NETWORK_PROFILE",code,s.request_id()});
            std::cerr << "SCH_NETWORK " << s.request_id() << " " << code << '\n';
        } else if(network_ && network_->fenced()) {
            reply.mutable_result()->set_code("NETWORK_MAINTENANCE_PENDING");
            if(event_sink_) event_sink_->offer({now,logger::Severity::Warning,logger::Phase::Rejected,
                logger::Role::System,"SCH_COMMAND", "NETWORK_MAINTENANCE_PENDING",s.request_id()});
        } else if (s.has_configuration()) {
            if (!capture_config_) return finish(ycl::v1::INVALID_REQUEST,"VISION_NOT_CONFIGURED");
            const auto& choice=s.configuration();
            encode(core_.submit_configuration(s.request_id(),s.command_id(),context,
                {choice.preset_id(),choice.preset_revision(),choice.expected_revision()},
                s.start_by_monotonic_ns(),authority,now),reply.mutable_result());
        } else if (s.has_power()) {
            if (!power_executor_ || (s.power().action()!=v1::SHUTDOWN && s.power().action()!=v1::REBOOT))
                return finish(ycl::v1::INVALID_REQUEST,"POWER_NOT_CONFIGURED");
            auto result=core_.submit_power(s.request_id(),s.command_id(),context,
                s.power().action()==v1::SHUTDOWN?PowerAction::Shutdown:PowerAction::Reboot,
                s.start_by_monotonic_ns(),authority,now);
            if (result.code=="POWER_NOT_READY") {
                const auto block=power_block(now);
                if (!block.empty()) result.code=block;
            }
            if (result.operation && !result.replay && result.code=="OK") {
                if (!power_executor_->mark()) core_.power_result(State::Failed,"POWER_FENCE_WRITE_FAILED",now);
                // Revoke the gesture immediately, before any storage or STOP
                // observation wait. No new arm can pass the core power fence.
                if (motion_ && (!motion_telemetry_only_ || !power_motion_evidence(now)))
                    motion_->protect(now);
                reconcile_ownership();
                result=core_.status(Lane::Normal,s.request_id());
                std::cerr << "SCH_POWER " << s.request_id() << " " << result.operation->reason << '\n';
            }
            encode(result,reply.mutable_result());
        } else if (s.has_program()) {
            if ((logic_config_ && !ycl::valid_id(s.program().expected_logic_instance())) ||
                (!logic_config_ && !s.program().expected_logic_instance().empty()))
                return finish(ycl::v1::INVALID_REQUEST,"INVALID_LOGIC_INSTANCE");
            if (s.program().action()<v1::SELECT_MAN || s.program().action()>v1::PROGRAM_FINISH)
                return finish(ycl::v1::INVALID_REQUEST,"INVALID_PROGRAM_ACTION");
            encode(core_.submit_program(s.request_id(),s.command_id(),context,
                {static_cast<ProgramAction>(s.program().action()-1),s.program().expected_revision(),s.program().expected_logic_instance()},
                s.start_by_monotonic_ns(),authority,now),reply.mutable_result());
        } else {
            encode(core_.submit(s.request_id(),s.command_id(),context,
                {s.capture().camera_id(),s.capture().preset_id(),s.capture().preset_revision()},
                s.start_by_monotonic_ns(),authority,now,capture_config_.has_value()),reply.mutable_result());
        }
    } else if (ch == Channel::Protect && req.has_protect()) {
        const auto& p = req.protect();
        if (p.registry_revision() != registry::revision)
            return finish(ycl::v1::INVALID_REQUEST, "REGISTRY_MISMATCH");
        if (!ycl::valid_id(p.request_id()) ||
            (p.trigger() != v1::PROTECTIVE && p.trigger() != v1::EMERGENCY))
            return finish(ycl::v1::INVALID_REQUEST, "INVALID_PROTECTION");
        encode(core_.protect(p.request_id(), p.command_id(),
                            p.trigger() == v1::EMERGENCY ? Trigger::Emergency : Trigger::Protective,
                            now), reply.mutable_result());
        reconcile_ownership();
    } else if ((ch == Channel::Cmd || ch == Channel::Protect) && req.has_lookup()) {
        if (!(ch == Channel::Cmd ? parse_request_id(req.lookup().request_id()).has_value() :
                                  ycl::valid_id(req.lookup().request_id())))
            return finish(ycl::v1::INVALID_REQUEST, "INVALID_IDENTITY");
        encode(core_.status(ch == Channel::Cmd ? Lane::Normal : Lane::Protective,
                            req.lookup().request_id()), reply.mutable_result());
    } else if (ch==Channel::Camera) {
        static const Core::Targets targets{registry::capture_target};
        if (req.has_configuration_observe()) {
            const auto& observed=req.configuration_observe();
            const auto value=observed.has_active()?decode_configuration(observed.active()):std::nullopt;
            if (observed.has_active() && !value)
                return finish(ycl::v1::INVALID_REQUEST,"INVALID_CONFIGURATION_READBACK");
            // Owner registration/restore only. A changed value inside the same
            // grant must arrive via the correlated configuration report.
            if (configuration_observed_ && value && (!configuration_ || !(*configuration_==*value)))
                return finish(ycl::v1::INVALID_REQUEST,"CONFIGURATION_REPORT_REQUIRED");
            configuration_=value; configuration_observed_=true;
            auto* p=reply.mutable_configuration_observation();
            if (value) encode_configuration(*value,p->mutable_active());
        } else if (req.has_configuration_begin() && valid_ref(req.configuration_begin(),Lane::Normal)) {
            const auto& r=req.configuration_begin();
            encode(core_.begin_configuration(r.request_id(),r.operation_id(),source,authority,now),
                   reply.mutable_result());
        } else if (req.has_configuration_report() && req.configuration_report().has_operation()) {
            const auto& report=req.configuration_report(); const auto& ref=report.operation();
            if (!valid_ref(ref,Lane::Normal))
                return finish(ycl::v1::INVALID_REQUEST,"INVALID_CONFIGURATION_IDENTITY");
            ConfigurationDisposition disposition;
            switch (report.disposition()) {
            case v1::CONFIGURATION_APPLIED: disposition=ConfigurationDisposition::Applied; break;
            case v1::CONFIGURATION_REJECTED: disposition=ConfigurationDisposition::Rejected; break;
            case v1::CONFIGURATION_UNKNOWN: disposition=ConfigurationDisposition::Unknown; break;
            default: return finish(ycl::v1::INVALID_REQUEST,"INVALID_CONFIGURATION_DISPOSITION");
            }
            const auto value=report.has_active()?decode_configuration(report.active()):std::nullopt;
            if (report.has_active() && !value)
                return finish(ycl::v1::INVALID_REQUEST,"INVALID_CONFIGURATION_READBACK");
            auto result=core_.report_configuration(ref.request_id(),ref.operation_id(),source,disposition,
                value,report.reason(),now,report.reconcile()?&authority:nullptr);
            if (result.code=="OK" && !result.replay) configuration_=value;
            encode(result,reply.mutable_result());
        } else if (req.has_claim()) {
            encode(core_.claim(Lane::Normal,source,authority,now,targets),reply.mutable_result());
        } else if (req.has_capture_prepare() && valid_ref(req.capture_prepare(),Lane::Normal)) {
            const auto& r=req.capture_prepare();
            encode(core_.prepare_capture(r.request_id(),r.operation_id(),source,authority,now,targets),reply.mutable_result());
        } else if (req.has_begin() && parse_request_id(req.begin().request_id()) &&
                   ycl::valid_id(req.begin().operation_id()) && ycl::valid_id(req.begin().storage_operation_id())) {
            const auto& r=req.begin();
            encode(core_.begin(Lane::Normal,r.request_id(),r.operation_id(),source,authority,now,targets,
                               r.storage_operation_id()),reply.mutable_result());
        } else if (req.has_lookup() && parse_request_id(req.lookup().request_id())) {
            const auto result=core_.status(Lane::Normal,req.lookup().request_id());
            if (result.operation && !result.operation->operational_capture && !result.operation->configuration)
                return finish(ycl::v1::INVALID_REQUEST,"TARGET_FENCE");
            encode(result,reply.mutable_result());
        } else if (req.has_capture_report() && req.capture_report().has_operation()) {
            const auto& report=req.capture_report(); const auto& r=report.operation();
            if (!parse_request_id(r.request_id()) || !ycl::valid_id(r.operation_id()))
                return finish(ycl::v1::INVALID_REQUEST,"INVALID_IDENTITY");
            CaptureDisposition disposition;
            switch (report.disposition()) {
            case v1::STORAGE_COMMITTED: disposition=CaptureDisposition::Committed; break;
            case v1::CONFIRMED_UNSTARTED: disposition=CaptureDisposition::Unstarted; break;
            case v1::CAPTURE_OUTCOME_UNKNOWN: disposition=CaptureDisposition::Unknown; break;
            default: return finish(ycl::v1::INVALID_REQUEST,"INVALID_CAPTURE_DISPOSITION");
            }
            std::optional<StorageReceipt> receipt;
            if (report.has_receipt()) {
                const auto& p=report.receipt();
                receipt=StorageReceipt{p.operation_id(),p.frame_id(),p.original_media_id(),p.metadata_media_id(),
                    p.original_metadata_revision(),p.sidecar_metadata_revision(),p.committed_realtime_ns()};
            }
            encode(core_.report_capture(r.request_id(),r.operation_id(),source,disposition,now,targets,report.reason(),
                r.storage_operation_id(),receipt,report.reconcile()?&authority:nullptr),reply.mutable_result());
        } else return finish(ycl::v1::INVALID_REQUEST,"ENDPOINT_PAYLOAD_DENIED");
    } else if (ch == Channel::Exec || ch == Channel::ProtectExec || ch==Channel::Logic) {
        const auto lane = ch == Channel::ProtectExec ? Lane::Protective : Lane::Normal;
        // Endpoint identity supplies the resource capability; a wire request
        // cannot choose or widen it. The isolated TEST executor owns fixtures only.
        static const Core::Targets logic_targets{registry::program_target};
        static const Core::Targets test_targets(registry::normal_targets.begin(), registry::normal_targets.end());
        static const Core::Targets no_targets;
        const auto& targets = ch == Channel::Logic ? logic_targets :
                              ch == Channel::Exec ? test_targets : no_targets;
        if ((ch == Channel::Exec || ch==Channel::Logic) && req.has_program_guard()) {
            const auto d=core_.diagnostics();
            auto* guard=reply.mutable_program_guard();
            const bool allowed=(ch==Channel::Logic ? authority.logic_ready : authority.test_logic_ready) && now<authority.expires &&
                (authority.role==Role::Inspector||authority.role==Role::Developer) &&
                !d.protective_latched;
            guard->set_allowed(allowed);
            if (allowed) {
                auto* ctx=guard->mutable_context();
                ctx->set_session_id(authority.context.session); ctx->set_lease_id(authority.context.lease);
                ctx->set_epoch(authority.context.epoch); guard->set_expires_monotonic_ns(authority.expires);
            }
        } else if (req.has_claim()) {
            encode(core_.claim(lane, source, authority, now, targets), reply.mutable_result());
        } else if (req.has_begin() && valid_ref(req.begin(), lane)) {
            auto result=core_.begin(lane, req.begin().request_id(), req.begin().operation_id(),
                                    source, authority, now, targets);
            // Logical state can now change before its next confirmed SDH pulse.
            if (ch==Channel::Logic && result.permit_until && result.operation && result.operation->program) {
                const auto action=result.operation->program->action;
                if (action==ProgramAction::SelectAuto || action==ProgramAction::Start || action==ProgramAction::Resume)
                    diagnostic_manual_idle_=false;
                if (action==ProgramAction::Start || action==ProgramAction::Resume) program_idle_=false;
            }
            encode(result,reply.mutable_result());
        } else if (req.has_report() && req.report().has_operation() && valid_ref(req.report().operation(), lane)) {
            const auto& r = req.report();
            Outcome outcome;
            Confirmation confirmation=Confirmation::Test;
            switch (r.outcome()) {
            case v1::TEST_COMPLETED: outcome = Outcome::Completed; break;
            case v1::TEST_FAILED: outcome = Outcome::Failed; break;
            case v1::TEST_CANCELLED: outcome = Outcome::Cancelled; break;
            case v1::LOGICAL_COMPLETED: outcome=Outcome::Completed; confirmation=Confirmation::Logical; break;
            case v1::LOGICAL_FAILED: outcome=Outcome::Failed; confirmation=Confirmation::Logical; break;
            case v1::LOGICAL_CANCELLED: outcome=Outcome::Cancelled; confirmation=Confirmation::Logical; break;
            default: return finish(ycl::v1::INVALID_REQUEST, "INVALID_OUTCOME");
            }
            if ((ch==Channel::Logic)!=(confirmation==Confirmation::Logical))
                return finish(ycl::v1::INVALID_REQUEST,"CONFIRMATION_DOMAIN_MISMATCH");
            encode(core_.report(lane, r.operation().request_id(), r.operation().operation_id(),
                                source, outcome, now, targets, r.reason(),confirmation), reply.mutable_result());
        } else return finish(ycl::v1::INVALID_REQUEST, "ENDPOINT_PAYLOAD_DENIED");
    } else return finish(ycl::v1::INVALID_REQUEST, "ENDPOINT_PAYLOAD_DENIED");
    return finish(ycl::v1::OK);
}
// Returns whether respond ran, including a committed mutation whose reply
// was unavailable. Empty or malformed frames have no policy side effects.
bool Service::serve(ycl::LocalRouter& router, Channel ch, int timeout_ms) {
    std::optional<ycl::RoutedMessage> routed;
    try { routed = router.receive(timeout_ms); }
    catch (const ycl::Error& e) {
        // Only nonfatal framing failures are recoverable in the existing YCL.
        if (std::string(e.what()) != "INVALID_FRAMING" && std::string(e.what()) != "INVALID_SIZE"
            && std::string(e.what()) != "INVALID_ROUTE") throw;
        ++malformed_;
        return false;
    }
    if (!routed) return false;
    v1::Request req;
    if (routed->payload.size() > command_wire_limit || !req.ParseFromString(routed->payload)
        || !req.has_header() || !ycl::valid_id(req.header().correlation_id())
        || !ycl::valid_id(req.header().source_instance_id())) {
        ++malformed_;
        return false; // Cannot safely correlate.
    }
    auto reply = respond(req, ch, ycl::monotonic_ns());
    std::string bytes;
    if (!reply.SerializeToString(&bytes) || bytes.size() > command_wire_limit)
        throw std::logic_error("SCH reply budget");
    try { router.reply(*routed, bytes); }
    catch (const ycl::Error& e) {
        if (std::string(e.what()) != "ROUTE_UNAVAILABLE") throw;
        ++reply_unavailable_; // no rollback/reissue of a committed dispatch or Begin
    }
    return true;
}
void Service::step() {
    // Sole arbitration owner. No blocking on executor activity or transport
    // reply. One message/channel/pass, protection first, bounded idle poll.
    core_.advance_protection(ycl::monotonic_ns());
    if (safety_router_) serve(*safety_router_,Channel::Safety,0);
    serve(protect_, Channel::Protect, 2);
    serve(protect_exec_, Channel::ProtectExec, 0);
    core_.advance(read_authority(), ycl::monotonic_ns());
    advance_motion(ycl::monotonic_ns());
    // The first pass always refreshes deadlines, policy and STOP handling.
    // Reconcile again at the existing channel boundaries only if a request
    // actually ran. Do not short-circuit either receive, even after mutation.
    const bool admin_served=admin_ && serve(*admin_, Channel::Admin,0);
    const bool cmd_served=serve(cmd_, Channel::Cmd,0);
    if (admin_served || cmd_served) advance_motion(ycl::monotonic_ns());
    const bool exec_served=serve(exec_, Channel::Exec,0);
    const bool logic_served=logic_router_ && serve(*logic_router_,Channel::Logic,0);
    if (exec_served || logic_served) advance_motion(ycl::monotonic_ns());
    // Last in the pass: visibility cannot precede command/protection arbitration.
    if (capture_router_) serve(*capture_router_,Channel::Camera,0);
    publish_ownership_if_due();
    publish_capture_if_due();
    if(network_) network_->reap();
    advance_power(ycl::monotonic_ns());
}
void Service::close() {
    if (motion_) motion_->close(ycl::monotonic_ns());
    if (capture_notice_) capture_notice_->close();
    if (capture_router_) capture_router_->close();
    if (ownership_notice_) ownership_notice_->close();
    if (logic_router_) logic_router_->close();
    if (safety_router_) safety_router_->close();
    if (admin_) admin_->close();
    protect_exec_.close(); exec_.close(); protect_.close(); cmd_.close();
}
} // namespace yorik::sch

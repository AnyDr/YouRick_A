#include "core.hpp"
#include "registry_generated.hpp"
#include "../../libraries/sch/request_id.hpp"

#include <algorithm>
#include <limits>
#include <stdexcept>
#include <utility>

namespace yorik::sch {
namespace {
constexpr Ns ms = 1000000;
constexpr Ns begin_window = 250 * ms; // one-shot local checkpoint permit
Ns after(Ns now, Ns delta) {
    return now > std::numeric_limits<Ns>::max() - delta ? std::numeric_limits<Ns>::max() : now + delta;
}
bool identifier(const std::string& id, std::size_t max = 128) {
    return !id.empty() && id.size() <= max &&
        std::all_of(id.begin(), id.end(), [](unsigned char c) {
            return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
                   (c >= '0' && c <= '9') || c == '_' || c == '-' || c == '.' || c == ':';
        });
}
bool context_valid(const Context& c) {
    return identifier(c.session) && identifier(c.lease) && identifier(c.epoch);
}
bool valid_capture(const Capture& c) {
    return identifier(c.camera, registry::camera_max) && identifier(c.preset, registry::preset_max)
        && c.revision >= registry::revision_min && c.revision <= registry::revision_max;
}
bool operational_preset(std::string_view id,std::uint32_t revision) {
    return std::any_of(registry::configuration_presets.begin(),registry::configuration_presets.end(),
        [&](const auto& p){return p.id==id && p.revision==revision;});
}
bool valid_configuration(const ConfigurationValue& v) {
    return operational_preset(v.preset,v.preset_revision) && identifier(v.preset, registry::preset_max) && identifier(v.request_id,160) &&
        v.preset_revision>=registry::revision_min && v.preset_revision<=registry::revision_max &&
        v.revision && v.revision<=9007199254740991ULL;
}
bool uuid4(const std::string& id) {
    if (id.size()!=36 || id[14]!='4' || std::string_view("89ab").find(id[19])==std::string_view::npos) return false;
    for (std::size_t i=0;i<id.size();++i) {
        const char c=id[i];
        if (i==8 || i==13 || i==18 || i==23) { if (c!='-') return false; }
        else if (!((c>='0'&&c<='9')||(c>='a'&&c<='f'))) return false;
    }
    return true;
}
bool valid_receipt(const StorageReceipt& r) {
    const std::array ids{r.operation,r.frame,r.original,r.metadata};
    for (std::size_t i=0;i<ids.size();++i) {
        if (!uuid4(ids[i])) return false;
        for (std::size_t j=0;j<i;++j) if (ids[i]==ids[j]) return false;
    }
    return r.original_revision && r.metadata_revision && r.committed_realtime_ns;
}
bool unresolved(State s) {
    return s == State::Queued || s == State::Dispatched || s == State::Preparing ||
        s == State::Executing || s == State::Uncertain;
}
State outcome_state(Outcome o) {
    switch (o) {
    case Outcome::Completed: return State::Completed;
    case Outcome::Failed: return State::Failed;
    case Outcome::Cancelled: return State::Cancelled;
    }
    throw std::invalid_argument("outcome");
}
Result okay(const Operation& o, bool replay = false, Ns until = 0) {
    return {"OK", o, replay, until};
}
const char* command_code(std::string_view command) noexcept {
    if(command==registry::capture_id)return "SCH_CAMERA_CAPTURE";
    if(command==registry::program_id)return "SCH_PROGRAM_TRANSITION";
    if(command==registry::configuration_id)return "SCH_VISION_PRESET_SELECT";
    if(command==registry::power_id)return "SCH_SYSTEM_POWER";
    if(command==registry::stop_id)return "SCH_MOTION_STOP";
    return "SCH_COMMAND_UNKNOWN";
}
logger::Role event_role(Role r) noexcept {
    switch(r){case Role::Inspector:return logger::Role::Inspector;
        case Role::Developer:return logger::Role::Developer;
        case Role::Observer:return logger::Role::Observer;
        default:return logger::Role::System;}
}
logger::Phase event_phase(State s) noexcept {
    switch(s){case State::Completed:return logger::Phase::Completed;
        case State::Rejected:return logger::Phase::Rejected;
        case State::Expired:case State::Failed:case State::Cancelled:return logger::Phase::Failed;
        case State::Uncertain:return logger::Phase::Uncertain;
        default:return logger::Phase::Observed;}
}
// Fixed semantic state codes, never free-form executor reason or credentials.
const char* state_code(State s) noexcept {
    switch(s){case State::Queued:return "QUEUED";case State::Dispatched:return "DISPATCHED";
        case State::Preparing:return "PREPARING";case State::Executing:return "EXECUTING";
        case State::Completed:return "COMPLETED";case State::Rejected:return "REJECTED";
        case State::Expired:return "EXPIRED";case State::Failed:return "FAILED";
        case State::Cancelled:return "CANCELLED";case State::Uncertain:return "UNCERTAIN";}
    return "UNKNOWN";
}
} // namespace

Core::Core(std::string generation, IdFactory ids, std::uint32_t test_timeout)
    : generation_(std::move(generation)), ids_(std::move(ids)), test_timeout_(test_timeout) {
    if (!request_id_component(generation_) ||
        !ids_ || test_timeout_ > std::min(registry::capture_timeout_ms, registry::stop_timeout_ms))
        throw std::invalid_argument("invalid SCH generation or test timeout");
    static_assert(!registry::normal_targets.empty() && registry::normal_targets.size() <= ledger_capacity);
    for (const auto target : registry::normal_targets) resources_.try_emplace(std::string(target));
}
Result Core::deny(const char* code) {
    ++diag_.rejected;
    return {code, std::nullopt, false, 0};
}
void Core::log_operation(const Operation& op,logger::Phase phase,Ns now) noexcept {
    if(!logger_)return;
    const auto severity=op.lane==Lane::Protective ? logger::Severity::Critical :
        phase==logger::Phase::Uncertain ? logger::Severity::Degraded :
        (phase==logger::Phase::Rejected||phase==logger::Phase::Failed) ? logger::Severity::Warning : logger::Severity::Notice;
    logger_->offer({now,severity,phase,event_role(op.admitted_role),
        command_code(op.command_id),state_code(op.state),op.request_id,op.operation_id});
}
Result Core::deny_admission(const char* code,const std::string& request,const std::string& command,Ns now) {
    if(logger_) {
        // Only retain validated correlation, never an arbitrary invalid request.
        const bool valid=bool(parse_request_id(request))||uuid4(request);
        logger_->offer({now,command==registry::stop_id?logger::Severity::Critical:logger::Severity::Warning,
            logger::Phase::Rejected,logger::Role::System,command_code(command),code,
            valid?std::string_view(request):std::string_view{}});
    }
    return deny(code);
}
const Operation* Core::find(Lane lane, const std::string& id) const {
    if (lane == Lane::Normal) {
        if (power_ && power_->request_id==id) return &*power_;
        const auto it = ledger_.find(id);
        return it == ledger_.end() ? nullptr : &it->second;
    }
    for (const auto& stop : stops_) if (stop && stop->request_id == id) return &*stop;
    return nullptr;
}
Operation* Core::find(Lane lane, const std::string& id) {
    // All mutation is through the one owner of this non-const instance.
    return const_cast<Operation*>(std::as_const(*this).find(lane, id));
}
std::string Core::authority_error(const Operation& op, const Authority& a, Ns now, bool check_capture_ready) const {
    const auto& context=op.context; const auto& capture=op.capture;
    if (power_fenced_) return "POWER_FENCED";
    if (inhibited()) return "PROTECTIVE_INHIBIT";
    if (!context_valid(context) || !(context == a.context) || now >= a.expires ||
        (a.role != Role::Inspector && a.role != Role::Developer)) return "AUTHORITY_DENIED";
    if (op.configuration) {
        if (!uuid4(a.capture_instance) || a.capture_instance!=op.capture_instance)
            return "CONFIGURATION_INSTANCE_FENCE";
        if (!a.logic_ready || !a.program_idle) return "PROGRAM_NOT_IDLE";
        if (!a.configuration || !valid_configuration(*a.configuration)) return "CONFIGURATION_UNAVAILABLE";
        if (!op.configuration_before || !(*op.configuration_before==*a.configuration))
            return "CONFIGURATION_REVISION_CONFLICT";
        return {};
    }
    if (op.program) {
        if (op.operational_logic && (op.state==State::Queued || op.state==State::Dispatched) &&
            (op.program->action==ProgramAction::Start || op.program->action==ProgramAction::Resume) &&
            !a.program_motion_settled) return "MOTION_STOP_UNCONFIRMED";
        if (op.operational_logic)
            return a.logic_ready && !a.test_logic_ready && !a.logic_instance.empty() &&
                op.program->expected_instance==a.logic_instance ? "" : "LOGIC_UNAVAILABLE";
        return a.test_logic_ready && !a.logic_ready && op.program->expected_instance.empty() ? "" : "TEST_LOGIC_UNAVAILABLE";
    }
    if (op.operational_capture ? (!uuid4(a.capture_instance) || a.capture_instance!=op.capture_instance)
                               : !a.capture_instance.empty()) return "CAPTURE_INSTANCE_FENCE";
    if (!a.manual) return "MODE_DENIED";
    if (!check_capture_ready && op.operational_capture) return {}; // owner may be in bounded AF/configure
    if (!a.capture_ready || !(capture == a.ready_profile)) return "CAPABILITY_UNAVAILABLE";
    if (!a.safety_allows_capture) return "SSM_RESTRICTED";
    return {};
}
void Core::capture_changed(const Operation& op) {
    if (!op.operational_capture && !op.configuration) return;
    if (capture_revision_ == std::numeric_limits<Ns>::max()) throw std::overflow_error("Capture revision exhausted");
    ++capture_revision_;
}
void Core::change(Operation& op, State state, const char* reason, Ns now) {
    capture_changed(op);
    op.state = state;
    op.reason = reason;
    op.updated = now;
    if (state == State::Rejected) ++diag_.rejected;
    if (state == State::Expired) ++diag_.expired;
    if (state == State::Uncertain) ++diag_.uncertain;
    if (state == State::Completed) ++diag_.completed;
    if (op.lane == Lane::Normal && !op.power && !unresolved(state)) terminal_.push_back(op.request_id);
    log_operation(op,event_phase(state),now);
}
void Core::update(Operation& op, const Authority& a, Ns now) {
    if (op.state == State::Queued || op.state == State::Dispatched) {
        if (now >= op.start_by) {
            change(op, State::Expired, "START_DEADLINE", now);
        } else if (op.lane == Lane::Normal) {
            const auto reason = authority_error(op, a, now);
            if (!reason.empty()) change(op, State::Rejected, reason.c_str(), now);
        }
    } else if (op.state == State::Executing || op.state == State::Preparing) {
        if (now >= op.result_by) change(op, State::Uncertain, "RESULT_TIMEOUT", now);
        else if (op.lane == Lane::Normal) {
            // Native preparation may temporarily invalidate readiness. The
            // exposure checkpoint rechecks all current evidence; lease/mode,
            // owner loss, inhibition and timeout still invalidate immediately.
            const auto reason = authority_error(op, a, now, op.state!=State::Preparing);
            if (!reason.empty()) change(op, State::Uncertain, reason.c_str(), now);
        }
        // Uncertain is not cancellation; a matching result may reconcile it.
    }
}
void Core::prune(Ns now) {
    // All ordinary transitions are serialized on the monotonic SCH clock.
    // Never evict queued, executing or uncertain outcomes to make space.
    while (!terminal_.empty()) {
        const auto it = ledger_.find(terminal_.front());
        const auto& op = it->second;
        if (now < op.start_by || now < after(op.updated, terminal_retention_ns)) break;
        --resources_.at(op.target).retained;
        capture_changed(op);
        ledger_.erase(it);
        terminal_.pop_front();
    }
}
void Core::advance(const Authority& a, Ns now) {
    for (auto& [target, resource] : resources_) {
        for (auto it = resource.queue.begin(); it != resource.queue.end();) {
            auto& op = ledger_.at(*it);
            update(op, a, now);
            if (op.state != State::Queued) it = resource.queue.erase(it);
            else ++it;
        }
        if (resource.active) {
            auto& op = ledger_.at(*resource.active);
            update(op, a, now);
            if (!unresolved(op.state)) resource.active.reset();
        }
    }
    prune(now);
    advance_protection(now);
}
void Core::retire_logic(const std::string& instance, Ns) {
    // Trusted supervisor has confirmed process absence. Preserve an uncertain
    // old result, never replay it; its stopped logical owner cannot mutate again.
    auto& active = resources_.at(registry::program_target).active;
    if (active) {
        auto& op=ledger_.at(*active);
        if (op.operational_logic && op.executor==instance && op.state==State::Uncertain)
            active.reset();
    }
}
void Core::retire_capture(const std::string& instance, Ns now) {
    auto& active=resources_.at(registry::capture_target).active;
    if (!active) return;
    auto& op=ledger_.at(*active);
    if ((!op.operational_capture && !op.configuration) || op.executor!=instance) return;
    if (op.state==State::Dispatched) {
        change(op,State::Rejected,"VISION_RETIRED_BEFORE_PREPARE",now);
        active.reset(); // no preparation or exposure was authorized
        return;
    }
    if (op.state==State::Preparing || op.state==State::Executing)
        change(op,State::Uncertain,"VISION_RETIRED",now);
    if (op.state==State::Uncertain) op.capture_retired=true;
}
bool Core::capture_work_pending() const {
    const auto& r=resources_.at(registry::capture_target);
    if (!r.active) return !r.queue.empty();
    const auto& op=ledger_.at(*r.active);
    return (op.operational_capture || op.configuration) && op.capture_retired && op.state==State::Uncertain;
}
void Core::advance_protection(Ns now) {
    for (auto& stop : stops_) if (stop) update(*stop, Authority{}, now);
}
Result Core::submit(const std::string& request, const std::string& command,
                    const Context& context, const Capture& capture, Ns start_by,
                    const Authority& a, Ns now, bool operational_capture) {
    advance(a, now);
    if (!identifier(request) || command != registry::capture_id || !valid_capture(capture)
        || !context_valid(context)) return deny_admission("INVALID_COMMAND",request,command,now);
    Operation op;
    op.request_id=request; op.command_id=command; op.target=registry::capture_target; op.context=context; op.capture=capture; op.start_by=start_by;
    op.operational_capture=operational_capture;
    if (operational_capture) op.capture_instance=a.capture_instance;
    if (configuration_pending()) return deny_admission("CONFIGURATION_PENDING",request,command,now);
    return admit(std::move(op),a,now);
}
Result Core::submit_program(const std::string& request, const std::string& command,
                            const Context& context, const ProgramTransition& program, Ns start_by,
                            const Authority& a, Ns now) {
    advance(a,now);
    if (!identifier(request)||command!=registry::program_id||!context_valid(context)||
        !program.expected_revision||program.expected_revision>9007199254740991ULL||
        static_cast<unsigned>(program.action)>static_cast<unsigned>(ProgramAction::Finish)) return deny_admission("INVALID_COMMAND",request,command,now);
    Operation op;
    op.request_id=request; op.command_id=command; op.target=registry::program_target; op.context=context; op.program=program; op.start_by=start_by;
    op.operational_logic=a.logic_ready || !program.expected_instance.empty();
    // IDLE_ONLY configuration holds its dependent program transitions, not
    // unrelated protective activity or future independent peripheral resources.
    if (configuration_pending()) return deny_admission("CONFIGURATION_PENDING",request,command,now);
    return admit(std::move(op),a,now);
}
bool Core::configuration_pending() const {
    const auto& camera=resources_.at(registry::capture_target);
    if (camera.active && ledger_.at(*camera.active).configuration) return true;
    return std::any_of(camera.queue.begin(),camera.queue.end(),[&](const auto& id) {
        return ledger_.at(id).configuration.has_value();
    });
}

Result Core::submit_configuration(const std::string& request,const std::string& command,
        const Context& context,const ConfigurationSelection& selection,Ns start_by,const Authority& a,Ns now) {
    advance(a,now);
    if (command!=registry::configuration_id || !context_valid(context) ||
        !operational_preset(selection.preset,selection.preset_revision) ||
        !selection.expected_revision || selection.expected_revision>=9007199254740991ULL)
        return deny_admission("INVALID_CONFIGURATION",request,command,now);
    if (power_fenced_ || inhibited() || !(context==a.context) || now>=a.expires ||
        (a.role!=Role::Inspector && a.role!=Role::Developer)) return deny_admission("AUTHORITY_DENIED",request,command,now);
    if (auto* old=find(Lane::Normal,request)) {
        return old->configuration && *old->configuration==selection && old->context==context &&
            old->start_by==start_by && old->command_id==command ? okay(*old,true) : deny_admission("REQUEST_CONFLICT",request,command,now);
    }
    if (!a.configuration || selection.expected_revision!=a.configuration->revision)
        return deny_admission("CONFIGURATION_REVISION_CONFLICT",request,command,now);
    // Camera and program are the two dependencies of this IDLE_ONLY change.
    // Uncertain work is not idle; no queued capture can be silently rebound.
    for (const auto& [id, prior] : ledger_) {
        (void)id;
        if ((prior.target==registry::capture_target || prior.target==registry::program_target)
             && unresolved(prior.state)) return deny_admission("DEPENDENT_OPERATIONS_PENDING",request,command,now);
    }
    Operation op;
    op.request_id=request; op.command_id=command; op.target=registry::capture_target; op.context=context;
    op.start_by=start_by; op.capture_instance=a.capture_instance; op.configuration=selection;
    op.configuration_before=a.configuration; op.configuration_role=a.role;
    return admit(std::move(op),a,now);
}

Result Core::admit(Operation op,const Authority& a,Ns now) {
    // One ledger and admission path; only conflicting resources serialize.
    const auto reason=authority_error(op,a,now);
    if (!reason.empty()) return deny_admission(reason.c_str(),op.request_id,op.command_id,now);
    if (auto* old=find(Lane::Normal,op.request_id)) {
        if (!(old->context==op.context)||!(old->capture==op.capture)||!(old->program==op.program)||
            old->command_id!=op.command_id||old->start_by!=op.start_by||old->operational_logic!=op.operational_logic||
            old->operational_capture!=op.operational_capture||old->capture_instance!=op.capture_instance||
            !(old->configuration==op.configuration)) return deny_admission("REQUEST_CONFLICT",op.request_id,op.command_id,now);
        return okay(*old,true);
    }
    // A replay cannot become fresh after retention expiry or SCH restart.
    // Bind the entire request ID to this generation and its immutable start deadline.
    const auto identity = parse_request_id(op.request_id);
    if (!identity || identity->generation != generation_ || identity->start_by != op.start_by)
        return deny_admission("INVALID_REQUEST_ID",op.request_id,op.command_id,now);
    const auto window=op.configuration?registry::configuration_window_ms:
        op.program?registry::program_window_ms:registry::capture_window_ms;
    if (op.start_by<=now||op.start_by-now>window*ms) return deny_admission("INVALID_START_DEADLINE",op.request_id,op.command_id,now);
    auto& resource = resources_.at(op.target);
    // Equal fixed quotas reserve capacity for every registered resource.
    // The global limit also applies when the set grows.
    const auto quota = ledger_capacity / resources_.size();
    if (resource.queue.size()>=queue_capacity || resource.retained>=quota ||
        ledger_.size()>=ledger_capacity) { ++diag_.overflow; return deny_admission("BUSY",op.request_id,op.command_id,now); }
    op.operation_id=ids_(); op.admitted=op.updated=now; op.admitted_role=a.role;
    const auto request=op.request_id;
    auto it=ledger_.emplace(request,std::move(op)).first;
    resource.queue.push_back(request); ++resource.retained; ++diag_.admitted;
    capture_changed(it->second);
    log_operation(it->second,logger::Phase::Admitted,now);
    return okay(it->second);
}
bool Core::program_motion_transition_pending() const {
    // Includes uncertain transitions retained outside a resource's active slot.
    return std::any_of(ledger_.begin(),ledger_.end(),[](const auto& entry) {
        const auto& op=entry.second;
        return op.program && unresolved(op.state) &&
            (op.program->action==ProgramAction::Start || op.program->action==ProgramAction::Resume);
    });
}
bool Core::unsettled_normal() const {
    // Includes retired uncertain logical operations not occupying a resource.
    // The existing terminal index contains every settled ordinary entry;
    // retired uncertain entries remain in ledger_ but not in terminal_.
    return ledger_.size()!=terminal_.size();
}
Result Core::submit_power(const std::string& request,const std::string& command,const Context& context,
                          PowerAction action,Ns start_by,const Authority& a,Ns now) {
    advance(a,now);
    if (command!=registry::power_id || !context_valid(context) ||
        (action!=PowerAction::Shutdown && action!=PowerAction::Reboot)) return deny_admission("INVALID_COMMAND",request,command,now);
    if (power_ && power_->request_id==request)
        return power_->context==context && power_->power==action && power_->start_by==start_by
            ? okay(*power_,true) : deny_admission("REQUEST_CONFLICT",request,command,now);
    if (power_fenced_) return deny_admission("POWER_FENCED",request,command,now);
    if (inhibited() || !(context==a.context) || now>=a.expires ||
        (a.role!=Role::Inspector && a.role!=Role::Developer)) return deny_admission("AUTHORITY_DENIED",request,command,now);
    if (!a.power_ready) return deny_admission("POWER_NOT_READY",request,command,now);
    if (unsettled_normal()) return deny_admission("OPERATIONS_PENDING",request,command,now);
    auto identity=parse_request_id(request);
    if (!identity || identity->generation!=generation_ || identity->start_by!=start_by || find(Lane::Normal,request))
        return deny_admission("INVALID_REQUEST_ID",request,command,now);
    if (start_by<=now || start_by-now>registry::power_window_ms*ms) return deny_admission("INVALID_START_DEADLINE",request,command,now);
    Operation op; op.request_id=request; op.command_id=command; op.target="system";
    op.operation_id=ids_(); op.context=context; op.power=action; op.admitted_role=a.role;
    op.admitted=op.updated=now; op.start_by=start_by;
    op.result_by=after(now,registry::power_timeout_ms*ms);
    op.reason="WAIT_STORAGE_CONFIRMATION"; op.state=State::Preparing;
    power_=std::move(op); power_fenced_=true;
    ++diag_.admitted;
    log_operation(*power_,logger::Phase::Admitted,now);
    return okay(*power_);
}
void Core::power_started(Ns now) {
    if (!power_ || power_->state!=State::Preparing) throw std::logic_error("Power begin fence");
    power_->started=now; change(*power_,State::Executing,"OS_REQUEST_SENT",now); ++diag_.begun;
}
void Core::power_result(State state,const char* reason,Ns now) {
    if (!power_ || (power_->state!=State::Preparing && power_->state!=State::Executing) ||
        (state!=State::Completed && state!=State::Failed && state!=State::Uncertain) ||
        (state==State::Completed && power_->state!=State::Executing))
        throw std::logic_error("Power result fence");
    change(*power_,state,reason,now);
}
Result Core::protect(const std::string& request, const std::string& command, Trigger trigger, Ns now) {
    if (!identifier(request) || command != registry::stop_id ||
        (trigger != Trigger::Protective && trigger != Trigger::Emergency))
        return deny_admission("INVALID_COMMAND",request,command,now);
    if (auto* old = find(Lane::Protective, request)) {
        if (old->trigger != trigger) return deny_admission("REQUEST_CONFLICT",request,command,now);
        return okay(*old, true);
    }
    const std::size_t index = trigger == Trigger::Emergency ? 1 : 0;
    auto& slot = stops_[index];
    if (slot) return deny_admission("ALREADY_LATCHED",request,command,now); // latch is not a new successful operation
    Operation op;
    op.request_id = request; op.operation_id = ids_(); op.command_id = command;
    op.lane = Lane::Protective; op.trigger = trigger;
    op.admitted = op.updated = now; op.start_by = after(now, registry::stop_window_ms * ms);
    slot = std::move(op);
    ++diag_.admitted;
    // The independently retained inhibit acts immediately, not after dispatch.
    advance(Authority{}, now);
    log_operation(*slot,logger::Phase::Admitted,now);
    return okay(*slot);
}
Result Core::status(Lane lane, const std::string& request) const {
    const auto* op = find(lane, request);
    return op ? okay(*op) : Result{"NOT_FOUND", std::nullopt, false, 0};
}
Result Core::issue(Operation& op, const std::string& executor, Ns now) {
    op.executor = executor;
    op.dispatched = now;
    change(op, State::Dispatched, "", now);
    ++diag_.dispatched;
    return okay(op);
}
Result Core::claim(Lane lane, const std::string& executor, const Authority& a, Ns now, const Targets& targets) {
    if (lane == Lane::Protective) advance_protection(now);
    else advance(a, now);
    if (!identifier(executor)) return deny("INVALID_EXECUTOR");
    if (lane == Lane::Protective) {
        // P0 has its own slot; it never waits on P1 completion or normal FIFO.
        for (auto index : {1u, 0u})
            if (stops_[index] && stops_[index]->state == State::Queued)
                return issue(*stops_[index], executor, now);
    } else {
        // Read-only historical work after confirmed old-owner exit. Never
        // redispatch an uncertain exposure as a new task.
        if (a.capture_instance==executor && uuid4(executor) &&
            std::find(targets.begin(),targets.end(),registry::capture_target)!=targets.end()) {
            const auto& active=resources_.at(registry::capture_target).active;
            if (active) {
                const auto& old=ledger_.at(*active);
                if ((old.operational_capture || old.configuration) && old.capture_retired && old.state==State::Uncertain && old.executor!=executor)
                    return {"RECONCILE",old,false,0};
            }
        }
        Resource* chosen = nullptr;
        for (auto& [target, resource] : resources_) {
            if (std::find(targets.begin(), targets.end(), target) == targets.end() ||
                resource.active || resource.queue.empty()) continue;
            const auto& next=ledger_.at(resource.queue.front());
            if ((next.operational_capture || next.configuration) && next.capture_instance!=executor) continue;
            if (!chosen || ledger_.at(resource.queue.front()).admitted <
                           ledger_.at(chosen->queue.front()).admitted) chosen = &resource;
        }
        if (chosen) {
            auto& op = ledger_.at(chosen->queue.front());
            chosen->active = chosen->queue.front();
            chosen->queue.pop_front();
            return issue(op, executor, now);
        }
    }
    return {"NO_WORK", std::nullopt, false, 0};
}
Result Core::begin(Lane lane, const std::string& request, const std::string& operation,
                   const std::string& executor, const Authority& a, Ns now, const Targets& targets,
                   const std::string& storage_operation) {
    if (lane == Lane::Protective) advance_protection(now);
    else advance(a, now);
    auto* op = find(lane, request);
    if (!op || op->operation_id != operation || op->executor != executor ||
        (lane == Lane::Normal && std::find(targets.begin(), targets.end(), op->target) == targets.end()))
        return deny("EXECUTOR_FENCE");
    if (op->configuration) return deny("CONFIRMATION_DOMAIN_MISMATCH");
    if (op->operational_capture) {
        if (op->state!=State::Preparing || !uuid4(storage_operation)) return deny("BEGIN_DENIED");
        const auto restriction=authority_error(*op,a,now);
        if (!restriction.empty()) {
            change(*op,State::Uncertain,restriction.c_str(),now);
            return deny(restriction.c_str());
        }
        const auto until=std::min({after(now,begin_window),op->result_by,a.expires});
        if (until<=now) return deny("BEGIN_DENIED");
        op->storage_operation=storage_operation;
        op->started=now;
        change(*op,State::Executing,"",now);
        ++diag_.begun;
        return okay(*op,false,until);
    }
    if (op->state != State::Dispatched || !storage_operation.empty()) return deny("BEGIN_DENIED");
    // advance() rechecked expiry, inhibition and current external authority.
    // Grant is emitted only here; even an identical repeated Begin is denied.
    const auto max_ms = lane == Lane::Normal ? (op->program ? registry::program_timeout_ms : registry::capture_timeout_ms) : registry::stop_timeout_ms;
    const auto result_by = after(now, (test_timeout_ ? test_timeout_ : max_ms) * ms);
    const auto until = std::min({after(now, begin_window), op->start_by, result_by,
                                  lane == Lane::Normal ? a.expires : op->start_by});
    if (until <= now) return deny("BEGIN_DENIED");
    op->started = now;
    op->result_by = result_by;
    change(*op, State::Executing, "", now);
    ++diag_.begun;
    return okay(*op, false, until);
}
Result Core::begin_configuration(const std::string& request,const std::string& operation,
        const std::string& executor,const Authority& a,Ns now) {
    advance(a,now);
    auto* op=find(Lane::Normal,request);
    if (!op || !op->configuration || op->operation_id!=operation ||
        op->executor!=executor || op->capture_instance!=executor)
        return deny("EXECUTOR_FENCE");
    if (op->state!=State::Dispatched || test_timeout_) return deny("BEGIN_DENIED");
    const auto until=std::min({after(now,begin_window),op->start_by,a.expires});
    if (until<=now) return deny("BEGIN_DENIED");
    op->started=now; op->result_by=after(now,registry::configuration_timeout_ms*ms);
    change(*op,State::Executing,"CONFIGURATION_APPLYING",now);
    ++diag_.begun;
    return okay(*op,false,until);
}
Result Core::report_configuration(const std::string& request,const std::string& operation,
        const std::string& executor,ConfigurationDisposition disposition,const std::optional<ConfigurationValue>& observed,
        const std::string& reason,Ns now,const Authority* reconciliation_authority) {
    auto* op=find(Lane::Normal,request);
    if (!op || !op->configuration || !op->configuration_before || op->operation_id!=operation)
        return deny("EXECUTOR_FENCE");
    if (reconciliation_authority) {
        if (!op->capture_retired || op->executor==executor || !uuid4(executor) ||
            reconciliation_authority->capture_instance!=executor || !observed || disposition==ConfigurationDisposition::Unknown)
            return deny("EXECUTOR_FENCE");
    } else if (op->capture_retired || op->executor!=executor) return deny("EXECUTOR_FENCE");
    if (!identifier(reason)) return deny("INVALID_RESULT_REASON");
    if (op->configuration_result)
        return observed && *observed==*op->configuration_result &&
            ((disposition==ConfigurationDisposition::Applied && op->state==State::Completed) ||
             (disposition==ConfigurationDisposition::Rejected && op->state==State::Cancelled && op->reason==reason))
            ? okay(*op,true) : deny("RESULT_CONFLICT");
    if (op->state!=State::Dispatched && op->state!=State::Executing && op->state!=State::Uncertain)
        return deny("RESULT_CONFLICT");
    if (disposition==ConfigurationDisposition::Unknown) {
        if (observed) return deny("INVALID_CONFIGURATION_EVIDENCE");
        if (op->state==State::Dispatched) return deny("RESULT_WITHOUT_BEGIN");
        if (op->state==State::Uncertain) return okay(*op,true);
        change(*op,State::Uncertain,"CONFIGURATION_UNCONFIRMED",now);
        return okay(*op);
    }
    const auto& before=*op->configuration_before;
    const auto& wanted=*op->configuration;
    if (!observed || !valid_configuration(*observed)) return deny("INVALID_CONFIGURATION_EVIDENCE");
    const bool unchanged=*observed==before;
    const bool selected=observed->preset==wanted.preset && observed->preset_revision==wanted.preset_revision;
    const bool committed=op->started && selected &&
        ((unchanged) ||
        (observed->revision==before.revision+1 && observed->request_id==op->request_id && !unchanged));
    const bool applied=disposition==ConfigurationDisposition::Applied;
    if ((applied && !committed) || (disposition==ConfigurationDisposition::Rejected && !unchanged))
        return deny("CONFIGURATION_EVIDENCE_CONFLICT");
    op->configuration_result=observed;
    change(*op,applied?State::Completed:State::Cancelled,
        applied?"CONFIGURATION_COMMITTED":reason.c_str(),now);
    auto& active=resources_.at(op->target).active;
    if (active && *active==request) active.reset();
    return okay(*op);
}
Result Core::prepare_capture(const std::string& request, const std::string& operation,
                             const std::string& executor, const Authority& a, Ns now,
                             const Targets& targets) {
    advance(a,now);
    auto* op=find(Lane::Normal,request);
    if (!op || !op->operational_capture || op->operation_id!=operation || op->executor!=executor ||
        std::find(targets.begin(),targets.end(),op->target)==targets.end()) return deny("EXECUTOR_FENCE");
    if (op->state!=State::Dispatched || test_timeout_) return deny("PREPARE_DENIED");
    const auto until=std::min({after(now,begin_window),op->start_by,a.expires});
    if (until<=now) return deny("PREPARE_DENIED");
    op->prepared=now;
    op->result_by=after(now,registry::capture_timeout_ms*ms);
    change(*op,State::Preparing,"",now);
    return okay(*op,false,until);
}
Result Core::report_capture(const std::string& request, const std::string& operation,
                            const std::string& executor, CaptureDisposition disposition, Ns now,
                            const Targets& targets,const std::string& reason,
                            const std::string& storage_operation,const std::optional<StorageReceipt>& receipt,
                            const Authority* reconciliation_authority) {
    auto* op=find(Lane::Normal,request);
    if (!op || !op->operational_capture || op->operation_id!=operation ||
        std::find(targets.begin(),targets.end(),op->target)==targets.end()) return deny("EXECUTOR_FENCE");
    if (reconciliation_authority) {
        if (!op->capture_retired || op->executor==executor || !uuid4(executor) ||
            reconciliation_authority->capture_instance!=executor || disposition==CaptureDisposition::Unknown)
            return deny("EXECUTOR_FENCE");
    } else if (op->capture_retired || op->executor!=executor) return deny("EXECUTOR_FENCE");
    if (!identifier(reason)) return deny("INVALID_RESULT_REASON");
    switch (disposition) {
    case CaptureDisposition::Committed:
        if (!op->started || !receipt || !valid_receipt(*receipt) ||
            storage_operation!=op->storage_operation || receipt->operation!=storage_operation)
            return deny("INVALID_STORAGE_RECEIPT");
        if (op->storage_receipt) return *op->storage_receipt==*receipt && op->reason==reason
            ? okay(*op,true) : deny("RESULT_CONFLICT");
        if (op->state!=State::Executing && op->state!=State::Uncertain) return deny("RESULT_CONFLICT");
        op->storage_receipt=receipt;
        change(*op,State::Completed,reason.c_str(),now);
        break;
    case CaptureDisposition::Unstarted:
        // Replacement-owner reconciliation requires affirmative durable cancellation
        // evidence, not an empty RAM/NOT_FOUND assertion after the old owner exited.
        if (reconciliation_authority && storage_operation.empty()) return deny("INVALID_UNSTARTED_EVIDENCE");
        if (receipt || (!storage_operation.empty() && !uuid4(storage_operation)) ||
            (!op->storage_operation.empty() && op->storage_operation!=storage_operation))
            return deny("INVALID_UNSTARTED_EVIDENCE");
        if (op->confirmed_unstarted) return op->storage_operation==storage_operation && op->reason==reason
            ? okay(*op,true) : deny("RESULT_CONFLICT");
        if (op->state!=State::Dispatched && op->state!=State::Preparing &&
            op->state!=State::Executing && op->state!=State::Uncertain) return deny("RESULT_CONFLICT");
        op->confirmed_unstarted=true;
        op->storage_operation=storage_operation;
        change(*op,State::Cancelled,reason.c_str(),now);
        break;
    case CaptureDisposition::Unknown:
        if (receipt || !storage_operation.empty()) return deny("INVALID_UNKNOWN_EVIDENCE");
        if (op->state==State::Uncertain) return okay(*op,true);
        if (op->state!=State::Preparing && op->state!=State::Executing) return deny("RESULT_CONFLICT");
        change(*op,State::Uncertain,reason.c_str(),now);
        return okay(*op); // hold resource; no new shot on uncertain result
    default: return deny("INVALID_CAPTURE_DISPOSITION");
    }
    auto& active=resources_.at(op->target).active;
    if (active && *active==request) active.reset();
    return okay(*op);
}
Result Core::report(Lane lane, const std::string& request, const std::string& operation,
                    const std::string& executor, Outcome outcome, Ns now, const Targets& targets, const std::string& reason,
                    Confirmation confirmation) {
    auto* op = find(lane, request);
    if (!op || op->operation_id != operation || op->executor != executor ||
        (lane == Lane::Normal && std::find(targets.begin(), targets.end(), op->target) == targets.end()))
        return deny("EXECUTOR_FENCE");
    if (op->operational_capture || op->power || op->configuration) return deny("CONFIRMATION_DOMAIN_MISMATCH");
    const bool real=confirmation==Confirmation::Logical;
    if (real != op->operational_logic || (real && !op->program))
        return deny("CONFIRMATION_DOMAIN_MISMATCH");
    if (op->program ? !identifier(reason) : !reason.empty()) return deny("INVALID_RESULT_REASON");
    const auto state = outcome_state(outcome);
    const auto result_reason=op->program?reason:std::string("TEST_CONFIRMATION");
    if (op->test_confirmation || op->logical_confirmation) {
        return op->state == state && op->reason==result_reason ? okay(*op, true) : deny("RESULT_CONFLICT");
    }
    if (op->state != State::Executing && op->state != State::Uncertain)
        return deny("RESULT_WITHOUT_BEGIN");
    op->logical_confirmation = real;
    op->test_confirmation = !real;
    change(*op, state, result_reason.c_str(), now);
    if (lane == Lane::Normal) {
        auto& active = resources_.at(op->target).active;
        if (active && *active == request) active.reset();
    }
    return okay(*op);
}
Diagnostics Core::diagnostics() const {
    auto result = diag_;
    result.retained = ledger_.size();
    for (const auto& [target, resource] : resources_) {
        result.queued += resource.queue.size();
        result.normal_active = result.normal_active || resource.active.has_value();
    }
    result.protective_latched = inhibited();
    result.emergency_latched = stops_[1].has_value();
    return result;
}
} // namespace yorik::sch

#pragma once

#include "core.hpp"
#include "safety_fence.hpp"
#include "ownership.hpp"
#include "power.hpp"
#include "network_maintenance.hpp"
#include "motion_ingress.hpp"
#include "motion_speed.hpp"
#include "protocol.hpp"
#include "sch_command_v1.pb.h"

#include <filesystem>

namespace yorik::sch {
// The R02.C launcher is owner-private, cooperative TEST IPC. These configured
// instance IDs are correlation fences, NOT authenticated Linux principals.
// Distinct endpoint capabilities/identities and real authority follow R02.D/E.
struct Bindings {
    std::string operator_instance, protection_instance, normal_executor, protection_executor;
};
// Native ownership launcher: CMD and read-only ownership notice share the
// existing Web capability; other channel capabilities remain distinct.
struct AdapterSupervisor {
    std::filesystem::path lifecycle_path;
    ycl::SharedAccess access;
    std::string instance;
};
struct NativeOwnershipConfig {
    std::filesystem::path command_path;
    ycl::SharedAccess web_access;
    // Omitted by the accepted R02.D.1 test fixture. When present, only logical
    // ownership is enabled; no TEST capture/protection execution is admitted.
    std::optional<AdapterSupervisor> supervisor = std::nullopt;
};
struct SafetyIngress {
    std::filesystem::path path;
    ycl::SharedAccess access;
};
struct LogicIngress {
    std::filesystem::path path;
    ycl::SharedAccess access;
};
struct CaptureIngress {
    std::filesystem::path path;
    ycl::SharedAccess access;
};
// Explicit source-only supervisor binding: fresh pinned boot identities and
// a dedicated port factory. No CLI, Web or default runtime activation.
struct MotionBindingConfig {
    std::string sch_instance, motion_instance;
    MotionBridge::Factory factory;
    bool telemetry_only=false; // immutable launch contract, never inferred from missing feedback
};
class Service {
public:
    // Nonblocking local snapshot only; no RPC, device I/O or waiting here.
    using AuthorityReader = std::function<Authority()>;
    Service(const std::filesystem::path&, Bindings, AuthorityReader,
            std::uint32_t test_result_timeout_ms = 0,
            std::optional<NativeOwnershipConfig> native = std::nullopt,
            std::optional<SafetyIngress> safety = std::nullopt,
            std::optional<LogicIngress> logic = std::nullopt,
            std::optional<CaptureIngress> capture = std::nullopt,
            std::optional<std::filesystem::path> power_marker = std::nullopt,
            logger::Sink* event_sink = nullptr,
            std::optional<MotionBindingConfig> motion = std::nullopt);
    Service(const Service&) = delete;
    Service& operator=(const Service&) = delete;
    void step();
    void close();
private:
    enum class Channel { Cmd, Protect, Exec, ProtectExec, Admin, Safety, Logic, Camera };
    const Bindings bindings_;
    const AuthorityReader authority_;
    const std::string generation_;
    Core core_;
    logger::Sink* event_sink_=nullptr;
    std::optional<PowerExecutor> power_executor_;
    std::optional<NetworkMaintenance> network_;
    std::unique_ptr<MotionOwner> motion_;
    bool motion_protection_latched_=false;
    bool motion_telemetry_only_=false;
    MotionSpeed motion_speed_;
    // Remains zero until a qualified control-capable launch provides yaw.
    double configured_yaw_radps_=0;
#ifdef YORIK_SCH_ISOLATED_MOTION_PROBE
    Ns qualification_until_=0;
#endif
    MotionPolicy motion_policy(Ns now) const;
    void advance_motion(Ns now);
    bool motion_settled(Ns now) const { return !motion_ || motion_->settled(now); }
    bool power_motion_admissible(Ns now) const {
        return !motion_ || (motion_telemetry_only_ ? motion_->telemetry_only_power_admissible(now) : motion_->settled(now));
    }
    std::string power_block(Ns now) const;
    void advance_power(Ns now);
    std::optional<Ownership> ownership_;
    const std::optional<AdapterSupervisor> supervisor_;
    const std::optional<SafetyIngress> safety_config_;
    const std::optional<LogicIngress> logic_config_;
    const std::optional<CaptureIngress> capture_config_;
    std::unique_ptr<ycl::LocalRouter> capture_router_;
    std::unique_ptr<ycl::LocalPublisher> capture_notice_;
    std::string capture_instance_;
    bool capture_active_=false, configuration_observed_=false;
    std::optional<ConfigurationValue> configuration_; // confirmed Vision readback for current grant
    std::string capture_notice_instance_;
    bool capture_notice_active_=false, capture_notice_pending_=false, capture_notice_evidence_=false;
    Ns capture_notice_sequence_=0, next_capture_notice_=0;
    void publish_capture_if_due();
    std::unique_ptr<ycl::LocalRouter> logic_router_;
    std::string logic_instance_;
    bool logic_active_ = false, diagnostic_manual_idle_ = false, program_idle_ = false;
    Ns logic_observed_ = 0, logic_sequence_ = 0;
    bool logic_ready(Ns now) const;
    SafetyFence safety_;
    std::string safety_instance_;
    bool safety_active_ = false;
    std::unique_ptr<ycl::LocalRouter> safety_router_;
    std::string adapter_instance_;
    bool adapter_active_ = false;
    ycl::LocalRouter cmd_, protect_, exec_, protect_exec_;
    std::unique_ptr<ycl::LocalRouter> admin_;
    std::unique_ptr<ycl::LocalPublisher> ownership_notice_;
    OwnershipRevision ownership_revision_;
    struct ObservedOwnership {
        OwnershipView view;
        bool logical;
        std::uint64_t revision;
    };
    std::uint64_t published_ownership_revision_ = 0, ownership_notice_sequence_ = 0;
    Ns next_ownership_announcement_ = 0, published_capture_revision_ = 0;
    bool notice_active() const { return !supervisor_ || adapter_active_; }
    const std::string& notice_instance() const {
        return supervisor_ ? adapter_instance_ : bindings_.operator_instance;
    }
    ObservedOwnership observe_ownership(Ns now);
    void publish_ownership_if_due();
    std::uint64_t malformed_ = 0, reply_unavailable_ = 0, protocol_rejected_ = 0;
    Authority read_authority();
    void reconcile_ownership();
    void serve(ycl::LocalRouter&, Channel, int timeout_ms);
    v1::Reply respond(const v1::Request&, Channel, Ns now);
};
} // namespace yorik::sch

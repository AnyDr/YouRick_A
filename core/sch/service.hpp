#pragma once

#include "core.hpp"
#include "safety_fence.hpp"
#include "ownership.hpp"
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
// Isolated native ownership launcher; only the CMD endpoint is exposed to
// the distinct Web adapter Linux capability. Other channels stay owner-private.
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
class Service {
public:
    // Nonblocking local snapshot only; no RPC, device I/O or waiting here.
    using AuthorityReader = std::function<Authority()>;
    Service(const std::filesystem::path&, Bindings, AuthorityReader,
            std::uint32_t test_result_timeout_ms = 0,
            std::optional<NativeOwnershipConfig> native = std::nullopt,
            std::optional<SafetyIngress> safety = std::nullopt,
            std::optional<LogicIngress> logic = std::nullopt);
    Service(const Service&) = delete;
    Service& operator=(const Service&) = delete;
    void step();
    void close();
private:
    enum class Channel { Cmd, Protect, Exec, ProtectExec, Admin, Safety, Logic };
    const Bindings bindings_;
    const AuthorityReader authority_;
    const std::string generation_;
    Core core_;
    std::optional<Ownership> ownership_;
    const std::optional<AdapterSupervisor> supervisor_;
    const std::optional<SafetyIngress> safety_config_;
    const std::optional<LogicIngress> logic_config_;
    std::unique_ptr<ycl::LocalRouter> logic_router_;
    std::string logic_instance_;
    bool logic_active_ = false;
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
    std::uint64_t malformed_ = 0, reply_unavailable_ = 0, protocol_rejected_ = 0;
    Authority read_authority();
    void reconcile_ownership();
    void serve(ycl::LocalRouter&, Channel, int timeout_ms);
    v1::Reply respond(const v1::Request&, Channel, Ns now);
};
} // namespace yorik::sch

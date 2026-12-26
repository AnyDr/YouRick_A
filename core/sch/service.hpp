#pragma once

#include "core.hpp"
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
struct NativeOwnershipConfig {
    std::filesystem::path command_path;
    ycl::SharedAccess web_access;
};
class Service {
public:
    // Nonblocking local snapshot only; no RPC, device I/O or waiting here.
    using AuthorityReader = std::function<Authority()>;
    Service(const std::filesystem::path&, Bindings, AuthorityReader,
            std::uint32_t test_result_timeout_ms = 0,
            std::optional<NativeOwnershipConfig> native = std::nullopt);
    Service(const Service&) = delete;
    Service& operator=(const Service&) = delete;
    void step();
    void close();
private:
    enum class Channel { Cmd, Protect, Exec, ProtectExec };
    const Bindings bindings_;
    const AuthorityReader authority_;
    const std::string generation_;
    Core core_;
    std::optional<Ownership> ownership_;
    ycl::LocalRouter cmd_, protect_, exec_, protect_exec_;
    std::uint64_t malformed_ = 0, reply_unavailable_ = 0, protocol_rejected_ = 0;
    Authority read_authority();
    void reconcile_ownership();
    void serve(ycl::LocalRouter&, Channel, int timeout_ms);
    v1::Reply respond(const v1::Request&, Channel, Ns now);
};
} // namespace yorik::sch

#pragma once

#include "core.hpp"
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
class Service {
public:
    // Nonblocking local snapshot only; no RPC, device I/O or waiting here.
    using AuthorityReader = std::function<Authority()>;
    Service(const std::filesystem::path&, Bindings, AuthorityReader,
            std::uint32_t test_result_timeout_ms = 0);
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
    ycl::LocalRouter cmd_, protect_, exec_, protect_exec_;
    std::uint64_t malformed_ = 0, reply_unavailable_ = 0, protocol_rejected_ = 0;
    Authority read_authority() const;
    void serve(ycl::LocalRouter&, Channel, int timeout_ms);
    v1::Reply respond(const v1::Request&, Channel, Ns now);
};
} // namespace yorik::sch

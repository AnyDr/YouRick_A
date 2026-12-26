#pragma once

#include "state.hpp"
#include "protocol.hpp"
#include "sdh_state_v1.pb.h"

namespace yorik::sdh {

// Independent, owner-thread SDH runtime. No devices, commands, Web or disk state.
// Explicit shared mode: each dedicated Linux group has one role; only the
// supervisor's lifecycle channel can activate/retire a configured producer.
// Private mode remains the cooperative test boundary, never operational ACL.
class Service {
public:
    struct Principal {
        std::string name;
        gid_t group;
        std::vector<std::string> producers;
    };
    struct Access {
        gid_t readers, lifecycle;
        std::vector<Principal> writers;
    };
    Service(const std::filesystem::path& root, Mode, const std::vector<Binding>&);
    Service(const std::filesystem::path& root, const std::vector<Binding>&, const Access&);
    // One bounded iteration, including freshness with no inbound data.
    void step();
    void close();
    struct Diagnostics {
        std::uint64_t accepted = 0;
        std::uint64_t rejected = 0;
        std::uint64_t uncorrelatable = 0;
        std::uint64_t skipped_sequences = 0;
        std::uint64_t reply_unavailable = 0;
        std::uint64_t publications = 0; // attempts, not subscriber delivery
        std::uint64_t retired_channels = 0;
        std::uint64_t rebind_failures = 0;
    };
    const Diagnostics& diagnostics() const noexcept { return diagnostics_; }
private:
    enum class Channel { Read, Write, Lifecycle };
    struct RouterSlot {
        std::filesystem::path path;
        std::optional<ycl::SharedAccess> access;
        std::unique_ptr<ycl::LocalRouter> router;
        std::uint64_t reopen_at = 0;
        RouterSlot(const std::filesystem::path&, std::optional<ycl::SharedAccess> = std::nullopt);
        void close();
    };
    struct Writer {
        Principal principal;
        RouterSlot endpoint;
    };
    Service(const std::filesystem::path&, Mode, const std::vector<Binding>&,
            const std::optional<Access>&);
    bool poll(RouterSlot&, Channel, const Principal*, int timeout_ms);
    bool handle(ycl::LocalRouter&, Channel, const Principal*, int timeout_ms);
    v1::Reply respond(const v1::Request&, Channel, const Principal*);
    v1::LifecycleStatus lifecycle(const v1::LifecycleRequest&, const ycl::v1::RequestHeader&);
    v1::Snapshot snapshot();
    void publish_if_due();

    const std::string generation_;
    const Mode mode_;
    const std::vector<Binding> bindings_;
    StateStore store_;
    std::unique_ptr<RouterSlot> reader_;
    std::vector<Writer> writers_;
    std::unique_ptr<RouterSlot> admin_;
    std::unique_ptr<ycl::LocalPublisher> publisher_;
    std::optional<std::uint64_t> published_version_;
    std::uint64_t next_announcement_ = 0;
    std::uint64_t next_tick_ = 0;
    Diagnostics diagnostics_;
};

}  // namespace yorik::sdh

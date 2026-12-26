#pragma once

#include "state.hpp"
#include "protocol.hpp"
#include "sdh_state_v1.pb.h"

namespace yorik::sdh {

// Independent, owner-thread SDH runtime. No devices, commands, Web or disk state.
// The isolated local boundary assumes cooperative same-UID peers. Binding
// generations are trusted launcher configuration, not security credentials.
class Service {
public:
    Service(const std::filesystem::path& root, Mode, const std::vector<Binding>&);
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
    };
    const Diagnostics& diagnostics() const noexcept { return diagnostics_; }
private:
    bool handle(ycl::LocalRouter&, bool writer, int timeout_ms);
    v1::Reply respond(const v1::Request&, bool writer);
    v1::Snapshot snapshot();
    void publish_if_due();

    const std::string generation_;
    const Mode mode_;
    const std::vector<Binding> bindings_;
    StateStore store_;
    ycl::LocalRouter reader_;
    ycl::LocalRouter writer_;
    ycl::LocalPublisher publisher_;
    std::optional<std::uint64_t> published_version_;
    std::uint64_t next_announcement_ = 0;
    std::uint64_t next_tick_ = 0;
    Diagnostics diagnostics_;
};

}  // namespace yorik::sdh

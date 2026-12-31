#pragma once

#include "registry.hpp"

#include <thread>

namespace yorik::sdh {

enum class Mode { Live, Test };
enum class Source { Live, Test };
enum class Validity { Valid, Stale, SignalLost, Unknown, Invalid, Unavailable, Uninitialized };
enum class Provenance { Measured, Calculated, Reported, ConfirmedApplied, Fixture };

// This point is sampled by the trusted local receiver, never accepted from
// an external producer as its receipt/publication timestamp.
struct ClockPoint {
    std::uint64_t monotonic_ns;
    std::int64_t utc_ns;
};

struct Binding {
    std::string owner;
    std::string producer;  // configured logical producer identity, not a credential
    std::string generation;
    Source source;
    std::vector<std::string> ids; // one atomic group, exactly one binding per ID
};

struct GroupStatus {
    std::string producer;
    std::string generation;
    bool active;
};
// A trusted activation carries all current generations (fencing) and new
// generations allocated on the server. Loss uses empty replacement strings.
struct GroupTransition {
    std::string producer, expected, replacement;
};

struct Sample {
    std::string id;
    Value value;
    Validity validity = Validity::Unknown;
    std::optional<Provenance> provenance;
    std::optional<std::int64_t> measurement_utc_ns;
    // Age established for this measurement at the receiver's receipt point.
    // Unknown age stays absent; never derive it from a different host's clock.
    std::optional<std::uint64_t> measurement_age_at_receipt_ms;
};

struct Record {
    std::string id;
    Value value;
    Validity validity = Validity::Uninitialized;
    std::optional<Source> source;
    std::optional<Provenance> provenance;
    std::optional<std::string> producer;
    std::optional<std::string> producer_generation;
    std::optional<std::uint64_t> producer_sequence;
    std::optional<std::int64_t> measurement_utc_ns;
    std::optional<std::int64_t> received_utc_ns;
    std::optional<std::uint64_t> received_monotonic_ns;
    std::optional<std::uint64_t> measurement_age_at_receipt_ms;
};

struct SnapshotRecord {
    Record record;
    std::optional<std::uint64_t> age_ms;
    std::optional<std::uint64_t> received_age_ms;
};

struct Snapshot {
    std::uint64_t registry_revision;
    std::string generation;
    std::uint64_t version;
    std::int64_t publication_utc_ns;
    std::vector<SnapshotRecord> records;
};

struct PublishResult {
    std::uint64_t version;
    std::uint64_t skipped_sequences;
};

// Pure RAM, single owning thread. The later receiver will supply authenticated
// binding identity and local clock points. No I/O, devices, IPC, or implicit fallback.
class StateStore {
public:
    StateStore(std::string generation, Mode mode, const std::vector<Binding>&,
               bool initially_active = true);
    StateStore(const StateStore&) = delete;
    StateStore& operator=(const StateStore&) = delete;
    const Registry& registry() const noexcept { return registry_; }
    PublishResult publish(const std::string& producer, const std::string& generation,
                          std::uint64_t sequence, const std::vector<Sample>&, ClockPoint);
    // Loss is explicit evidence, not inferred from missing measurements.
    void signal_lost(const std::string& producer, const std::string& generation, ClockPoint);
    // Trusted generation change retires all prior state for the group.
    // Pass the currently expected generation to fence stale lifecycle requests.
    void restart_producer(const std::string& producer, const std::string& expected_generation,
                          const std::string& new_generation, ClockPoint);
    GroupStatus group_status(const std::string& producer) const;
    // All groups of an authenticated process transition as one transaction.
    void activate_groups(const std::vector<GroupTransition>&, ClockPoint);
    void lose_groups(const std::vector<GroupTransition>&, ClockPoint);
    // Called even with no incoming publications, e.g. by a future event loop timer.
    // Returned snapshots are deep copies; consumer changes cannot mutate the store.
    Snapshot snapshot(ClockPoint);
    // Expire observations on every call, but copy records only for a new
    // version or an unconditional read/heartbeat (no previous version).
    std::optional<Snapshot> snapshot_if_changed(ClockPoint, std::optional<std::uint64_t> previous);
private:
    struct Producer {
        Binding binding;
        std::uint64_t sequence = 0;
        bool active = true;
    };
    using Records = std::map<std::string, Record>;
    void check_clock(ClockPoint) const;
    Producer& producer(const std::string&, const std::string&);
    Record make_record(const Producer&, const Sample&, std::uint64_t, ClockPoint) const;
    void commit(Records&, ClockPoint);
    void transition_groups(const std::vector<GroupTransition>&, ClockPoint,
                           bool activate, bool require_inactive);
    const Registry registry_;
    const std::string generation_;
    const Mode mode_;
    const std::thread::id thread_ = std::this_thread::get_id();
    Records records_;
    std::map<std::string, Producer> producers_;
    std::uint64_t version_ = 0;
    std::optional<std::uint64_t> last_clock_;
};

}  // namespace yorik::sdh

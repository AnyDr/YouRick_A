#include "state.hpp"

#include <algorithm>
#include <set>
#include <type_traits>
#include <utility>

namespace yorik::sdh {
namespace {
constexpr std::uint64_t ns_per_ms = 1000000;

bool identity(const std::string& id) {
    // Opaque local identities. The future YCL receiver checks its UUID/peer
    // identity rules before passing a trusted binding to this core.
    return !id.empty() && id.size() <= 128 &&
        std::all_of(id.begin(), id.end(), [](unsigned char ch) { return ch >= 33 && ch <= 126; });
}

bool allowed_provenance(Provenance p) {
    switch (p) {
    case Provenance::Measured: case Provenance::Calculated: case Provenance::Reported:
    case Provenance::ConfirmedApplied: case Provenance::Fixture: return true;
    }
    return false;
}

Record initial(const std::string& id) {
    Record r;
    r.id = id;
    return r;
}

std::pair<std::optional<std::uint64_t>, std::optional<std::uint64_t>>
ages(const Record& r, ClockPoint now) {
    if (!r.received_monotonic_ns) return {std::nullopt, std::nullopt};
    if (now.monotonic_ns < *r.received_monotonic_ns) throw Error("CLOCK_REGRESSION");
    const auto received = (now.monotonic_ns - *r.received_monotonic_ns) / ns_per_ms;
    if (!r.measurement_age_at_receipt_ms) return {std::nullopt, received};
    // Accepted initial age <= 2^53-1 ms; a uint64 nanosecond interval
    // adds < 2^45 ms. The internal integer sum is exact and cannot overflow.
    // Future Web projection must handle an age beyond the JSON safe range
    // per record, not invalidate the entire SDH snapshot.
    return {*r.measurement_age_at_receipt_ms + received, received};
}

bool should_expire(const Record& r, const Definition& def, ClockPoint now) {
    if (r.source != Source::Live || r.validity != Validity::Valid ||
        !def.freshness_limit_ms) return false;
    const auto [measurement, receipt] = ages(r, now);
    const auto effective = measurement ? measurement : receipt;
    return effective && *effective >= *def.freshness_limit_ms;
}
}  // namespace

StateStore::StateStore(std::string generation, Mode mode, const std::vector<Binding>& bindings,
                       bool initially_active)
    : generation_(std::move(generation)), mode_(mode) {
    if (!identity(generation_) || (mode_ != Mode::Live && mode_ != Mode::Test))
        throw Error("INVALID_STORE_CONFIG");
    for (const auto& entry : registry_.entries()) records_.emplace(entry.first, initial(entry.first));
    std::set<std::string> bound;
    for (const auto& binding : bindings) {
        const auto permitted = mode_ == Mode::Live ? Source::Live : Source::Test;
        if (!identity(binding.owner) || !identity(binding.producer) ||
            !identity(binding.generation) || binding.source != permitted ||
            binding.ids.empty() || binding.ids.size() > records_.size())
            throw Error("INVALID_BINDING");
        for (const auto& id : binding.ids) {
            if (registry_.at(id).owner != binding.owner) throw Error("OWNER_MISMATCH");
            if (!bound.insert(id).second) throw Error("DUPLICATE_BINDING");
        }
        if (!producers_.emplace(binding.producer, Producer{binding, 0, initially_active}).second)
            throw Error("DUPLICATE_PRODUCER");
    }
}

void StateStore::check_clock(ClockPoint now) const {
    if (std::this_thread::get_id() != thread_) throw Error("WRONG_THREAD");
    if (last_clock_ && now.monotonic_ns < *last_clock_) throw Error("CLOCK_REGRESSION");
}

StateStore::Producer& StateStore::producer(const std::string& id, const std::string& generation) {
    const auto found = producers_.find(id);
    if (found == producers_.end()) throw Error("UNKNOWN_PRODUCER");
    if (found->second.binding.generation != generation) throw Error("STALE_GENERATION");
    return found->second;
}

Record StateStore::make_record(const Producer& p, const Sample& s, std::uint64_t seq,
                               ClockPoint now) const {
    const auto& def = registry_.at(s.id);
    registry_.validate(s.id, s.value);
    // Staleness, confirmed loss and uninitialized lifecycle belong to SDH,
    // not to a producer setting a convenient status on a data message.
    switch (s.validity) {
    case Validity::Valid:
        if (s.value.absent()) throw Error("VALUE_REQUIRED");
        break;
    case Validity::Unknown: case Validity::Invalid: case Validity::Unavailable:
        if (!s.value.absent()) throw Error("VALUE_FORBIDDEN");
        break;
    default: throw Error("INVALID_PRODUCER_VALIDITY");
    }
    if (s.provenance && !allowed_provenance(*s.provenance)) throw Error("INVALID_PROVENANCE");
    Record r = initial(s.id);
    r.value = s.value;
    r.validity = s.validity;
    r.source = p.binding.source;
    r.provenance = s.provenance;
    r.producer = p.binding.producer;
    r.producer_generation = p.binding.generation;
    r.producer_sequence = seq;
    if (p.binding.source == Source::Live) {
        if (s.provenance == Provenance::Fixture || (!s.value.absent() && !s.provenance))
            throw Error("INVALID_LIVE_PROVENANCE");
        if (s.measurement_age_at_receipt_ms && (s.value.absent() ||
             *s.measurement_age_at_receipt_ms > max_safe_integer)) throw Error("INVALID_AGE");
        r.measurement_utc_ns = s.measurement_utc_ns;
        r.measurement_age_at_receipt_ms = s.measurement_age_at_receipt_ms;
        r.received_utc_ns = now.utc_ns;
        r.received_monotonic_ns = now.monotonic_ns;
        if (should_expire(r, def, now)) r.validity = Validity::Stale;
    } else {
        if (s.provenance != Provenance::Fixture || s.measurement_utc_ns ||
            s.measurement_age_at_receipt_ms) throw Error("INVALID_TEST_PROVENANCE");
        // TEST is an isolated static fixture, never an actual measurement.
    }
    return r;
}

// Prepare expiry and all group replacements before mutating anything. A
// single owner thread sees either the previous snapshot or the complete commit;
// only changed group values are copied at publication, not the entire store.
void StateStore::commit(Records& staged, ClockPoint now) {
    static_assert(std::is_nothrow_move_assignable_v<Record>);
    std::vector<Record*> expired;
    std::vector<std::pair<Record*, Record*>> replacements;
    for (auto& entry : staged) replacements.emplace_back(&records_.at(entry.first), &entry.second);
    for (auto& entry : records_) {
        if (!staged.count(entry.first) && should_expire(entry.second, registry_.at(entry.first), now))
            expired.push_back(&entry.second);
    }
    if (!expired.empty() || !replacements.empty()) {
        if (version_ >= max_safe_integer) throw Error("VERSION_LIMIT");
        for (auto* record : expired) record->validity = Validity::Stale;
        for (auto [old, replacement] : replacements) *old = std::move(*replacement);
        ++version_;
    }
    last_clock_ = now.monotonic_ns;
}

PublishResult StateStore::publish(const std::string& id, const std::string& gen,
                                  std::uint64_t sequence, const std::vector<Sample>& samples,
                                  ClockPoint now) {
    check_clock(now);
    auto& p = producer(id, gen);
    if (!p.active) throw Error("SOURCE_RECONCILIATION_REQUIRED");
    if (!sequence || sequence > max_safe_integer || sequence <= p.sequence)
        throw Error("INVALID_SEQUENCE");
    if (samples.size() != p.binding.ids.size()) throw Error("INCOMPLETE_GROUP");
    Records staged;
    for (const auto& sample : samples) {
        if (std::find(p.binding.ids.begin(), p.binding.ids.end(), sample.id) == p.binding.ids.end())
            throw Error("UNBOUND_DATA_ID");
        if (staged.count(sample.id)) throw Error("DUPLICATE_SAMPLE");
        staged.emplace(sample.id, make_record(p, sample, sequence, now));
    }
    const auto skipped = sequence - p.sequence - 1;
    commit(staged, now);
    p.sequence = sequence;
    return {version_, skipped};
}

GroupStatus StateStore::group_status(const std::string& id) const {
    if (std::this_thread::get_id() != thread_) throw Error("WRONG_THREAD");
    const auto found = producers_.find(id);
    if (found == producers_.end()) throw Error("UNKNOWN_PRODUCER");
    return {id, found->second.binding.generation, found->second.active};
}

void StateStore::transition_groups(const std::vector<GroupTransition>& changes, ClockPoint now,
                                   bool activate, bool require_inactive) {
    check_clock(now);
    if (changes.empty() || changes.size() > producers_.size()) throw Error("INVALID_LIFECYCLE_GROUPS");
    std::set<std::string> seen, generations;
    for (const auto& entry : producers_) generations.insert(entry.second.binding.generation);
    Records staged;
    std::vector<std::pair<Producer*, std::string>> transitions;
    for (const auto& change : changes) {
        if (!seen.insert(change.producer).second) throw Error("DUPLICATE_PRODUCER");
        auto& p = producer(change.producer, change.expected);
        if (activate) {
            if (require_inactive && p.active) throw Error("PRODUCER_ALREADY_ACTIVE");
            if (!identity(change.replacement) || !generations.insert(change.replacement).second)
                throw Error("INVALID_GENERATION");
            for (const auto& id : p.binding.ids) staged.emplace(id, initial(id));
        } else {
            if (!change.replacement.empty()) throw Error("INVALID_GENERATION");
            if (p.binding.source != Source::Live) throw Error("TEST_HAS_NO_SIGNAL");
            if (!p.active) continue; // same retired generation: no additional state change
            for (const auto& id : p.binding.ids) {
                auto record = records_.at(id);
                record.validity = Validity::SignalLost;
                record.source = Source::Live;
                record.producer = change.producer;
                record.producer_generation = change.expected;
                // Preserve previous observation, sequence and receipt times.
                staged.emplace(id, std::move(record));
            }
        }
        transitions.emplace_back(&p, change.replacement);
    }
    // All validation and allocations are complete; the owner thread cannot
    // expose a partial lifecycle transition between these no-throw mutations.
    commit(staged, now);
    for (auto& [p, replacement] : transitions) {
        if (activate) {
            p->binding.generation.swap(replacement);
            p->sequence = 0;
        }
        p->active = activate;
    }
}

void StateStore::activate_groups(const std::vector<GroupTransition>& changes, ClockPoint now) {
    transition_groups(changes, now, true, true);
}
void StateStore::lose_groups(const std::vector<GroupTransition>& changes, ClockPoint now) {
    transition_groups(changes, now, false, false);
}
void StateStore::signal_lost(const std::string& id, const std::string& gen, ClockPoint now) {
    lose_groups({{id, gen, {}}}, now);
}
void StateStore::restart_producer(const std::string& id, const std::string& expected,
                                  const std::string& replacement, ClockPoint now) {
    // Legacy trusted RAM API; operational activation requires prior retirement.
    transition_groups({{id, expected, replacement}}, now, true, false);
}

Snapshot StateStore::snapshot(ClockPoint now) {
    return *snapshot_if_changed(now, std::nullopt);
}

std::optional<Snapshot> StateStore::snapshot_if_changed(ClockPoint now,
                                                       std::optional<std::uint64_t> previous) {
    check_clock(now);
    Records empty;
    commit(empty, now);
    if (previous && *previous == version_) return std::nullopt;
    Snapshot out{registry_.revision(), generation_, version_, now.utc_ns, {}};
    out.records.reserve(records_.size());
    for (const auto& entry : records_) {
        const auto [measurement, receipt] = ages(entry.second, now);
        out.records.push_back({entry.second, measurement, receipt});
    }
    return out;
}
}  // namespace yorik::sdh

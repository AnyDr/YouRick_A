#include "state.hpp"
#include "../core/motion/telemetry_contract.hpp"
#include <set>

#include <algorithm>
#include <functional>
#include <iostream>
#include <limits>
#include <thread>

using namespace yorik::sdh;
namespace {

void check(bool result, const char* message) {
    if (!result) throw std::runtime_error(message);
}

template<class Action>
void rejects(Action action, const std::string& code) {
    try { action(); } catch (const Error& e) {
        if (e.what() == code) return;
        throw std::runtime_error("expected " + code + ", got " + e.what());
    }
    throw std::runtime_error("expected rejection " + code);
}

ClockPoint at(std::uint64_t ms) { return {ms * 1000000ULL, 1000000000}; }

const SnapshotRecord& lookup(const Snapshot& snapshot, const std::string& id) {
    for (const auto& r : snapshot.records)
        if (r.record.id == id) return r;
    throw std::runtime_error("missing record " + id);
}

Value example(const Definition& def) {
    switch (def.type) {
    case DataType::Boolean: return Value{true};
    case DataType::Integer: return Value{std::int64_t{12}};
    case DataType::Float: return Value{12.5};
    case DataType::String: return Value{std::string("value")};
    case DataType::Enum: return Value{def.enum_values.at(0)};
    case DataType::Object:
        return Value{Value::Object{
            {"nested", Value{Value::Array{Value{true}, Value{std::int64_t{-1}}, Value{2.5}, Value{}}}},
            {"text", Value{std::string("test")}},
        }};
    }
    throw std::runtime_error("unexpected type");
}

Sample valid(const std::string& id, Value value) {
    return {id, std::move(value), Validity::Valid, Provenance::Reported, {}, {}};
}

constexpr char uptime[] = "system.uptime";
constexpr char model[] = "system.identity.model";
constexpr char cores[] = "system.cpu.cores";
constexpr char memory[] = "system.memory.total";

Binding computing(std::initializer_list<std::string> ids = {uptime},
                  Source source = Source::Live) {
    return {"system.computing", "computing", "p1", source, ids};
}
SnapshotRecord read(StateStore& store, std::uint64_t ms, const std::string& id = uptime) {
    auto snapshot = store.snapshot(at(ms));
    return lookup(snapshot, id);
}

void all_registry_ids() {
    Registry registry;
    check(registry.revision() == 11 && registry.entries().size() == 70, "expected revision 11 / 70 IDs");
    const auto& program = registry.at("robot.program.status");
    check(program.update_policy == UpdatePolicy::OnChange && !program.update_interval_ms &&
          program.freshness_limit_ms == 3000, "Program ON_CHANGE, independent freshness limit");
    std::map<std::string, Binding> groups;
    for (const auto& [id, def] : registry.entries()) {
        auto [it, created] = groups.try_emplace(def.owner,
            Binding{def.owner, def.owner, "g1", Source::Live, {}});
        it->second.ids.push_back(id);
        registry.validate(id, example(def));
    }
    std::vector<Binding> bindings;
    for (auto& entry : groups) bindings.push_back(entry.second);
    StateStore store("sdh1", Mode::Live, bindings);
    auto empty = store.snapshot(at(0));
    check(empty.records.size() == 70 && empty.version == 0, "initial cardinality/version");
    for (const auto& r : empty.records)
        check(r.record.validity == Validity::Uninitialized && r.record.value.absent() &&
              !r.record.source && !r.record.received_monotonic_ns, "initial absence");
    std::size_t published = 0;
    for (const auto& binding : bindings) {
        std::vector<Sample> samples;
        for (const auto& id : binding.ids) samples.push_back(valid(id, example(registry.at(id))));
        auto result = store.publish(binding.producer, binding.generation, 1, samples, at(1));
        check(result.skipped_sequences == 0, "initial sequence");
        published += samples.size();
    }
    const auto snapshot = store.snapshot(at(1));
    check(published == 70 && snapshot.version == bindings.size(), "all IDs accepted");
    for (const auto& r : snapshot.records) {
        check(r.record.validity == Validity::Valid && r.record.source == Source::Live &&
              r.record.producer_generation == "g1" && r.record.received_monotonic_ns == 1000000 &&
              !r.age_ms && r.received_age_ms == 0, "typed record/provenance");
    }
}

void motion_registry_groups() {
    namespace m=yorik::motion::telemetry;
    Registry registry;
    std::set<std::string> seen;
    std::vector<Binding> bindings;
    for (const auto& group:m::groups) {
        Binding b{m::owner,group.producer,std::string(group.producer)+".epoch",Source::Live,{}};
        for (std::size_t n=0;n<group.count;++n) {
            const auto& f=group.fields[n];const auto& d=registry.at(f.id);
            check(seen.insert(f.id).second && d.owner==m::owner,"Motion membership");
            check(d.type==(f.unit?DataType::Float:DataType::Object) &&
                  d.unit==(f.unit?std::optional<std::string>(f.unit):std::nullopt),"Motion type/unit");
            check(d.update_policy==UpdatePolicy::Periodic &&
                  d.update_interval_ms==static_cast<std::uint64_t>(group.interval_ms) &&
                  d.freshness_limit_ms==static_cast<std::uint64_t>(group.interval_ms*3),"Motion cadence");
            b.ids.emplace_back(f.id);
        }
        bindings.push_back(std::move(b));
    }
    check(seen.size()==24,"Motion field count");
    for (const auto& [id,def]:registry.entries())
        if (def.owner==m::owner) check(seen.count(id)==1,"Unbound Motion ID");
    StateStore store("sdh1",Mode::Live,bindings);
    for (const auto& b:bindings) {
        std::vector<Sample> samples;
        for (const auto& id:b.ids) samples.push_back(valid(id,example(registry.at(id))));
        store.publish(b.producer,b.generation,1,samples,at(1));
    }
    const auto snapshot=store.snapshot(at(1));
    for (const auto& id:seen) check(lookup(snapshot,id).record.validity==Validity::Valid,"Motion snapshot");
}

void value_validation() {
    Registry r;
    r.validate(uptime, Value{std::int64_t{12}});
    r.validate(uptime, Value{1.0});
    rejects([&] { r.at("unregistered.id"); }, "UNREGISTERED_DATA_ID");
    rejects([&] { r.validate(uptime, Value{true}); }, "INVALID_TYPE");
    rejects([&] { r.validate(memory, Value{1.0}); }, "INVALID_TYPE");
    rejects([&] { r.validate(model, Value{std::int64_t{1}}); }, "INVALID_TYPE");
    rejects([&] { r.validate(cores, Value{Value::Array{}}); }, "INVALID_TYPE");
    rejects([&] { r.validate(memory, Value{std::int64_t{9007199254740992LL}}); }, "INVALID_NUMBER");
    rejects([&] { r.validate(uptime, Value{std::numeric_limits<double>::quiet_NaN()}); }, "INVALID_NUMBER");
    rejects([&] { r.validate(uptime, Value{std::numeric_limits<double>::infinity()}); }, "INVALID_NUMBER");
    rejects([&] { r.validate(cores, Value{Value::Object{{"x", Value{Value::Array{
        Value{std::numeric_limits<double>::infinity()}}}}}}); }, "INVALID_NUMBER");
    rejects([&] { r.validate(model, Value{std::string("\xc0\x80")}); }, "INVALID_UTF8");
    r.validate(model, Value{std::string("\xd0\xb0")});
    rejects([&] { r.validate(model, Value{std::string(65536, 'x')}); }, "VALUE_LIMIT");
    Value nested{std::string("leaf")};
    for (int i = 0; i < 20; ++i) {
        Value::Array layer;
        layer.push_back(std::move(nested));
        nested.data = std::move(layer);
    }
    rejects([&] { r.validate(cores, Value{Value::Object{{"x", nested}}}); }, "VALUE_LIMIT");
    rejects([&] { r.validate(cores, Value{Value::Object{{"x", Value{Value::Array(4096)}}}}); }, "VALUE_LIMIT");
}

void ownership_and_atomicity() {
    auto wrong = computing();
    wrong.owner = "network.os";
    rejects([&] { StateStore s("s", Mode::Live, {wrong}); }, "OWNER_MISMATCH");
    rejects([&] { StateStore s("s", Mode::Live, {computing(), computing()}); }, "DUPLICATE_BINDING");
    StateStore s("s", Mode::Live, {computing({uptime, model})});
    auto publish = [&](std::uint64_t seq, std::vector<Sample> samples) {
        return s.publish("computing", "p1", seq, samples, at(10));
    };
    const auto a = valid(uptime, Value{12.5});
    const auto b = valid(model, Value{std::string("Pi")});
    rejects([&] { publish(1, {a}); }, "INCOMPLETE_GROUP");
    rejects([&] { publish(1, {a, a}); }, "DUPLICATE_SAMPLE");
    rejects([&] { publish(1, {a, valid(memory, Value{std::int64_t{1}})}); }, "UNBOUND_DATA_ID");
    rejects([&] { publish(1, {a, valid(model, Value{true})}); }, "INVALID_TYPE");
    rejects([&] { s.publish("other", "p1", 1, {a,b}, at(10)); }, "UNKNOWN_PRODUCER");
    check(s.snapshot(at(10)).version == 0 && read(s,10).record.validity == Validity::Uninitialized,
          "rejection changed state");
    check(publish(1,{a,b}).version == 1, "commit");
    auto old = s.snapshot(at(10));
    lookup(old, uptime);  // immutable relative to store; returned copy may be changed
    for (auto& rec : old.records) if (rec.record.id == model) rec.record.value.data = std::string("mutated");
    rejects([&] { publish(2,{valid(uptime,Value{99.0}), valid(model,Value{true})}); }, "INVALID_TYPE");
    check(s.snapshot(at(10)).version == 1 && std::get<double>(read(s,10).record.value.data) == 12.5,
          "failed batch mutated valid value");
    check(std::get<std::string>(read(s,10,model).record.value.data) == "Pi", "snapshot aliases store");
    rejects([&] { publish(1,{a,b}); }, "INVALID_SEQUENCE");
    auto result = publish(4,{a,b});
    check(result.version == 2 && result.skipped_sequences == 2, "gap count");
    rejects([&] { s.publish("computing", "old", 5, {a,b}, at(10)); }, "STALE_GENERATION");
}

void freshness_and_clocks() {
    StateStore s("s", Mode::Live, {computing()});
    auto sample = valid(uptime,Value{1.0});
    s.publish("computing","p1",1,{sample},at(100));
    auto before = s.snapshot(at(3099));
    const auto r = lookup(before,uptime);
    check(r.record.validity == Validity::Valid && !r.age_ms && r.received_age_ms == 2999, "receipt bound");
    auto after = s.snapshot({3100000000ULL, -1}); // wall clock adjustment, not freshness
    const auto stale = lookup(after,uptime);
    check(after.version == before.version + 1 && stale.record.validity == Validity::Stale &&
          stale.received_age_ms == 3000 && !stale.age_ms &&
          stale.record.received_monotonic_ns == 100000000, "exact stale threshold");
    check(s.snapshot(at(3101)).version == after.version, "read refreshed state");
    check(lookup(before,uptime).record.validity == Validity::Valid, "old snapshot mutated");
    rejects([&] { s.snapshot(at(1)); }, "CLOCK_REGRESSION");
    sample.measurement_age_at_receipt_ms = 2999;
    sample.measurement_utc_ns = 42;
    s.publish("computing","p1",2,{sample},at(3200));
    check(read(s,3200).age_ms == 2999 && read(s,3200).record.validity == Validity::Valid, "known age");
    check(read(s,3201).record.validity == Validity::Stale, "measurement age threshold");
    sample.measurement_age_at_receipt_ms = max_safe_integer;
    s.publish("computing","p1",3,{sample},at(3202));
    check(read(s,3203).age_ms == max_safe_integer + 1, "exact internal age beyond JSON range");
}

void conditional_snapshot() {
    StateStore s("s", Mode::Live, {computing()});
    auto initial = s.snapshot_if_changed(at(0), std::nullopt);
    check(initial && initial->version == 0, "initial publication");
    check(!s.snapshot_if_changed(at(50), 0), "unchanged tick must not materialize");
    s.publish("computing", "p1", 1, {valid(uptime, Value{12.0})}, at(100));
    auto changed = s.snapshot_if_changed(at(100), 0);
    check(changed && changed->version == 1, "changed version published");
    check(!s.snapshot_if_changed(at(1099), 1), "unchanged valid tick");
    auto heartbeat = s.snapshot_if_changed(at(1100), std::nullopt);
    check(heartbeat && heartbeat->version == 1 &&
          lookup(*heartbeat, uptime).received_age_ms == 1000, "heartbeat has current age");
    check(!s.snapshot_if_changed(at(3099), 1), "not stale before threshold");
    auto expiry = s.snapshot_if_changed(at(3100), 1);
    check(expiry && expiry->version == 2 &&
          lookup(*expiry, uptime).record.validity == Validity::Stale, "idle expiry changes version");
    check(!s.snapshot_if_changed(at(3150), 2), "expiry emitted once");
    rejects([&] { s.snapshot_if_changed(at(3149), 2); }, "CLOCK_REGRESSION");
    s.signal_lost("computing","p1",at(3200));
    auto lost = s.snapshot_if_changed(at(3200), 2);
    check(lost && lost->version == 3 &&
          lookup(*lost, uptime).record.validity == Validity::SignalLost, "explicit loss published");
    s.restart_producer("computing","p1","p2",at(3250));
    auto restarted = s.snapshot_if_changed(at(3250), 3);
    check(restarted && restarted->version == 4 &&
          lookup(*restarted, uptime).record.validity == Validity::Uninitialized, "restart published");
    check(s.snapshot(at(3300)).version == 4, "unconditional read still available");
    check(lookup(*changed, uptime).record.validity == Validity::Valid, "retained snapshot immutable");
}

void independent_groups() {
    Binding other{"system.computing", "other", "o1", Source::Live, {model}};
    StateStore s("s", Mode::Live, {computing(), other});
    s.publish("computing", "p1", 1, {valid(uptime, Value{12.0})}, at(0));
    const auto result = s.publish("other", "o1", 1,
        {valid(model, Value{std::string("Pi")})}, at(3000));
    auto snapshot = s.snapshot(at(3000));
    check(result.version == 2 && snapshot.version == 2, "expiry/publication transaction");
    const auto first = lookup(snapshot, uptime);
    const auto second = lookup(snapshot, model);
    check(first.record.validity == Validity::Stale && first.received_age_ms == 3000 &&
          second.record.validity == Validity::Valid && second.received_age_ms == 0,
          "other group refreshed stale sample");
    s.signal_lost("computing", "p1", at(3001));
    check(read(s,3001,model).record.validity == Validity::Valid, "loss propagated to unrelated group");
}

void lifecycle() {
    StateStore s("s1", Mode::Live, {computing()});
    const auto sample = valid(uptime, Value{8.0});
    s.publish("computing","p1",1,{sample},at(1));
    s.signal_lost("computing","p1",at(2));
    auto rec = read(s,3);
    check(rec.record.validity == Validity::SignalLost && rec.record.received_monotonic_ns == 1000000 &&
          rec.record.producer_sequence == 1 && !rec.record.value.absent(), "loss evidence preserved");
    const auto v = s.snapshot(at(3)).version;
    s.signal_lost("computing","p1",at(3));
    check(s.snapshot(at(3)).version == v, "duplicate loss changes version");
    rejects([&] { s.publish("computing","p1",2,{sample},at(3)); }, "SOURCE_RECONCILIATION_REQUIRED");
    rejects([&] { s.restart_producer("computing","p1","p1",at(3)); }, "INVALID_GENERATION");
    s.restart_producer("computing","p1","p2",at(4));
    check(read(s,4).record.validity == Validity::Uninitialized &&
          read(s,4).record.value.absent() && !read(s,4).received_age_ms, "restart cleared old state");
    rejects([&] { s.publish("computing","p1",2,{sample},at(4)); }, "STALE_GENERATION");
    rejects([&] { s.signal_lost("computing","p1",at(4)); }, "STALE_GENERATION");
    s.publish("computing","p2",1,{sample},at(5));
    check(read(s,5).record.producer_generation == "p2", "fresh generation");
    StateStore restarted("s2", Mode::Live, {computing()});
    check(restarted.snapshot(at(5)).generation == "s2" &&
          read(restarted,5).record.validity == Validity::Uninitialized, "SDH restart");
    restarted.signal_lost("computing","p1",at(6));
    auto first = read(restarted,6);
    check(first.record.validity == Validity::SignalLost && first.record.value.absent() &&
          !first.received_age_ms, "loss before first sample");
}

void principal_lifecycle() {
    Binding other{"system.computing", "other", "o1", Source::Live, {model}};
    StateStore s("s1", Mode::Live, {computing(), other}, false);
    check(!s.group_status("computing").active && !s.group_status("other").active, "initial inactive");
    const auto sample = valid(uptime, Value{8.0});
    rejects([&] { s.publish("computing", "p1", 1, {sample}, at(1)); }, "SOURCE_RECONCILIATION_REQUIRED");
    rejects([&] { s.activate_groups({{"computing","p1","p2"},{"other","wrong","o2"}},at(1)); }, "STALE_GENERATION");
    check(s.snapshot(at(1)).version == 0 && s.group_status("computing").generation == "p1", "partial activation");
    rejects([&] { s.activate_groups({{"computing","p1","p2"},{"other","o1","p2"}},at(1)); }, "INVALID_GENERATION");
    s.activate_groups({{"computing","p1","p2"},{"other","o1","o2"}},at(2));
    check(s.snapshot(at(2)).version == 1 && s.group_status("computing").active &&
          s.group_status("other").active, "atomic activation");
    rejects([&] { s.activate_groups({{"computing","p2","p3"}},at(2)); }, "PRODUCER_ALREADY_ACTIVE");
    s.publish("computing","p2",1,{sample},at(3));
    rejects([&] { s.lose_groups({{"computing","p2",{}},{"other","o1",{}}},at(4)); }, "STALE_GENERATION");
    check(s.group_status("computing").active && read(s,4).record.validity == Validity::Valid, "partial loss");
    s.lose_groups({{"computing","p2",{}},{"other","o2",{}}},at(5));
    auto state = s.snapshot(at(5));
    check(state.version == 3 && lookup(state,uptime).record.validity == Validity::SignalLost &&
          lookup(state,uptime).record.producer_sequence == 1 &&
          lookup(state,model).record.validity == Validity::SignalLost &&
          !lookup(state,model).record.producer_sequence, "atomic loss and preserved provenance");
    s.activate_groups({{"computing","p2","p3"},{"other","o2","o3"}},at(6));
    check(read(s,6).record.validity == Validity::Uninitialized && s.snapshot(at(6)).version == 4,
          "activation clears observations");
    rejects([&] { s.publish("computing","p2",2,{sample},at(6)); }, "STALE_GENERATION");
    s.publish("computing","p3",1,{sample},at(7));
}

void validity_and_test_isolation() {
    StateStore live("live", Mode::Live, {computing()});
    auto s = valid(uptime,Value{4.0});
    auto send = [&](Sample sample) { return live.publish("computing","p1",1,{sample},at(10)); };
    s.provenance = Provenance::Fixture;
    rejects([&] { send(s); }, "INVALID_LIVE_PROVENANCE");
    s.provenance.reset();
    rejects([&] { send(s); }, "INVALID_LIVE_PROVENANCE");
    s.provenance = Provenance::Reported;
    s.validity = Validity::Unknown;
    rejects([&] { send(s); }, "VALUE_FORBIDDEN");
    s.value = Value{};
    s.validity = Validity::Valid;
    rejects([&] { send(s); }, "VALUE_REQUIRED");
    s.validity = Validity::Stale;
    rejects([&] { send(s); }, "INVALID_PRODUCER_VALIDITY");
    s.validity = Validity::Unknown;
    s.measurement_age_at_receipt_ms = 1;
    rejects([&] { send(s); }, "INVALID_AGE");
    s.measurement_age_at_receipt_ms.reset();
    send(s);
    check(read(live,10).record.validity == Validity::Unknown &&
          read(live,10).record.value.absent(), "unknown observation");
    for (auto [seq, status] : {std::pair{2ULL, Validity::Invalid}, std::pair{3ULL, Validity::Unavailable}}) {
        s.validity = status;
        live.publish("computing","p1",seq,{s},at(10));
        check(read(live,10).record.validity == status && read(live,10).record.value.absent(),
              "explicit no-value observation");
    }
    rejects([] { StateStore wrong("s", Mode::Live, {computing({uptime},Source::Test)}); }, "INVALID_BINDING");
    rejects([] { StateStore wrong("s", Mode::Test, {computing()}); }, "INVALID_BINDING");
    StateStore test("test", Mode::Test, {computing({uptime}, Source::Test)});
    s = valid(uptime,Value{4.0});
    rejects([&] { test.publish("computing","p1",1,{s},at(10)); }, "INVALID_TEST_PROVENANCE");
    s.provenance = Provenance::Fixture;
    s.measurement_utc_ns = 42;
    rejects([&] { test.publish("computing","p1",1,{s},at(10)); }, "INVALID_TEST_PROVENANCE");
    s.measurement_utc_ns.reset();
    test.publish("computing","p1",1,{s},at(10));
    auto rec = read(test,1000000000);
    check(rec.record.source == Source::Test && rec.record.validity == Validity::Valid &&
          !rec.age_ms && !rec.received_age_ms, "static TEST, no measurement authority");
    rejects([&] { test.signal_lost("computing","p1",at(1000000000)); }, "TEST_HAS_NO_SIGNAL");
    std::exception_ptr error;
    std::thread wrong([&] {
        try { test.snapshot(at(1000000000)); }
        catch (...) { error = std::current_exception(); }
    });
    wrong.join();
    check(error != nullptr, "cross-thread access permitted");
    rejects([&] { std::rethrow_exception(error); }, "WRONG_THREAD");
}

}  // namespace

int main() {
    const std::pair<const char*, void(*)()> tests[] = {
        {"REGISTRY_ALL_70", all_registry_ids},
        {"MOTION_REGISTRY_GROUPS", motion_registry_groups},
        {"VALUE_VALIDATION_BOUNDS", value_validation},
        {"OWNERSHIP_ATOMICITY_SEQUENCE", ownership_and_atomicity},
        {"FRESHNESS_CLOCKS_SNAPSHOTS", freshness_and_clocks},
        {"CONDITIONAL_SNAPSHOT", conditional_snapshot},
        {"INDEPENDENT_GROUP_FRESHNESS", independent_groups},
        {"LOSS_RESTART_GENERATION", lifecycle},
        {"ATOMIC_PRINCIPAL_LIFECYCLE", principal_lifecycle},
        {"VALIDITY_TEST_ISOLATION_THREAD", validity_and_test_isolation},
    };
    try {
        for (const auto& [name, run] : tests) {
            run();
            std::cout << name << " PASS\n";
        }
    } catch (const std::exception& e) {
        std::cerr << "SDH_CORE_FAILED: " << e.what() << '\n';
        return 1;
    }
    std::cout << "SDH_CORE_PASS (10/10; isolated in-memory tests, no hardware)\n";
}

#include "service.hpp"
#include "wire_value.hpp"

#include <algorithm>
#include <chrono>
#include <utility>
#include <set>
#include <time.h>
#include <unistd.h>

namespace yorik::sdh {
namespace {
constexpr std::uint64_t announcement_ns = 1000000000;
constexpr std::size_t snapshot_limit = ycl::max_message_bytes - 256; // YCL reply envelope
constexpr int idle_poll_ms = 10;
constexpr std::uint64_t tick_ns = 50000000;
constexpr std::uint64_t channel_reopen_ns = 1000000000;

ClockPoint clock_point() {
    timespec ts{};
    if (::clock_gettime(CLOCK_REALTIME, &ts) != 0) throw ycl::Error("CLOCK_UNAVAILABLE");
    return {ycl::monotonic_ns(), static_cast<std::int64_t>(ts.tv_sec) * 1000000000LL + ts.tv_nsec};
}

Value decode(const v1::Value& input, unsigned depth, std::size_t& nodes) {
    if (depth > 16 || nodes == 0) throw Error("VALUE_LIMIT");
    --nodes;
    switch (input.kind_case()) {
    case v1::Value::kNullValue:
        if (!input.null_value()) throw Error("INVALID_NULL");
        return {};
    case v1::Value::kBoolean: return Value{input.boolean()};
    case v1::Value::kInteger: return Value{input.integer()};
    case v1::Value::kReal: return Value{input.real()};
    case v1::Value::kText: return Value{input.text()};
    case v1::Value::kArray: {
        Value::Array result;
        for (const auto& item : input.array().items()) result.push_back(decode(item, depth + 1, nodes));
        return Value{std::move(result)};
    }
    case v1::Value::kObject: {
        Value::Object result;
        for (const auto& entry : input.object().entries()) {
            if (!entry.has_value()) throw Error("MISSING_VALUE");
            if (!result.emplace(entry.key(), decode(entry.value(), depth + 1, nodes)).second)
                throw Error("DUPLICATE_OBJECT_KEY");
        }
        return Value{std::move(result)};
    }
    default: throw Error("MISSING_VALUE");
    }
}

// Enum order is explicitly fenced: the native enums start at zero and the
// wire enums reserve zero for absence/invalid input.
static_assert(static_cast<int>(Validity::Uninitialized) + 1 == v1::UNINITIALIZED);
static_assert(static_cast<int>(Provenance::Fixture) + 1 == v1::FIXTURE);
static_assert(static_cast<int>(Source::Test) + 1 == v1::TEST);

Sample sample(const v1::Sample& input, ClockPoint now) {
    Sample output;
    output.id = input.id();
    if (input.has_value()) {
        std::size_t nodes = 4096;
        output.value = decode(input.value(), 0, nodes);
    }
    switch (input.validity()) {
    case v1::VALID: output.validity = Validity::Valid; break;
    case v1::UNKNOWN: output.validity = Validity::Unknown; break;
    case v1::INVALID: output.validity = Validity::Invalid; break;
    case v1::UNAVAILABLE: output.validity = Validity::Unavailable; break;
    default: throw Error("INVALID_PRODUCER_VALIDITY");
    }
    if (input.provenance() >= v1::MEASURED && input.provenance() <= v1::FIXTURE)
        output.provenance = static_cast<Provenance>(input.provenance() - 1);
    else if (input.provenance() != v1::PROVENANCE_UNSPECIFIED) throw Error("INVALID_PROVENANCE");
    if (input.has_measurement_utc_ns()) output.measurement_utc_ns = input.measurement_utc_ns();
    if (input.has_measurement_monotonic_ns()) {
        if (input.measurement_monotonic_ns() > now.monotonic_ns) throw Error("FUTURE_MEASUREMENT");
        output.measurement_age_at_receipt_ms =
            (now.monotonic_ns - input.measurement_monotonic_ns()) / 1000000;
    }
    return output;
}

void encode_record(const SnapshotRecord& input, v1::Record* output) {
    const auto& r = input.record;
    output->set_id(r.id);
    if (!r.value.absent()) encode_wire_value(r.value, output->mutable_value());
    output->set_validity(static_cast<v1::Validity>(static_cast<int>(r.validity) + 1));
    if (r.source) output->set_source(static_cast<v1::Source>(static_cast<int>(*r.source) + 1));
    if (r.provenance) output->set_provenance(static_cast<v1::Provenance>(static_cast<int>(*r.provenance) + 1));
    if (r.producer) output->set_producer(*r.producer);
    if (r.producer_generation) output->set_producer_generation(*r.producer_generation);
    if (r.producer_sequence) output->set_producer_sequence(*r.producer_sequence);
    if (r.measurement_utc_ns) output->set_measurement_utc_ns(*r.measurement_utc_ns);
    if (r.received_utc_ns) output->set_received_utc_ns(*r.received_utc_ns);
    if (input.age_ms) output->set_age_ms(*input.age_ms);
    if (input.received_age_ms) output->set_received_age_ms(*input.received_age_ms);
}

std::string bytes(const google::protobuf::MessageLite& input) {
    std::string result;
    if (input.ByteSizeLong() > ycl::max_message_bytes || !input.SerializeToString(&result) || result.empty())
        throw ycl::Error("SERIALIZE_FAILED");
    return result;
}

void check_size(const v1::Snapshot& snapshot) {
    if (snapshot.ByteSizeLong() > snapshot_limit) throw Error("SNAPSHOT_TOO_LARGE");
}

v1::Snapshot encode_snapshot(const Snapshot& state, Mode mode, ClockPoint now) {
    v1::Snapshot out;
    out.set_schema_version(1);
    out.set_registry_revision(state.registry_revision);
    out.set_generation(state.generation);
    out.set_version(state.version);
    out.set_publication_utc_ns(state.publication_utc_ns);
    out.set_publication_monotonic_ns(now.monotonic_ns);
    out.set_store_mode(mode == Mode::Live ? v1::LIVE : v1::TEST);
    for (const auto& r : state.records) encode_record(r, out.add_records());
    check_size(out);
    return out;
}

// Before mutation, bound the *entire* potential snapshot, not each request
// independently. Fixed-width age/time/sequence fields cannot grow as time
// advances. Reserve presence for both ages and timestamps, including future
// lifecycle loss of an uninitialized bound group. No durable or second store.
void check_admission(v1::Snapshot candidate, const std::vector<Binding>& bindings,
                     const std::vector<Sample>& incoming) {
    candidate.set_version(1); // nonzero fixed64 occupies maximum wire size
    candidate.set_publication_utc_ns(1);
    candidate.set_publication_monotonic_ns(1);
    for (auto& record : *candidate.mutable_records()) {
        const auto binding = std::find_if(bindings.begin(), bindings.end(), [&](const Binding& b) {
            return std::find(b.ids.begin(), b.ids.end(), record.id()) != b.ids.end();
        });
        if (binding == bindings.end()) continue;
        const auto value = std::find_if(incoming.begin(), incoming.end(), [&](const Sample& s) {
            return s.id == record.id();
        });
        if (value != incoming.end()) {
            record.clear_value();
            if (!value->value.absent()) encode_wire_value(value->value, record.mutable_value());
        }
        record.set_source(v1::LIVE);
        record.set_provenance(v1::CONFIRMED_APPLIED);
        record.set_producer(binding->producer);
        record.set_producer_generation(binding->generation);
        record.set_producer_sequence(1);
        record.set_measurement_utc_ns(1);
        record.set_received_utc_ns(1);
        record.set_age_ms(1);
        record.set_received_age_ms(1);
        record.set_validity(v1::STALE);
    }
    check_size(candidate);
}
} // namespace

Service::RouterSlot::RouterSlot(const std::filesystem::path& endpoint,
                                std::optional<ycl::SharedAccess> policy)
    : path(endpoint), access(policy), router(std::make_unique<ycl::LocalRouter>(path, access)) {}
void Service::RouterSlot::close() {
    if (router) router->close();
}

Service::Service(const std::filesystem::path& root, Mode mode, const std::vector<Binding>& bindings)
    : Service(root, mode, bindings, std::nullopt) {}

Service::Service(const std::filesystem::path& root, const std::vector<Binding>& bindings,
                 const Access& access)
    : Service(root, Mode::Live, bindings, access) {}

Service::Service(const std::filesystem::path& root, Mode mode, const std::vector<Binding>& bindings,
                 const std::optional<Access>& access)
    : generation_(ycl::uuid4()), mode_(mode), bindings_(bindings),
      store_(generation_, mode_, bindings_, !access) {
    std::set<std::string> identities{generation_}, configured;
    for (const auto& b : bindings_) {
        if (!ycl::valid_id(b.generation) || !identities.insert(b.generation).second)
            throw Error("INVALID_BINDING_GENERATION");
        configured.insert(b.producer);
    }
    check_admission(snapshot(), bindings_, {});
    if (!access) {
        Principal all{"private", 0, {configured.begin(), configured.end()}};
        reader_ = std::make_unique<RouterSlot>(root / "snapshot.sock");
        writers_.push_back({std::move(all), RouterSlot(root / "receiver.sock")});
        publisher_ = std::make_unique<ycl::LocalPublisher>(root / "state.sock");
        return;
    }
    // These are static deployment permissions, not registration from a peer.
    std::set<gid_t> gids{access->readers, access->lifecycle};
    std::set<std::string> names{"read", "admin"}, assigned;
    if (::getuid() == 0 || gids.size() != 2 || gids.count(0) || access->writers.empty() ||
        access->writers.size() > configured.size()) throw Error("INVALID_ACCESS_CONFIG");
    for (const auto& peer : access->writers) {
        if (peer.name.empty() || peer.name.size() > 32 || peer.name == "." || peer.name == ".." ||
            !std::all_of(peer.name.begin(), peer.name.end(), [](char c) {
                return (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_' || c == '-';
            }) || !names.insert(peer.name).second || !peer.group || !gids.insert(peer.group).second ||
            peer.producers.empty()) throw Error("INVALID_ACCESS_CONFIG");
        for (const auto& id : peer.producers)
            if (!configured.count(id) || !assigned.insert(id).second) throw Error("INVALID_ACCESS_CONFIG");
    }
    if (assigned != configured) throw Error("INVALID_ACCESS_CONFIG");
    const auto uid = ::getuid();
    reader_ = std::make_unique<RouterSlot>(root / "read/snapshot.sock", ycl::SharedAccess{uid, access->readers});
    publisher_ = std::make_unique<ycl::LocalPublisher>(root / "read/state.sock", ycl::SharedAccess{uid, access->readers});
    for (const auto& peer : access->writers)
        writers_.push_back({peer, RouterSlot(root / peer.name / "receiver.sock",
                                                                  ycl::SharedAccess{uid, peer.group})});
    admin_ = std::make_unique<RouterSlot>(root / "admin/lifecycle.sock", ycl::SharedAccess{uid, access->lifecycle});
}

v1::Snapshot Service::snapshot() {
    const auto now = clock_point();
    return encode_snapshot(store_.snapshot(now), mode_, now);
}

v1::LifecycleStatus Service::lifecycle(const v1::LifecycleRequest& request,
                                        const ycl::v1::RequestHeader& header) {
    if (request.registry_revision() != store_.registry().revision()) throw Error("REGISTRY_MISMATCH");
    const auto writer = std::find_if(writers_.begin(), writers_.end(), [&](const Writer& w) {
        return w.principal.name == request.principal();
    });
    if (writer == writers_.end()) throw Error("UNKNOWN_PRINCIPAL");
    const auto& groups = writer->principal.producers;
    if (request.action() == v1::LIFECYCLE_STATUS) {
        if (request.expected_size()) throw Error("INVALID_LIFECYCLE_REQUEST");
    } else {
        if (request.action() != v1::LIFECYCLE_ACTIVATE && request.action() != v1::LIFECYCLE_LOST)
            throw Error("INVALID_LIFECYCLE_REQUEST");
        if (!header.has_expected_worker_generation()) throw Error("GENERATION_REQUIRED");
        if (static_cast<std::size_t>(request.expected_size()) != groups.size())
            throw Error("INCOMPLETE_LIFECYCLE_GROUPS");
        std::vector<GroupTransition> changes;
        std::map<std::string, std::string> expected;
        for (const auto& item : request.expected()) {
            if (!ycl::valid_id(item.generation()) || !expected.emplace(item.producer(), item.generation()).second)
                throw Error("INVALID_LIFECYCLE_REQUEST");
        }
        const bool activate = request.action() == v1::LIFECYCLE_ACTIVATE;
        for (const auto& id : groups) {
            const auto found = expected.find(id);
            if (found == expected.end()) throw Error("INCOMPLETE_LIFECYCLE_GROUPS");
            auto next = activate ? ycl::uuid4() : std::string{};
            if (next == generation_) throw Error("INVALID_GENERATION");
            changes.push_back({id, found->second, std::move(next)});
        }
        // The supervisor alone supplies evidence of process loss / exclusive
        // launch. Silence or a producer request cannot change this lifecycle.
        if (ycl::validate_request_header(header, generation_, ycl::monotonic_ns()) != ycl::v1::OK)
            throw Error("LIFECYCLE_DEADLINE");
        if (activate) store_.activate_groups(changes, clock_point());
        else store_.lose_groups(changes, clock_point());
    }
    v1::LifecycleStatus result;
    result.set_principal(request.principal());
    for (const auto& id : groups) {
        const auto status = store_.group_status(id);
        auto* group = result.add_groups();
        group->mutable_epoch()->set_producer(status.producer);
        group->mutable_epoch()->set_generation(status.generation);
        group->set_active(status.active);
    }
    return result;
}

v1::Reply Service::respond(const v1::Request& request, Channel channel, const Principal* principal) {
    namespace y = ycl::v1;
    if (!request.has_header()) throw ycl::Error("MISSING_HEADER");
    const auto& h = request.header();
    auto result = ycl::validate_request_header(h, generation_, ycl::monotonic_ns());
    v1::Reply reply;
    if (result == y::OK) {
        try {
            if (channel == Channel::Read && request.has_snapshot()) {
                if (request.snapshot().registry_revision() != store_.registry().revision())
                    throw Error("REGISTRY_MISMATCH");
                *reply.mutable_snapshot() = snapshot();
            } else if (channel == Channel::Lifecycle && request.has_lifecycle()) {
                *reply.mutable_lifecycle() = lifecycle(request.lifecycle(), h);
            } else if (channel == Channel::Write && principal && request.has_publication()) {
                if (!h.has_expected_worker_generation()) throw Error("GENERATION_REQUIRED");
                const auto found = std::find_if(bindings_.begin(), bindings_.end(), [&](const Binding& b) {
                    return std::find(principal->producers.begin(), principal->producers.end(), b.producer)
                                != principal->producers.end() &&
                            store_.group_status(b.producer).generation == h.source_instance_id();
                });
                if (found == bindings_.end()) throw Error("UNBOUND_PRODUCER");
                const auto& batch = request.publication();
                if (batch.registry_revision() != store_.registry().revision()) throw Error("REGISTRY_MISMATCH");
                if (static_cast<std::size_t>(batch.samples_size()) != found->ids.size())
                    throw Error("INCOMPLETE_GROUP");
                // Expiry snapshot before timestamping the prospective receipt.
                auto candidate = snapshot();
                const auto now = clock_point();
                std::vector<Sample> samples;
                std::set<std::string> ids;
                for (const auto& item : batch.samples()) {
                    if (std::find(found->ids.begin(), found->ids.end(), item.id()) == found->ids.end())
                        throw Error("UNBOUND_DATA_ID");
                    if (!ids.insert(item.id()).second) throw Error("DUPLICATE_SAMPLE");
                    samples.push_back(sample(item, now));
                    store_.registry().validate(item.id(), samples.back().value);
                }
                check_admission(std::move(candidate), bindings_, samples);
                result = ycl::validate_request_header(h, generation_, ycl::monotonic_ns());
                if (result == y::OK) {
                    const auto committed = store_.publish(found->producer, h.source_instance_id(),
                                                         batch.sequence(), samples, now);
                    ++diagnostics_.accepted;
                    diagnostics_.skipped_sequences += committed.skipped_sequences;
                    auto* ack = reply.mutable_receipt();
                    ack->set_version(committed.version);
                    ack->set_skipped_sequences(committed.skipped_sequences);
                }
            } else throw Error("ENDPOINT_PAYLOAD_DENIED");
        } catch (const Error& e) {
            reply.clear_payload();
            reply.set_error_code(e.what());
            result = y::INVALID_REQUEST;
        }
    }
    if (result != y::OK) ++diagnostics_.rejected;
    *reply.mutable_header() = ycl::make_reply_header(h, generation_, result);
    return reply;
}

bool Service::poll(RouterSlot& slot, Channel channel, const Principal* principal, int timeout_ms) {
    if (!slot.router && ycl::monotonic_ns() >= slot.reopen_at) {
        try {
            slot.router = std::make_unique<ycl::LocalRouter>(slot.path, slot.access);
        } catch (const ycl::Error&) {
            ++diagnostics_.rebind_failures;
            slot.reopen_at = ycl::monotonic_ns() + channel_reopen_ns;
        } catch (const std::filesystem::filesystem_error&) {
            ++diagnostics_.rebind_failures;
            slot.reopen_at = ycl::monotonic_ns() + channel_reopen_ns;
        }
    }
    if (!slot.router) {
        if (timeout_ms) std::this_thread::sleep_for(std::chrono::milliseconds(timeout_ms));
        return false;
    }
    try {
        return handle(*slot.router, channel, principal, timeout_ms);
    } catch (const ycl::Error& e) {
        const std::string code = e.what();
        // A non-cooperating authorized peer can send malformed multipart data.
        // Retire only that already-closed shared channel, not the state owner.
        // Private-test transport retains its existing fail-stop behavior.
        if (!slot.access || (code != "FRAMING_LIMIT" && code != "RECEIVE_FAILED" && code != "SEND_FAILED"))
            throw;
        slot.router.reset();
        ++diagnostics_.retired_channels;
        slot.reopen_at = ycl::monotonic_ns() + channel_reopen_ns;
        return true;
    }
}

bool Service::handle(ycl::LocalRouter& router, Channel channel, const Principal* principal, int timeout_ms) {
    std::optional<ycl::RoutedMessage> message;
    try {
        message = router.receive(timeout_ms);
    } catch (const ycl::Error& e) {
        // Only recoverable malformed single requests are dropped. A retired
        // endpoint / fatal framing error stops the isolated service.
        const std::string code = e.what();
        if (code != "INVALID_FRAMING" && code != "INVALID_SIZE" && code != "INVALID_ROUTE") throw;
        ++diagnostics_.uncorrelatable;
        return true;
    }
    if (!message) return false;
    v1::Request request;
    if (!request.ParseFromString(message->payload) || !request.has_header() ||
        !ycl::valid_id(request.header().source_instance_id()) ||
        !ycl::valid_id(request.header().correlation_id())) {
        ++diagnostics_.uncorrelatable;
        return true;
    }
    auto reply = respond(request, channel, principal);
    // An absent reader cannot roll back an admitted state update.
    try {
        router.reply(*message, bytes(reply));
    } catch (const ycl::Error& e) {
        if (std::string(e.what()) != "ROUTE_UNAVAILABLE") throw;
        ++diagnostics_.reply_unavailable;
    }
    return true;
}

void Service::publish_if_due() {
    const auto now = clock_point();
    // Freshness still advances on every tick; unchanged records need no
    // deep copy or wire encoding until the independent announcement is due.
    auto state = store_.snapshot_if_changed(
        now, now.monotonic_ns >= next_announcement_ ? std::nullopt : published_version_);
    if (!state) return;
    publisher_->publish(bytes(encode_snapshot(*state, mode_, now)));
    ++diagnostics_.publications;
    published_version_ = state->version;
    next_announcement_ = now.monotonic_ns + announcement_ns;
}
void Service::step() {
    // Trusted loss/activation takes precedence over pending writer messages.
    bool changed = admin_ && poll(*admin_, Channel::Lifecycle, nullptr, 0);
    for (auto& writer : writers_)
        changed = poll(writer.endpoint, Channel::Write, &writer.principal, 0) || changed;
    poll(*reader_, Channel::Read, nullptr, changed ? 0 : idle_poll_ms);
    const auto now = ycl::monotonic_ns();
    if (changed || now >= next_tick_) {
        publish_if_due();
        next_tick_ = now + tick_ns;
    }
}
void Service::close() {
    publisher_->close();
    if (admin_) admin_->close();
    for (auto& writer : writers_) writer.endpoint.close();
    reader_->close();
}
}  // namespace yorik::sdh

#include "service.hpp"

#include <algorithm>
#include <utility>
#include <set>
#include <time.h>
#include <type_traits>

namespace yorik::sdh {
namespace {
constexpr std::uint64_t announcement_ns = 1000000000;
constexpr std::size_t snapshot_limit = ycl::max_message_bytes - 256; // YCL reply envelope
constexpr int idle_poll_ms = 10;
constexpr std::uint64_t tick_ns = 50000000;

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

void encode(const Value& input, v1::Value* output) {
    std::visit([&](const auto& item) {
        using T = std::decay_t<decltype(item)>;
        if constexpr (std::is_same_v<T, std::monostate>) output->set_null_value(true);
        else if constexpr (std::is_same_v<T, bool>) output->set_boolean(item);
        else if constexpr (std::is_same_v<T, std::int64_t>) output->set_integer(item);
        else if constexpr (std::is_same_v<T, double>) output->set_real(item);
        else if constexpr (std::is_same_v<T, std::string>) output->set_text(item);
        else if constexpr (std::is_same_v<T, Value::Array>) {
            auto* array = output->mutable_array();
            for (const auto& value : item) encode(value, array->add_items());
        } else {
            auto* object = output->mutable_object();
            for (const auto& [key, value] : item) {
                auto* entry = object->add_entries();
                entry->set_key(key);
                encode(value, entry->mutable_value());
            }
        }
    }, input.data);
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
    if (!r.value.absent()) encode(r.value, output->mutable_value());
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
            if (!value->value.absent()) encode(value->value, record.mutable_value());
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

Service::Service(const std::filesystem::path& root, Mode mode, const std::vector<Binding>& bindings)
    : generation_(ycl::uuid4()), mode_(mode), bindings_(bindings), store_(generation_, mode_, bindings_),
      reader_(root / "snapshot.sock"), writer_(root / "receiver.sock"), publisher_(root / "state.sock") {
    std::set<std::string> identities;
    for (const auto& b : bindings_)
        if (!ycl::valid_id(b.generation) || !identities.insert(b.generation).second)
            throw Error("INVALID_BINDING_GENERATION");
    check_admission(snapshot(), bindings_, {});
}

v1::Snapshot Service::snapshot() {
    const auto now = clock_point();
    auto state = store_.snapshot(now);
    v1::Snapshot out;
    out.set_schema_version(1);
    out.set_registry_revision(state.registry_revision);
    out.set_generation(state.generation);
    out.set_version(state.version);
    out.set_publication_utc_ns(state.publication_utc_ns);
    out.set_publication_monotonic_ns(now.monotonic_ns);
    out.set_store_mode(mode_ == Mode::Live ? v1::LIVE : v1::TEST);
    for (const auto& r : state.records) encode_record(r, out.add_records());
    check_size(out);
    return out;
}

v1::Reply Service::respond(const v1::Request& request, bool writer) {
    namespace y = ycl::v1;
    if (!request.has_header()) throw ycl::Error("MISSING_HEADER");
    const auto& h = request.header();
    auto result = ycl::validate_request_header(h, generation_, ycl::monotonic_ns());
    v1::Reply reply;
    if (result == y::OK) {
        try {
            if (!writer && request.has_snapshot()) {
                if (request.snapshot().registry_revision() != store_.registry().revision())
                    throw Error("REGISTRY_MISMATCH");
                *reply.mutable_snapshot() = snapshot();
            } else if (writer && request.has_publication()) {
                if (!h.has_expected_worker_generation()) throw Error("GENERATION_REQUIRED");
                const auto found = std::find_if(bindings_.begin(), bindings_.end(), [&](const Binding& b) {
                    return b.generation == h.source_instance_id();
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
                    const auto committed = store_.publish(found->producer, found->generation,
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

bool Service::handle(ycl::LocalRouter& router, bool writer, int timeout_ms) {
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
    auto reply = respond(request, writer);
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
    auto state = snapshot();
    const auto now = ycl::monotonic_ns();
    if (!published_version_ || *published_version_ != state.version() || now >= next_announcement_) {
        publisher_.publish(bytes(state));
        ++diagnostics_.publications;
        published_version_ = state.version();
        next_announcement_ = now + announcement_ns;
    }
}
void Service::step() {
    const bool wrote = handle(writer_, true, 0);
    handle(reader_, false, wrote ? 0 : idle_poll_ms);
    const auto now = ycl::monotonic_ns();
    if (wrote || now >= next_tick_) {
        publish_if_due();
        next_tick_ = now + tick_ns;
    }
}
void Service::close() {
    publisher_.close();
    writer_.close();
    reader_.close();
}
}  // namespace yorik::sdh

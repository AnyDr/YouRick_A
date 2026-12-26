#include "protocol.hpp"

namespace yorik::ycl {
namespace {
template<class Message>
Message parse(const std::string& data) {
    if (data.empty() || data.size() > max_message_bytes) throw Error("INVALID_SIZE");
    Message message;
    if (!message.ParseFromString(data)) throw Error("MALFORMED");
    return message;
}
template<class Message>
std::string serialize(const Message& message) {
    std::string data;
    if (!message.SerializeToString(&data)) throw Error("SERIALIZE_FAILED");
    return data;
}
}  // namespace

bool valid_id(const std::string& id) {
    if (id.size() != 36 || id[14] != '4' ||
        std::string("89ab").find(id[19]) == std::string::npos) return false;
    for (std::size_t i = 0; i < id.size(); ++i) {
        const auto c = id[i];
        if (i == 8 || i == 13 || i == 18 || i == 23) {
            if (c != '-') return false;
        } else if (!(c >= '0' && c <= '9') && !(c >= 'a' && c <= 'f')) {
            return false;
        }
    }
    return true;
}

v1::ResultCode validate_request_header(const v1::RequestHeader& h,
                                       const std::string& generation, std::uint64_t now_ns) {
    if (!valid_id(h.correlation_id()) || !valid_id(h.source_instance_id()))
        throw Error("INVALID_IDENTITY");
    if (!valid_id(generation)) throw std::invalid_argument("invalid local worker generation");
    if (h.protocol_version() != version) return v1::UNSUPPORTED_VERSION;
    if (h.deadline_monotonic_ns() <= now_ns) return v1::DEADLINE_EXPIRED;
    if (h.deadline_monotonic_ns() - now_ns > max_timeout_ms * 1000000ULL)
        return v1::INVALID_REQUEST;
    if (h.has_expected_worker_generation()) {
        if (!valid_id(h.expected_worker_generation())) return v1::INVALID_REQUEST;
        if (h.expected_worker_generation() != generation) return v1::STALE_GENERATION;
    }
    return v1::OK;
}

v1::RequestHeader make_request_header(const std::string& source, int timeout_ms,
                                     const std::optional<std::string>& expected) {
    if (!valid_id(source) || timeout_ms < 1 || timeout_ms > max_timeout_ms ||
        (expected && !valid_id(*expected))) throw std::invalid_argument("invalid request header");
    v1::RequestHeader h;
    h.set_protocol_version(version);
    h.set_correlation_id(uuid4());
    h.set_source_instance_id(source);
    h.set_deadline_monotonic_ns(monotonic_ns() + timeout_ms * 1000000ULL);
    if (expected) h.set_expected_worker_generation(*expected);
    return h;
}

v1::ReplyHeader make_reply_header(const v1::RequestHeader& request, const std::string& generation,
                                 v1::ResultCode result) {
    v1::ReplyHeader h;
    h.set_protocol_version(version);
    h.set_correlation_id(request.correlation_id());
    h.set_source_instance_id(request.source_instance_id());
    h.set_worker_generation(generation);
    h.set_result(result);
    return h;
}

void validate_reply_header(const v1::ReplyHeader& h, const v1::RequestHeader& sent) {
    if (h.protocol_version() != version) throw Error("UNSUPPORTED_VERSION");
    if (h.correlation_id() != sent.correlation_id() ||
        h.source_instance_id() != sent.source_instance_id() || !valid_id(h.worker_generation()))
        throw Error("CORRELATION_MISMATCH");
    if (monotonic_ns() >= sent.deadline_monotonic_ns()) throw Error("DEADLINE_EXPIRED");
    switch (h.result()) {
    case v1::OK:
        if (sent.has_expected_worker_generation() &&
            sent.expected_worker_generation() != h.worker_generation())
            throw Error("STALE_GENERATION");
        break;
    case v1::UNSUPPORTED_VERSION:
    case v1::INVALID_REQUEST:
    case v1::DEADLINE_EXPIRED:
    case v1::STALE_GENERATION:
        break;
    default:
        throw Error("UNKNOWN_RESULT");
    }
}

std::string respond_health(const std::string& data, const std::string& generation) {
    auto request = parse<v1::Request>(data);
    if (!request.has_header()) throw Error("MISSING_HEADER");
    auto result = validate_request_header(request.header(), generation, monotonic_ns());
    if (result == v1::OK && !request.has_health()) result = v1::INVALID_REQUEST;
    v1::Reply reply;
    *reply.mutable_header() = make_reply_header(request.header(), generation, result);
    if (result == v1::OK) reply.mutable_health();
    return serialize(reply);
}

HealthClient::HealthClient(const std::filesystem::path& path) : transport_(path), source_(uuid4()) {}

v1::Reply HealthClient::probe(int timeout_ms, const std::optional<std::string>& expected) {
    v1::Request request;
    *request.mutable_header() = make_request_header(source_, timeout_ms, expected);
    request.mutable_health();
    const auto data = transport_.exchange(serialize(request), timeout_ms);
    try {
        auto reply = parse<v1::Reply>(data);
        if (!reply.has_header()) throw Error("MISSING_HEADER");
        validate_reply_header(reply.header(), request.header());
        if (reply.has_health() != (reply.header().result() == v1::OK))
            throw Error("INVALID_PAYLOAD");
        return reply;
    } catch (...) {
        transport_.close();
        throw;
    }
}
}  // namespace yorik::ycl

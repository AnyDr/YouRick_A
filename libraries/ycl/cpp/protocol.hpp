#pragma once

#include "transport.hpp"
#include "ycl_transport_v1.pb.h"

namespace yorik::ycl {
inline constexpr std::uint32_t version = 1;

// Local Pi CLOCK_MONOTONIC, same boot only; IDs are not credentials.
bool valid_id(const std::string&);
v1::ResultCode validate_request_header(const v1::RequestHeader&,
                                       const std::string& generation, std::uint64_t now_ns);
v1::RequestHeader make_request_header(const std::string& source, int timeout_ms,
                                     const std::optional<std::string>& expected = std::nullopt);
v1::ReplyHeader make_reply_header(const v1::RequestHeader&, const std::string& generation,
                                 v1::ResultCode);
void validate_reply_header(const v1::ReplyHeader&, const v1::RequestHeader&);
std::string respond_health(const std::string&, const std::string& generation);

class HealthClient {
public:
    explicit HealthClient(const std::filesystem::path&);
    v1::Reply probe(int timeout_ms = 1000,
                    const std::optional<std::string>& expected = std::nullopt);
    void close() { transport_.close(); }
private:
    LocalDealer transport_;
    const std::string source_;
};
}  // namespace yorik::ycl

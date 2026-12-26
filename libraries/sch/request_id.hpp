#pragma once

#include <algorithm>
#include <charconv>
#include <cstdint>
#include <optional>
#include <string_view>

namespace yorik::sch {
// This is a business-command identity, not a YCL correlation/instance UUID.
// The deadline is canonical decimal; changing it changes the request ID.
struct RequestIdentity {
    std::string_view generation;
    std::uint64_t start_by;
};
inline bool request_id_component(std::string_view value) {
    return !value.empty() && value.size() <= 36 &&
        std::all_of(value.begin(), value.end(), [](unsigned char c) {
            return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
                   (c >= '0' && c <= '9') || c == '_' || c == '-' || c == '.';
        });
}
inline std::optional<RequestIdentity> parse_request_id(std::string_view value) {
    if (value.size() > 128) return std::nullopt;
    const auto first = value.find(':');
    if (first == std::string_view::npos) return std::nullopt;
    const auto second = value.find(':', first + 1);
    if (second == std::string_view::npos) return std::nullopt;
    const auto generation = value.substr(0, first);
    const auto deadline = value.substr(first + 1, second - first - 1);
    const auto nonce = value.substr(second + 1);
    if (!request_id_component(generation) || !request_id_component(nonce) ||
        deadline.empty() || (deadline.size() > 1 && deadline.front() == '0')) return std::nullopt;
    std::uint64_t start_by = 0;
    const auto end = deadline.data() + deadline.size();
    const auto parsed = std::from_chars(deadline.data(), end, start_by);
    if (parsed.ec != std::errc{} || parsed.ptr != end) return std::nullopt;
    return RequestIdentity{generation, start_by};
}
} // namespace yorik::sch

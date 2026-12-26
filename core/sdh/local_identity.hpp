#pragma once

#include <charconv>
#include <cstdint>
#include <limits>
#include <stdexcept>
#include <string_view>

namespace yorik::sdh {
// Numeric IDs are supervisor-provided Linux configuration, not wire claims.
inline std::uint32_t local_identity(std::string_view text) {
    std::uint32_t id{};
    const auto result = std::from_chars(text.data(), text.data() + text.size(), id);
    if (result.ec != std::errc{} || result.ptr != text.data() + text.size() ||
        !id || id == std::numeric_limits<std::uint32_t>::max())
        throw std::invalid_argument("INVALID_LOCAL_IDENTITY");
    return id;
}
} // namespace yorik::sdh

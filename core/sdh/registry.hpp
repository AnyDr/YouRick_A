#pragma once

#include <cstdint>
#include <map>
#include <optional>
#include <stdexcept>
#include <string>
#include <variant>
#include <vector>

namespace yorik::sdh {
inline constexpr std::uint64_t max_safe_integer = 9007199254740991ULL;

enum class DataType { Boolean, Integer, Float, String, Enum, Object };
enum class UpdatePolicy { Periodic, OnChange, OnDelta, OnEvent, Disabled };

// Preserve exact integer vs floating-point semantics of the existing registry.
// monostate is absence/null, not an observed zero.
struct Value {
    using Array = std::vector<Value>;
    using Object = std::map<std::string, Value>;
    std::variant<std::monostate, bool, std::int64_t, double, std::string, Array, Object> data;
    bool absent() const noexcept { return std::holds_alternative<std::monostate>(data); }
};

struct Definition {
    std::string id;
    std::string owner;
    DataType type;
    std::optional<std::string> unit;
    UpdatePolicy update_policy;
    std::optional<std::uint64_t> update_interval_ms;
    std::optional<std::uint64_t> freshness_limit_ms;
    std::string access_policy;  // descriptive label, not authentication
    std::uint64_t schema_version;
    std::vector<std::string> enum_values;
};

class Error : public std::runtime_error {
public:
    explicit Error(const std::string& code) : std::runtime_error(code) {}
};

// Built from the one canonical JSON manifest, not from a hand-maintained table.
class Registry {
public:
    Registry();
    std::uint64_t revision() const noexcept { return revision_; }
    const std::map<std::string, Definition>& entries() const noexcept { return entries_; }
    const Definition& at(const std::string& id) const;
    void validate(const std::string& id, const Value&) const;
private:
    std::uint64_t revision_;
    std::map<std::string, Definition> entries_;
};
}  // namespace yorik::sdh

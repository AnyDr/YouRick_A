#include "registry.hpp"
#include "registry_generated.hpp"

#include <algorithm>
#include <cmath>
#include <type_traits>
#include <utility>

namespace yorik::sdh {
namespace {
// Provisional local resource bounds, not serialized wire sizes. Each accepted
// value is limited independently; the store additionally has fixed registry cardinality.
constexpr std::size_t value_budget = 64 * 1024;
constexpr std::size_t max_depth = 16;
constexpr std::size_t max_nodes = 4096;

void debit(std::size_t& remaining, std::size_t amount) {
    if (amount > remaining) throw Error("VALUE_LIMIT");
    remaining -= amount;
}

// Strict UTF-8, excluding overlong sequences, surrogates and > U+10FFFF.
bool utf8(const std::string& s) {
    for (std::size_t i = 0; i < s.size();) {
        const auto first = static_cast<unsigned char>(s[i++]);
        if (first < 0x80) continue;
        unsigned n{}, cp{}, minimum{};
        if (first >= 0xc2 && first <= 0xdf) { n = 1; cp = first & 0x1f; minimum = 0x80; }
        else if (first >= 0xe0 && first <= 0xef) { n = 2; cp = first & 0x0f; minimum = 0x800; }
        else if (first >= 0xf0 && first <= 0xf4) { n = 3; cp = first & 0x07; minimum = 0x10000; }
        else return false;
        if (n > s.size() - i) return false;
        while (n--) {
            const auto next = static_cast<unsigned char>(s[i++]);
            if ((next & 0xc0) != 0x80) return false;
            cp = (cp << 6) | (next & 0x3f);
        }
        if (cp < minimum || cp > 0x10ffff || (cp >= 0xd800 && cp <= 0xdfff)) return false;
    }
    return true;
}

void validate_text(const std::string& text, std::size_t& bytes) {
    debit(bytes, text.size());
    if (!utf8(text)) throw Error("INVALID_UTF8");
}

void validate_json(const Value& value, std::size_t depth, std::size_t& bytes, std::size_t& nodes) {
    if (depth > max_depth || !nodes) throw Error("VALUE_LIMIT");
    --nodes;
    debit(bytes, 8);  // conservative bookkeeping, not a byte-accurate wire size
    std::visit([&](const auto& datum) {
        using T = std::decay_t<decltype(datum)>;
        if constexpr (std::is_same_v<T, std::int64_t>) {
            constexpr auto limit = static_cast<std::int64_t>(max_safe_integer);
            if (datum < -limit || datum > limit) throw Error("INVALID_NUMBER");
        } else if constexpr (std::is_same_v<T, double>) {
            if (!std::isfinite(datum)) throw Error("INVALID_NUMBER");
        } else if constexpr (std::is_same_v<T, std::string>) {
            validate_text(datum, bytes);
        } else if constexpr (std::is_same_v<T, Value::Array>) {
            for (const auto& child : datum) validate_json(child, depth + 1, bytes, nodes);
        } else if constexpr (std::is_same_v<T, Value::Object>) {
            for (const auto& item : datum) {
                validate_text(item.first, bytes);
                validate_json(item.second, depth + 1, bytes, nodes);
            }
        }
    }, value.data);
}
}  // namespace

Registry::Registry() : revision_(generated::revision) {
    for (auto definition : generated::definitions()) {
        const auto id = definition.id;
        if (!entries_.emplace(id, std::move(definition)).second)
            throw Error("DUPLICATE_DATA_ID");
    }
    if (entries_.empty()) throw Error("EMPTY_REGISTRY");
}

const Definition& Registry::at(const std::string& id) const {
    const auto it = entries_.find(id);
    if (it == entries_.end()) throw Error("UNREGISTERED_DATA_ID");
    return it->second;
}

void Registry::validate(const std::string& id, const Value& value) const {
    const auto& def = at(id);
    if (value.absent()) return;
    bool valid = false;
    switch (def.type) {
    case DataType::Boolean: valid = std::holds_alternative<bool>(value.data); break;
    case DataType::Integer: valid = std::holds_alternative<std::int64_t>(value.data); break;
    case DataType::Float: valid = std::holds_alternative<std::int64_t>(value.data) ||
                                  std::holds_alternative<double>(value.data); break;
    case DataType::String: valid = std::holds_alternative<std::string>(value.data); break;
    case DataType::Enum:
        if (auto text = std::get_if<std::string>(&value.data))
            valid = std::find(def.enum_values.begin(), def.enum_values.end(), *text) != def.enum_values.end();
        break;
    case DataType::Object: valid = std::holds_alternative<Value::Object>(value.data); break;
    }
    if (!valid) throw Error("INVALID_TYPE");
    std::size_t bytes = value_budget, nodes = max_nodes;
    validate_json(value, 0, bytes, nodes);
}
}  // namespace yorik::sdh

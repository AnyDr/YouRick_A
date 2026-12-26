#pragma once

#include "registry.hpp"
#include "sdh_state_v1.pb.h"
#include <type_traits>

namespace yorik::sdh {
// The output must be a fresh/cleared Value. Use the same typed encoding in
// publications and snapshots; no JSON intermediate or separate value model.
inline void encode_wire_value(const Value& input, v1::Value* output) {
    std::visit([&](const auto& item) {
        using T = std::decay_t<decltype(item)>;
        if constexpr (std::is_same_v<T, std::monostate>) output->set_null_value(true);
        else if constexpr (std::is_same_v<T, bool>) output->set_boolean(item);
        else if constexpr (std::is_same_v<T, std::int64_t>) output->set_integer(item);
        else if constexpr (std::is_same_v<T, double>) output->set_real(item);
        else if constexpr (std::is_same_v<T, std::string>) output->set_text(item);
        else if constexpr (std::is_same_v<T, Value::Array>) {
            auto* array = output->mutable_array();
            for (const auto& value : item) encode_wire_value(value, array->add_items());
        } else {
            auto* object = output->mutable_object();
            for (const auto& [key, value] : item) {
                auto* entry = object->add_entries();
                entry->set_key(key);
                encode_wire_value(value, entry->mutable_value());
            }
        }
    }, input.data);
}
} // namespace yorik::sdh

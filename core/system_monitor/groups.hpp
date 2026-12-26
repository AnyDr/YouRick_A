#pragma once

#include "state.hpp"
#include <array>
#include <set>

namespace yorik::system_monitor {

enum class Group { Computing, Storage, Network };

struct GroupSpec {
    Group kind;
    std::string owner, producer;
    std::vector<std::string> ids;
    std::uint64_t interval_ms;
};

// Binding membership is explicit; ownership, cadence and type semantics come
// from the one generated canonical SDH registry. No second registry.
using Groups = std::array<GroupSpec, 3>;
using Generations = std::array<std::string, 3>;

inline Groups groups(const sdh::Registry& registry) {
    Groups result{{
        {Group::Computing,"system.computing","system.monitor.computing",
         {"system.identity.model","system.uptime","system.cpu.utilization","system.cpu.cores",
          "system.cpu.temperature","system.cpu.load_average","system.cooling.fan_speed",
          "system.memory.total","system.memory.available","system.memory.swap.total","system.memory.swap.free"},0},
        {Group::Storage,"system.computing","system.monitor.storage",
         {"system.storage.total","system.storage.free","system.storage.used"},0},
        {Group::Network,"network.os","system.monitor.network",{"network.interfaces"},0}
    }};
    std::set<std::string> bound;
    for (auto& group : result) {
        for (const auto& id : group.ids) {
            const auto& def = registry.at(id);
            if (def.owner != group.owner || def.update_policy != sdh::UpdatePolicy::Periodic ||
                !def.update_interval_ms || !*def.update_interval_ms ||
                *def.update_interval_ms > 60000 || !def.freshness_limit_ms ||
                *def.freshness_limit_ms < *def.update_interval_ms ||
                (group.interval_ms && group.interval_ms != *def.update_interval_ms) ||
                !bound.insert(id).second) throw sdh::Error("MONITOR_REGISTRY_MISMATCH");
            group.interval_ms = *def.update_interval_ms;
        }
    }
    return result;
}

inline std::vector<sdh::Binding> bindings(const Groups& specs, const Generations& generations) {
    std::vector<sdh::Binding> result;
    for (std::size_t i = 0; i < specs.size(); ++i)
        result.push_back({specs[i].owner, specs[i].producer, generations[i], sdh::Source::Live, specs[i].ids});
    return result;
}

} // namespace yorik::system_monitor

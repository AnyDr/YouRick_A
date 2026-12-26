#pragma once

#include "state.hpp"
#include <array>
#include <set>

namespace yorik::system_monitor {

enum class Group { Computing, Storage, Network, Profile };

struct GroupSpec {
    Group kind;
    std::string owner, producer;
    std::vector<std::string> ids;
    std::uint64_t interval_ms;
};

// Acquisition cadence is independent of Registry delivery policy. Explicit
// existing acquisition groups and the separate root-view adapter retain their
// own producer epochs. The canonical registry validates ownership/freshness.
using Groups = std::array<GroupSpec, 4>;
using Generations = std::array<std::string, 4>;

inline Groups groups(const sdh::Registry& registry) {
    Groups result{{
        {Group::Computing,"system.computing","system.monitor.computing",
         {"system.identity.model","system.uptime","system.cpu.utilization","system.cpu.cores",
          "system.cpu.temperature","system.cpu.load_average","system.cooling.fan_speed",
          "system.memory.total","system.memory.available","system.memory.swap.total","system.memory.swap.free"},1000},
        {Group::Storage,"system.computing","system.monitor.storage",
         {"system.storage.total","system.storage.free","system.storage.used"},5000},
        {Group::Network,"network.os","system.monitor.network",{"network.interfaces"},1000},
        {Group::Profile,"network.management","network.management.profile",{"network.profile"},1000}
    }};
    std::set<std::string> bound;
    for (auto& group : result) {
        for (const auto& id : group.ids) {
            const auto& def = registry.at(id);
            const bool periodic = def.update_policy == sdh::UpdatePolicy::Periodic &&
                                  def.update_interval_ms == group.interval_ms;
            const bool on_change = def.update_policy == sdh::UpdatePolicy::OnChange &&
                                   !def.update_interval_ms;
            if (def.owner != group.owner || !(periodic || on_change) ||
                !def.freshness_limit_ms || *def.freshness_limit_ms < group.interval_ms ||
                !bound.insert(id).second) throw sdh::Error("MONITOR_REGISTRY_MISMATCH");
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

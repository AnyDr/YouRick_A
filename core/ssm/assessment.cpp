#include "assessment.hpp"
#include "groups.hpp"
#include <set>

namespace yorik::ssm {
std::map<std::string,std::string> observation_sources(const sdh::Registry& registry) {
    std::map<std::string,std::string> expected;
    for (const auto& group : system_monitor::groups(registry)) {
        // Transaction profile visibility is not an OS safety observation.
        if (group.kind == system_monitor::Group::Profile) continue;
        for (const auto& id : group.ids) expected.emplace(id,group.producer);
    }
    return expected;
}
bool same_coverage(const Assessment& a, const Assessment& b) noexcept {
    return a.coverage==b.coverage && a.expected==b.expected && a.current==b.current &&
           a.unknown_measurement_age==b.unknown_measurement_age;
}
Assessment assess(const sdh::Registry& registry, bool live_snapshot,
                  std::uint64_t revision, std::uint64_t publication_ns,
                  std::uint64_t now_ns, const std::vector<Evidence>& evidence) {
    const auto expected=observation_sources(registry);
    Assessment result;
    result.expected = expected.size();
    if (!live_snapshot || revision != registry.revision() || !publication_ns ||
        publication_ns > now_ns) return result;
    const auto elapsed = now_ns-publication_ns;
    const auto elapsed_ms = elapsed/1000000 + (elapsed%1000000 != 0);
    std::set<std::string> seen;
    for (const auto& item : evidence) {
        if (!seen.insert(item.id).second) return Assessment{Coverage::Unknown,result.expected};
        auto found = expected.find(item.id);
        if (found == expected.end() || item.producer != found->second ||
            !item.valid_live_observation || !item.received_age_ms) continue;
        const auto limit = *registry.at(item.id).freshness_limit_ms;
        auto fresh = [&](std::uint64_t age) {
            return elapsed_ms < limit && age < limit-elapsed_ms;
        };
        if (!fresh(*item.received_age_ms) ||
            (item.measurement_age_ms && !fresh(*item.measurement_age_ms))) continue;
        ++result.current;
        if (!item.measurement_age_ms) ++result.unknown_measurement_age;
    }
    result.coverage = result.current == result.expected ? Coverage::Current :
                      result.current ? Coverage::Partial : Coverage::Unknown;
    return result;
}
const char* name(Coverage c) noexcept {
    switch (c) {
        case Coverage::Current: return "CURRENT";
        case Coverage::Partial: return "PARTIAL";
        default: return "UNKNOWN";
    }
}
}

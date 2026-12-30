#pragma once
#include "registry.hpp"
#include <map>
#include <vector>

namespace yorik::ssm {
// Observation coverage only. It is not a safety verdict or command admission.
enum class Coverage { Unknown, Partial, Current };
struct Evidence {
    std::string id, producer;
    bool valid_live_observation = false;
    std::optional<std::uint64_t> received_age_ms, measurement_age_ms;
    bool diagnostic_ready = false;
    bool storage_settled = false;
};
struct Assessment {
    Coverage coverage = Coverage::Unknown;
    std::size_t expected = 0, current = 0, unknown_measurement_age = 0;
    // Zero = no scoped evidence; never extends a source freshness deadline.
    std::uint64_t capture_evidence_until = 0;
    std::uint64_t storage_settled_observation = 0, storage_settled_until = 0;
    // Current authentic propulsion observation, independent of its readiness.
    // Never a global allow or a second positive propulsion permit.
    std::uint64_t motion_evidence_until = 0;
    // No qualified global hardware evidence or unrestricted permission exists.
    bool physical_execution_allowed() const noexcept { return false; }
};
// Shared membership for assessment and relevant-observation wakeups.
std::map<std::string,std::string> observation_sources(const sdh::Registry&);
std::map<std::string,std::string> relevant_sources(const sdh::Registry&);
bool diagnostic_ready(const std::string& id,const sdh::Value&);
bool storage_settled(const sdh::Value&);
bool same_coverage(const Assessment&, const Assessment&) noexcept;
Assessment assess(const sdh::Registry&, bool live_snapshot,
                  std::uint64_t registry_revision, std::uint64_t publication_ns,
                  std::uint64_t now_ns, const std::vector<Evidence>&);
const char* name(Coverage) noexcept;
}

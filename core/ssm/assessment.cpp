#include "assessment.hpp"
#include "groups.hpp"
#include <set>
#include <algorithm>
#include <limits>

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
namespace {
constexpr const char* motion_status_id="motion.propulsion.status";
constexpr const char* motion_status_source="motion.propulsion.diagnostics";
const std::map<std::string,std::string> capture_sources{
    {"camera.cam01.status","vision.camera.cam01"},
    {"storage.service.status","storage.service.status"}
};
}
std::map<std::string,std::string> relevant_sources(const sdh::Registry& registry) {
    auto result=observation_sources(registry);
    // Registry 8 isolated/previous releases contain no peripheral definitions.
    for (const auto& source : capture_sources)
        if (registry.entries().count(source.first)) result.insert(source);
    if (registry.entries().count(motion_status_id)) result.emplace(motion_status_id,motion_status_source);
    return result;
}
bool diagnostic_ready(const std::string& id,const sdh::Value& value) {
    const auto* obj=std::get_if<sdh::Value::Object>(&value.data);
    if (!obj) return false;
    const auto field=[&](const char* key)->const sdh::Value* {
        const auto it=obj->find(key); return it==obj->end()?nullptr:&it->second;
    };
    const auto yes=[&](const char* key) {
        const auto* v=field(key); return v && std::get_if<bool>(&v->data) && std::get<bool>(v->data);
    };
    if (id==motion_status_id) {
        const auto text=[&](const char* key)->const std::string* {
            const auto* v=field(key); return v?std::get_if<std::string>(&v->data):nullptr;
        };
        const auto *phase=text("phase"), *fault=text("fault");
        // IDLE is not sufficient: actual encoder/battery readiness must be
        // present. Do not demand standstill during an authorized active
        // gesture; SCH independently verifies fresh stop before admission.
        return phase && fault && *fault=="NONE" &&
            (*phase=="IDLE" || *phase=="ENABLING" || *phase=="ARMED") &&
            yes("running") && yes("feedback_ready") && yes("esc_fresh") &&
            yes("battery_fresh") && yes("encoder_valid");
    }
    const auto* state=field("state");
    const auto* error=field("error_code");
    if (!state || !error || !error->absent() || !std::get_if<std::string>(&state->data) ||
        std::get<std::string>(state->data)!="READY") return false;
    if (id=="camera.cam01.status") return yes("owns_device"); // preview readiness is not exposure permission
    if (id=="storage.service.status") return yes("writer_ready") && yes("writable");
    return false;
}
bool storage_settled(const sdh::Value& value) {
    const auto* obj=std::get_if<sdh::Value::Object>(&value.data);
    if (!obj) return false;
    const auto field=[&](const char* key)->const sdh::Value* {
        const auto it=obj->find(key); return it==obj->end()?nullptr:&it->second;
    };
    const auto *state=field("state"), *ready=field("writer_ready"), *count=field("unresolved_count"), *error=field("error_code");
    return state && std::get_if<std::string>(&state->data) && std::get<std::string>(state->data)=="READY"
        && ready && std::get_if<bool>(&ready->data) && std::get<bool>(ready->data)
        && count && std::get_if<std::int64_t>(&count->data) && std::get<std::int64_t>(count->data)==0
        && error && error->absent();
}
bool same_coverage(const Assessment& a, const Assessment& b) noexcept {
    return a.coverage==b.coverage && a.expected==b.expected && a.current==b.current &&
           a.unknown_measurement_age==b.unknown_measurement_age &&
           bool(a.capture_evidence_until)==bool(b.capture_evidence_until) &&
           bool(a.storage_settled_until)==bool(b.storage_settled_until) &&
           bool(a.motion_evidence_until)==bool(b.motion_evidence_until);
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
    std::map<std::string,std::uint64_t> capture_deadlines;
    for (const auto& item : evidence) {
        if (!seen.insert(item.id).second) return Assessment{Coverage::Unknown,result.expected};
        if (item.id==motion_status_id && registry.entries().count(item.id) &&
            item.producer==motion_status_source && item.valid_live_observation &&
            item.diagnostic_ready && item.received_age_ms && item.measurement_age_ms) {
            // Derive only from the actual status record. Bound by the
            // existing SSM heartbeat freshness, round down one ms, never
            // refresh merely because the same snapshot is read again.
            const auto limit=std::min<std::uint64_t>(*registry.at(item.id).freshness_limit_ms,3000);
            const auto age=std::max(*item.received_age_ms,*item.measurement_age_ms);
            if (age<limit && limit-age>1) {
                const auto remaining_ns=(limit-age-1)*1000000ULL;
                if (publication_ns<=std::numeric_limits<std::uint64_t>::max()-remaining_ns &&
                    publication_ns+remaining_ns>now_ns)
                    result.motion_evidence_until=publication_ns+remaining_ns;
            }
        }
        auto target=capture_sources.find(item.id);
        if (target!=capture_sources.end() && registry.entries().count(item.id) &&
            item.producer==target->second && item.valid_live_observation && item.diagnostic_ready &&
            item.received_age_ms && item.measurement_age_ms) {
            const auto limit=*registry.at(item.id).freshness_limit_ms;
            const auto age=std::max(*item.received_age_ms,*item.measurement_age_ms);
            // Snapshot ages are integer milliseconds. Round conservatively,
            // include transport elapsed time, and avoid re-timestamping sources.
            if (age<limit && limit-age>1) {
                const auto remaining_ns=(limit-age-1)*1000000ULL;
                if (publication_ns<=std::numeric_limits<std::uint64_t>::max()-remaining_ns &&
                    publication_ns+remaining_ns>now_ns)
                    capture_deadlines.emplace(item.id,publication_ns+remaining_ns);
            }
        }
        if (item.id=="storage.service.status" && registry.entries().count(item.id) &&
            item.producer=="storage.service.status" && item.valid_live_observation &&
            item.storage_settled && item.received_age_ms && item.measurement_age_ms) {
            const auto limit=*registry.at(item.id).freshness_limit_ms;
            const auto age=std::max(*item.received_age_ms,*item.measurement_age_ms);
            // Ages are integer milliseconds: subtract one extra ms for
            // a conservative lower bound of the true source observation.
            if (age<limit && limit-age>1 && publication_ns>(age+1)*1000000ULL &&
                publication_ns<=std::numeric_limits<std::uint64_t>::max()-(limit-age-1)*1000000ULL &&
                publication_ns+(limit-age-1)*1000000ULL>now_ns) {
                result.storage_settled_observation=publication_ns-(age+1)*1000000ULL;
                result.storage_settled_until=publication_ns+(limit-age-1)*1000000ULL;
            }
        }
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
    if (capture_deadlines.size()==capture_sources.size()) {
        result.capture_evidence_until=std::min(capture_deadlines.at("camera.cam01.status"),
                                                capture_deadlines.at("storage.service.status"));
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

#pragma once
#include <cstdint>
#include <string>

namespace yorik::sch {
// One owning SCH loop. Diagnostic heartbeat expiry is not a qualified
// physical watchdog. Global restriction and scoped diagnostic evidence are distinct.
class SafetyFence {
public:
    static constexpr std::uint64_t freshness_ns = 3000000000ULL;
    bool receive(std::uint64_t sequence, std::uint64_t observed, const std::string& cause,
                 std::uint64_t now, std::uint64_t capture_evidence_until = 0,
                 std::uint64_t settled_observation=0, std::uint64_t settled_until=0,
                 std::uint64_t motion_evidence_until=0) {
        if (!sequence || sequence <= sequence_ || !observed || observed <= observed_ ||
            observed > now || now-observed >= freshness_ns ||
            (cause != "HARDWARE_UNQUALIFIED" && cause != "SDH_UNAVAILABLE" &&
             cause != "OBSERVATIONS_INCOMPLETE") ||
            (capture_evidence_until && (cause=="SDH_UNAVAILABLE" ||
                capture_evidence_until<=observed || capture_evidence_until-observed>freshness_ns)) ||
            (motion_evidence_until && (cause=="SDH_UNAVAILABLE" ||
                motion_evidence_until<=observed || motion_evidence_until-observed>freshness_ns)) ||
            (bool(settled_observation)!=bool(settled_until)) ||
            (settled_until && (cause=="SDH_UNAVAILABLE" || settled_observation>observed ||
                settled_until<=observed || settled_until-observed>freshness_ns ||
                settled_until-settled_observation>freshness_ns))) return false;
        sequence_=sequence; observed_=observed; cause_=cause;
        capture_evidence_until_=capture_evidence_until;
        motion_evidence_until_=motion_evidence_until;
        settled_observation_=settled_observation; settled_until_=settled_until;
        return true;
    }
    bool capture_allowed(std::uint64_t now) const noexcept {
        return observed_ && now>=observed_ && now< capture_evidence_until_ && now-observed_<freshness_ns;
    }
    std::uint64_t motion_deadline(std::uint64_t now) const noexcept {
        return observed_ && now>=observed_ && now-observed_<freshness_ns &&
            now<motion_evidence_until_ ? motion_evidence_until_ : 0;
    }
    bool storage_settled(std::uint64_t now,std::uint64_t after=0) const noexcept {
        return observed_ && now>=observed_ && now-observed_<freshness_ns && now<settled_until_ && settled_observation_>after;
    }
    const char* status(std::uint64_t now) const noexcept {
        if (!observed_ || now<observed_ || now-observed_>=freshness_ns) return "SSM_UNAVAILABLE";
        return cause_.c_str();
    }
private:
    std::uint64_t sequence_=0, observed_=0;
    std::string cause_;
    std::uint64_t capture_evidence_until_=0, settled_observation_=0, settled_until_=0, motion_evidence_until_=0;
};
}

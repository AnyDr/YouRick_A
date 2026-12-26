#pragma once
#include <cstdint>
#include <string>

namespace yorik::sch {
// One owning SCH loop. Diagnostic heartbeat expiry is not a qualified
// physical watchdog. This slice accepts restrictions only, never permission.
class SafetyFence {
public:
    static constexpr std::uint64_t freshness_ns = 3000000000ULL;
    bool receive(std::uint64_t sequence, std::uint64_t observed, const std::string& cause,
                 std::uint64_t now) {
        if (!sequence || sequence <= sequence_ || !observed || observed <= observed_ ||
            observed > now || now-observed >= freshness_ns ||
            (cause != "HARDWARE_UNQUALIFIED" && cause != "SDH_UNAVAILABLE" &&
             cause != "OBSERVATIONS_INCOMPLETE")) return false;
        sequence_=sequence; observed_=observed; cause_=cause;
        return true;
    }
    const char* status(std::uint64_t now) const noexcept {
        if (!observed_ || now<observed_ || now-observed_>=freshness_ns) return "SSM_UNAVAILABLE";
        return cause_.c_str();
    }
private:
    std::uint64_t sequence_=0, observed_=0;
    std::string cause_;
};
}

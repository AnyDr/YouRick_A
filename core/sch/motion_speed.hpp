#pragma once
#include "core.hpp"
#include "../motion/kinematics.hpp"
#include <algorithm>
#include <array>
#include <cmath>

namespace yorik::sch {
// One boot-local SCH selection; the UI selects a percentage, not a velocity.
// The same cap limits all four wheels including simultaneous drive/slide/turn.
class MotionSpeed {
public:
    static constexpr double pi=3.14159265358979323846;
    static constexpr std::array<std::uint32_t,4> options{25,50,75,100};
    static constexpr std::uint32_t default_percent=25;
    static constexpr std::uint32_t wheel_cap(std::uint32_t percent) noexcept {
        // Integral commands may never exceed the nominal fractional cap.
        return motion::Mecanum::max_command_rpm*percent/100;
    }
    std::uint64_t revision() const noexcept { return revision_; }
    std::uint32_t selected_percent() const noexcept { return selected_; }
    const char* select(std::uint32_t value,std::uint64_t expected,bool authorized,bool settled_idle) {
        if (!authorized) return "MOTION_CONTEXT_FENCE";
        if (!settled_idle) return "MOTION_SPEED_NOT_READY";
        if (!expected || expected!=revision_) return "MOTION_SPEED_REVISION_CHANGED";
        if (std::find(options.begin(),options.end(),value)==options.end())
            return "INVALID_MOTION_SPEED";
        if (selected_==value) return "OK"; // no semantic revision for unchanged value
        if (revision_>=9007199254740991ULL) return "MOTION_SPEED_REVISION_EXHAUSTED";
        selected_=value; ++revision_;
        return "OK";
    }
    motion::MotionLimits limits(double qualified_yaw_radps) const noexcept {
        if (!std::isfinite(qualified_yaw_radps) || qualified_yaw_radps<=0)
            return {};
        const double cap=wheel_cap(selected_);
        // The existing independent yaw bound and half-speed slide remain.
        // Common wheel saturation is enforced by Mecanum::inverse.
        return {cap*pi*motion::original_mecanum.diameter_m/60.0,
                qualified_yaw_radps,cap};
    }
private:
    std::uint64_t revision_=1;
    std::uint32_t selected_=default_percent;
};
}

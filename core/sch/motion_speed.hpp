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
    static constexpr double turn_max_radps=2*pi/3; // 120 deg/s commissioning ceiling
    static constexpr double rpm_to_translation=pi*motion::original_mecanum.diameter_m/60.0;
    static constexpr double rpm_to_yaw=rpm_to_translation/
        ((motion::original_mecanum.wheelbase_m+motion::original_mecanum.track_m)*0.5);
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
        // Scale the useful pivot range rather than the absolute yaw ceiling.
        // Never increase a lower configured cap; common saturation remains in Motion.
        const double maximum=std::min(cap,qualified_yaw_radps/rpm_to_yaw);
        const double minimum=motion::Mecanum::min_working_rpm;
        const double turn_cap=maximum<minimum?maximum:
            std::floor(minimum+(maximum-minimum)*selected_/100.0+1e-9);
        return {cap*rpm_to_translation,
                std::min(qualified_yaw_radps,turn_cap*rpm_to_yaw),cap};
    }
private:
    std::uint64_t revision_=1;
    std::uint32_t selected_=default_percent;
};
}

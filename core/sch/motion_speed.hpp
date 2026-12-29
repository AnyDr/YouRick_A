#pragma once
#include "core.hpp"
#include "../motion/kinematics.hpp"
#include <algorithm>
#include <array>
#include <cmath>

namespace yorik::sch {
// One boot-local SCH selection; the UI receives the catalogue by readback.
// Integer mm/s avoids floating-point equality in the configuration contract.
class MotionSpeed {
public:
    static constexpr double pi=3.14159265358979323846;
    static constexpr double nominal_max_mps=motion::Mecanum::max_command_rpm*
        pi*motion::original_mecanum.diameter_m/60.0;
    static constexpr std::uint32_t max_mmps=static_cast<std::uint32_t>(nominal_max_mps*1000);
    static constexpr auto options=[] {
        std::array<std::uint32_t,max_mmps/250+1> values{};
        for (std::size_t i=0;i<values.size()-1;++i) values[i]=250*(i+1);
        values.back()=max_mmps;
        return values;
    }();
    std::uint64_t revision() const noexcept { return revision_; }
    std::uint32_t selected_mmps() const noexcept { return selected_; } // 0 = not selected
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
        // No lower-limit boost. The independent physical wheel ceiling
        // remains 950 even at a low longitudinal setting.
        if (!selected_ || !std::isfinite(qualified_yaw_radps) || qualified_yaw_radps<=0)
            return {};
        return {selected_/1000.0,qualified_yaw_radps,motion::Mecanum::max_command_rpm};
    }
private:
    std::uint64_t revision_=1;
    std::uint32_t selected_=0;
};
}

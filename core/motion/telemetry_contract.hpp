#pragma once
#include <array>

namespace yorik::motion::telemetry {
// Existing Registry 10 IDs and the two independent atomic producer groups.
// Cadence is checked against the canonical registry at the actual wire owner.
inline constexpr const char* owner="motion.propulsion";
inline constexpr const char* battery_producer="motion.propulsion.battery";
inline constexpr const char* velocity_producer="motion.propulsion.velocity";
inline constexpr const char* battery_id="power.battery.dji.soc";
inline constexpr std::array<const char*,3> velocity_ids={
    "motion.velocity.x.measured","motion.velocity.y.measured","motion.yaw_rate.measured"};
inline constexpr int battery_ms=1000, velocity_ms=100;
}

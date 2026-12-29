#pragma once
#include <array>
#include <cstddef>

namespace yorik::motion {
enum class TelemetryGroup { Battery, Velocity, Imu, Diagnostics };
namespace telemetry {
// Registry 11: four atomic groups, independent publication sequences.
// Unit nullptr denotes an SDH object; scalar fields are Float.
inline constexpr const char* owner="motion.propulsion";
struct Field { const char* id; const char* unit; };
inline constexpr std::array<Field,5> battery_fields{{
    {"power.battery.dji.soc","%"},{"power.battery.dji.voltage","V"},
    {"power.battery.dji.current","A"},{"power.battery.dji.temperature","°C"},
    {"power.battery.dji.power","W"}}};
inline constexpr std::array<Field,9> velocity_fields{{
    {"motion.velocity.x.measured","m/s"},{"motion.velocity.y.measured","m/s"},{"motion.yaw_rate.measured","°/s"},
    {"motion.wheel.fr.rpm.measured","RPM"},{"motion.wheel.fl.rpm.measured","RPM"},
    {"motion.wheel.rl.rpm.measured","RPM"},{"motion.wheel.rr.rpm.measured","RPM"},
    {"motion.wheels.esc",nullptr},{"motion.odometry.encoder_pose",nullptr}}};
inline constexpr std::array<Field,9> imu_fields{{
    {"motion.dji.imu.acceleration.x","m/s²"},{"motion.dji.imu.angular_velocity.x","°/s"},
    {"motion.dji.imu.acceleration.y","m/s²"},{"motion.dji.imu.angular_velocity.y","°/s"},
    {"motion.dji.imu.acceleration.z","m/s²"},{"motion.dji.imu.angular_velocity.z","°/s"},
    {"motion.dji.attitude.roll","°"},{"motion.dji.attitude.pitch","°"},{"motion.dji.attitude.yaw","°"}}};
inline constexpr std::array<Field,1> diagnostic_fields{{{"motion.propulsion.status",nullptr}}};
struct Group {
    TelemetryGroup kind; const char* producer; int interval_ms;
    const Field* fields; std::size_t count;
};
inline constexpr std::array<Group,4> groups{{
    {TelemetryGroup::Battery,"motion.propulsion.battery",1000,battery_fields.data(),battery_fields.size()},
    {TelemetryGroup::Velocity,"motion.propulsion.velocity",100,velocity_fields.data(),velocity_fields.size()},
    {TelemetryGroup::Imu,"motion.propulsion.imu",100,imu_fields.data(),imu_fields.size()},
    {TelemetryGroup::Diagnostics,"motion.propulsion.diagnostics",1000,diagnostic_fields.data(),diagnostic_fields.size()}
}};
}
}

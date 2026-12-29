#pragma once
#include <array>
#include <cstdint>
#include <optional>

namespace yorik::motion {
using WheelRpm = std::array<double, 4>;
using CommandRpm = std::array<int16_t, 4>;
// Body axes: +x forward, +y left, +yaw counterclockwise (rad/s).
struct Twist { double vx = 0, vy = 0, yaw = 0; };
struct MecanumProfile {
    // Measured centre-to-centre distances; no defaults for unmeasured geometry.
    double wheelbase_m;
    double track_m;
    double diameter_m = 0.100;
};
// Owner-measured centre distances; nominal diameter pending loaded calibration.
inline constexpr MecanumProfile original_mecanum{0.200,0.200,0.100};
struct MotionLimits {
    double translation_mps;
    double yaw_radps;
    double wheel_rpm;
};
struct WheelTarget {
    CommandRpm raw{};  // FR, FL, RL, RR; physical forward signs +,-,-,+.
    WheelRpm ideal_normalized{};
    bool limited = false;
    bool below_working_minimum = false;
};
class Mecanum {
public:
    static constexpr int max_command_rpm = 950;
    static constexpr int min_working_rpm = 15;
    static constexpr int encoder_counts = 32768;
    // Initial command-shaping profile, pending loaded physical qualification.
    // 20 RPM pure turn at the measured geometry is 30 deg/s nominal.
    static constexpr double initial_yaw_radps = 3.14159265358979323846/6;
    static constexpr double command_slew_rpm_s = 300;
    static constexpr std::array<int,4> polarity{1,-1,-1,1};
    explicit Mecanum(MecanumProfile profile);
    // Inputs already in SI units. Slide is limited to 50% of translation limit.
    // A sub-minimum wheel component is flagged and zeroed, never boosted.
    std::optional<WheelTarget> inverse(Twist body, MotionLimits limits) const;
    // Interpolate the continuous, already-limited wheel vector with a common
    // factor. Requires unchanged limits within a gesture; quantization and
    // the measured deadband are applied once, after interpolation.
    static std::optional<WheelTarget> slew(const WheelRpm& previous, WheelTarget desired,
                                          double elapsed_s, double wheel_cap);
    std::optional<Twist> forward(const WheelRpm& normalized_rpm) const;
private:
    MecanumProfile profile_;
};
}

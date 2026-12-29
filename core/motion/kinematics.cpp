#include "kinematics.hpp"
#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace yorik::motion {
namespace {
constexpr double pi = 3.14159265358979323846;
bool positive(double v) { return std::isfinite(v) && v > 0; }
}
Mecanum::Mecanum(MecanumProfile p) : profile_(p) {
    if (!positive(p.wheelbase_m) || !positive(p.track_m) || !positive(p.diameter_m) ||
        !std::isfinite(p.wheelbase_m + p.track_m))
        throw std::invalid_argument("invalid Mecanum geometry");
}
std::optional<WheelTarget> Mecanum::inverse(Twist b, MotionLimits l) const {
    if (!std::isfinite(b.vx) || !std::isfinite(b.vy) || !std::isfinite(b.yaw) ||
        !positive(l.translation_mps) || !positive(l.yaw_radps) || !positive(l.wheel_rpm) ||
        l.wheel_rpm > max_command_rpm)
        return {};
    WheelTarget out;
    double s = 1;
    const auto magnitude = std::hypot(b.vx,b.vy);
    if (!std::isfinite(magnitude)) return {};
    if (magnitude > l.translation_mps) s = std::min(s, l.translation_mps/magnitude);
    if (std::abs(b.vy) > l.translation_mps*0.5)
        s = std::min(s, l.translation_mps*0.5/std::abs(b.vy));
    out.limited = s < 1;
    b.vx *= s; b.vy *= s;
    if (std::abs(b.yaw) > l.yaw_radps) {
        b.yaw = std::copysign(l.yaw_radps,b.yaw); out.limited = true;
    }
    const double a = (profile_.wheelbase_m+profile_.track_m)*0.5*b.yaw;
    const double factor = 60/(pi*profile_.diameter_m);
    WheelRpm wheel{(b.vx+b.vy+a)*factor,(b.vx-b.vy-a)*factor,
                   (b.vx+b.vy-a)*factor,(b.vx-b.vy+a)*factor};
    double peak = 0;
    for (double v:wheel) {
        if (!std::isfinite(v)) return {};
        peak=std::max(peak,std::abs(v));
    }
    if (peak > l.wheel_rpm) {
        for (auto& v:wheel) v *= l.wheel_rpm/peak;
        out.limited = true;
    }
    out.ideal_normalized = wheel;
    for (size_t i=0;i<4;++i) {
        // Quantization must not round above a fractional limit.
        const int cap=static_cast<int>(std::floor(l.wheel_rpm));
        const int rpm=std::clamp(static_cast<int>(std::round(wheel[i])), -cap, cap);
        // Below the measured working threshold a wheel is commanded to zero,
        // not boosted to 15 RPM. A cancelling wheel component must not
        // reject all the other wheels in a combined body-axis gesture.
        const bool subminimum=std::abs(wheel[i]) > 1e-9 &&
            std::abs(rpm)<min_working_rpm;
        out.below_working_minimum |= subminimum;
        out.raw[i]=static_cast<int16_t>(subminimum ? 0 : rpm*polarity[i]);
    }
    return out;
}
std::optional<Twist> Mecanum::forward(const WheelRpm& w) const {
    for (double v:w) if (!std::isfinite(v)) return {};
    const double c=pi*profile_.diameter_m/60;
    const double k=(profile_.wheelbase_m+profile_.track_m)*0.5;
    Twist b{(w[0]+w[1]+w[2]+w[3])*c/4,
            (w[0]-w[1]+w[2]-w[3])*c/4,
            (w[0]-w[1]-w[2]+w[3])*c/(4*k)};
    if (!std::isfinite(b.vx)||!std::isfinite(b.vy)||!std::isfinite(b.yaw)) return {};
    return b;
}
}

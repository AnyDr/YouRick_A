#include "kinematics.hpp"
#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace yorik::motion {
namespace {
constexpr double pi = 3.14159265358979323846;
bool positive(double v) { return std::isfinite(v) && v > 0; }
void quantize(WheelTarget& out,double wheel_cap) {
    out.below_working_minimum=false;
    for (size_t i=0;i<4;++i) {
        // Quantization must not round above a fractional limit.
        const int cap=static_cast<int>(std::floor(wheel_cap));
        const int rpm=std::clamp(static_cast<int>(std::round(out.ideal_normalized[i])), -cap, cap);
        // Below the measured working threshold a wheel is commanded to zero,
        // not boosted to 15 RPM. A cancelling wheel component must not
        // reject all the other wheels in a combined body-axis gesture.
        const bool subminimum=std::abs(out.ideal_normalized[i]) > 1e-9 &&
            std::abs(rpm)<Mecanum::min_working_rpm;
        out.below_working_minimum |= subminimum;
        out.raw[i]=static_cast<int16_t>(subminimum ? 0 : rpm*Mecanum::polarity[i]);
    }
}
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
    // Physical mobility commissioning revealed reversed lateral motion
    // on the original DJI chassis. Body +Y must be physically left. Keep the matching
    // inverse/forward transforms together; the HUD already maps right to -Y.
    WheelRpm wheel{(b.vx-b.vy+a)*factor,(b.vx+b.vy-a)*factor,
                   (b.vx-b.vy-a)*factor,(b.vx+b.vy+a)*factor};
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
    quantize(out,l.wheel_rpm);
    return out;
}
std::optional<WheelTarget> Mecanum::slew(const WheelRpm& previous,WheelTarget desired,
                                           double elapsed_s,double wheel_cap) {
    if (!std::isfinite(elapsed_s) || elapsed_s<0 || !positive(wheel_cap) ||
        wheel_cap>max_command_rpm) return {};
    double peak_delta=0;
    for (size_t i=0;i<4;++i) {
        if (!std::isfinite(previous[i]) || !std::isfinite(desired.ideal_normalized[i]) ||
            std::abs(previous[i])>wheel_cap+1e-8 ||
            std::abs(desired.ideal_normalized[i])>wheel_cap+1e-8) return {};
        peak_delta=std::max(peak_delta,std::abs(desired.ideal_normalized[i]-previous[i]));
    }
    // A delayed caller cannot accumulate an arbitrary command jump. Source
    // deadline enforcement remains independent and always takes priority.
    const double step=command_slew_rpm_s*std::min(elapsed_s,0.1);
    if (peak_delta>step) {
        const double fraction=step/peak_delta;
        for (size_t i=0;i<4;++i)
            desired.ideal_normalized[i]=previous[i]+fraction*(desired.ideal_normalized[i]-previous[i]);
        desired.limited=true;
    }
    quantize(desired,wheel_cap);
    return desired;
}
std::optional<Twist> Mecanum::forward(const WheelRpm& w) const {
    for (double v:w) if (!std::isfinite(v)) return {};
    const double c=pi*profile_.diameter_m/60;
    const double k=(profile_.wheelbase_m+profile_.track_m)*0.5;
    Twist b{(w[0]+w[1]+w[2]+w[3])*c/4,
            (-w[0]+w[1]-w[2]+w[3])*c/4,
            (w[0]-w[1]-w[2]+w[3])*c/(4*k)};
    if (!std::isfinite(b.vx)||!std::isfinite(b.vy)||!std::isfinite(b.yaw)) return {};
    return b;
}
}

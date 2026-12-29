#include "telemetry.hpp"
#include <cmath>
#include <algorithm>
#include <stdexcept>
#include <utility>

namespace yorik::motion {
using namespace std::chrono_literals;
namespace {
template<typename T> bool fresh(const std::optional<TimedMeasurement<T>>& sample,
                                Clock::time_point now,Clock::duration age) {
    return sample && sample->measured!=Clock::time_point{} &&
        sample->measured<=now && now-sample->measured<age;
}
}
MotionTelemetry current_telemetry(MotionTelemetry t,Clock::time_point now) {
    if (!fresh(t.battery,now,FeedbackTracker::battery_age)) t.battery.reset();
    if (!fresh(t.velocity,now,FeedbackTracker::esc_age)) t.velocity.reset();
    return t;
}
MotionTelemetry project_telemetry(const MotionStatus& s,Clock::time_point now) {
    MotionTelemetry result;
    const auto& a=s.adapter; const auto& f=a.feedback;
    if (!a.running) return result;
    // SoC is the DJI battery's own reported estimate. Do not mix this with
    // YBMS or infer unavailable voltage/current/temperature conversions.
    if (f.battery_fresh && f.battery_measured_at && f.latest.battery.has_data &&
        f.latest.battery.percent<=100 && f.latest.battery.adc_value>0)
        result.battery=TimedMeasurement<double>{double(f.latest.battery.percent),*f.battery_measured_at};
    // Velocity uses coherent normalized encoder increments, not noisy
    // instantaneous ESC speed. Pose continuity is not necessary for velocity.
    if (f.esc_fresh && f.encoder_valid && f.encoder_rpm && f.esc_measured_at) {
        const auto body=Mecanum(original_mecanum).forward(*f.encoder_rpm);
        if (body && std::isfinite(body->vx) && std::isfinite(body->vy) && std::isfinite(body->yaw))
            result.velocity=TimedMeasurement<Twist>{
                {body->vx,body->vy,body->yaw*180.0/3.14159265358979323846},*f.esc_measured_at};
    }
    return current_telemetry(std::move(result),now);
}
TelemetryPump::TelemetryPump(Factory factory) {
    if (!factory) throw std::invalid_argument("missing telemetry factory");
    worker_=std::thread([this,factory=std::move(factory)]() mutable{run(std::move(factory));});
}
TelemetryPump::~TelemetryPump(){close();}
void TelemetryPump::offer(MotionTelemetry value) {
    std::lock_guard<std::mutex> lock(mutex_);
    if (!closing_ && !failed_) {
        const bool first=!latest_;
        latest_=std::move(value);
        if (first) cv_.notify_one();
    }
}
void TelemetryPump::close() {
    {std::lock_guard<std::mutex> lock(mutex_);closing_=true;cv_.notify_one();}
    if (worker_.joinable()) worker_.join();
}
void TelemetryPump::run(Factory factory) {
    try {
        auto port=factory();
        if (!port) throw std::runtime_error("missing telemetry port");
        auto battery_due=Clock::time_point{}, velocity_due=Clock::time_point{};
        for (;;) {
            TelemetryGroup group;
            MotionTelemetry value;
            {
                std::unique_lock<std::mutex> lock(mutex_);
                while (!closing_) {
                    if (!latest_) {cv_.wait(lock);continue;}
                    auto now=Clock::now();
                    // On simultaneous first tick or deadline, serve battery
                    // first; the velocity slot remains available immediately.
                    if (battery_due<=now) {
                        group=TelemetryGroup::Battery;
                        battery_due=now+std::chrono::milliseconds(telemetry::battery_ms);
                        break;
                    }
                    if (velocity_due<=now) {
                        group=TelemetryGroup::Velocity;
                        velocity_due=now+std::chrono::milliseconds(telemetry::velocity_ms);
                        break;
                    }
                    cv_.wait_until(lock,std::min(battery_due,velocity_due));
                }
                if (closing_) return;
                value=*latest_;
            }
            port->publish(group,current_telemetry(std::move(value),Clock::now()));
        }
    } catch (...) {
        failed_=true; // no retry/reconnect, no queue to drain
    }
}
}

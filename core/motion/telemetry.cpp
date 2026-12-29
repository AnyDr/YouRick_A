#include "telemetry.hpp"
#include <cmath>
#include <algorithm>
#include <stdexcept>
#include <utility>

namespace yorik::motion {
using namespace std::chrono_literals;
namespace {
constexpr double degrees_per_radian=180.0/3.14159265358979323846;
constexpr double standard_gravity=9.80665;
template<typename T> bool fresh(const std::optional<TimedMeasurement<T>>& sample,
                                Clock::time_point now,Clock::duration age) {
    return sample && sample->measured!=Clock::time_point{} &&
        sample->measured<=now && now-sample->measured<age;
}
}
MotionTelemetry current_telemetry(MotionTelemetry t,Clock::time_point now) {
    if (!fresh(t.observation,now,FeedbackTracker::battery_age)) t.observation.reset();
    if (!fresh(t.battery,now,FeedbackTracker::battery_age)) t.battery.reset();
    if (!fresh(t.velocity,now,FeedbackTracker::esc_age)) t.velocity.reset();
    if (!fresh(t.wheels,now,FeedbackTracker::esc_age)) t.wheels.reset();
    if (!fresh(t.encoder_pose,now,FeedbackTracker::esc_age)) t.encoder_pose.reset();
    if (!fresh(t.imu,now,FeedbackTracker::esc_age)) t.imu.reset();
    if (!fresh(t.attitude,now,FeedbackTracker::esc_age)) t.attitude.reset();
    return t;
}
MotionTelemetry project_telemetry(const MotionStatus& s,Clock::time_point now) {
    MotionTelemetry result;
    const auto& a=s.adapter; const auto& f=a.feedback;
    result.observation=TimedMeasurement<MotionObservation>{
        {s.phase,s.fault,a.running,a.ready,f.esc_fresh,f.battery_fresh,
         f.imu_fresh,f.attitude_fresh,f.encoder_valid,f.odometry_valid,
         a.standstill_after_stop,a.transport},now};
    if (!a.running) return current_telemetry(std::move(result),now);
    // Driver field units: mV, mA and tenths of a degree. Preserve the signed
    // current and signed V*I product; do not infer charge/discharge direction
    // or combine DJI energy with YBMS. Physical scale/sign acceptance pending.
    const auto& b=f.latest.battery;
    if (f.battery_fresh && f.battery_measured_at && b.has_data && b.percent<=100 && b.adc_value>0) {
        const double volts=b.adc_value/1000.0, amps=b.current/1000.0;
        result.battery=TimedMeasurement<BatteryMeasurement>{
            {double(b.percent),volts,amps,b.temperature/10.0,volts*amps},*f.battery_measured_at};
    }
    // Velocity uses coherent normalized encoder increments, not noisy
    // instantaneous ESC speed. Pose continuity is not necessary for velocity.
    if (f.esc_fresh && f.encoder_valid && f.encoder_rpm && f.esc_measured_at) {
        const auto body=Mecanum(original_mecanum).forward(*f.encoder_rpm);
        if (body && std::isfinite(body->vx) && std::isfinite(body->vy) && std::isfinite(body->yaw))
            result.velocity=TimedMeasurement<Twist>{
                {body->vx,body->vy,body->yaw*degrees_per_radian},*f.esc_measured_at};
    }
    // Raw ESC data must match the accepted encoder interval; latest packet
    // may contain duplicate ESC counters and therefore cannot renew freshness.
    if (result.velocity && f.coherent_esc && f.coherent_esc->has_data)
        result.wheels=TimedMeasurement<WheelFeedback>{{*f.encoder_rpm,*f.coherent_esc},*f.esc_measured_at};
    if (result.velocity && f.odometry_valid && f.encoder_pose &&
        std::isfinite(f.encoder_pose->x) && std::isfinite(f.encoder_pose->y) && std::isfinite(f.encoder_pose->yaw))
        result.encoder_pose=TimedMeasurement<EncoderPose>{*f.encoder_pose,*f.esc_measured_at};
    const auto& i=f.latest.imu;
    if (f.imu_fresh && f.imu_measured_at && i.has_data &&
        std::isfinite(i.acc_x) && std::isfinite(i.acc_y) && std::isfinite(i.acc_z) &&
        std::isfinite(i.gyro_x) && std::isfinite(i.gyro_y) && std::isfinite(i.gyro_z))
        result.imu=TimedMeasurement<ImuMeasurement>{
            {{i.acc_x*standard_gravity,i.acc_y*standard_gravity,i.acc_z*standard_gravity},
             {i.gyro_x*degrees_per_radian,i.gyro_y*degrees_per_radian,i.gyro_z*degrees_per_radian}},
            *f.imu_measured_at};
    const auto& r=f.latest.attitude;
    if (f.attitude_fresh && f.attitude_measured_at && r.has_data &&
        std::isfinite(r.roll) && std::isfinite(r.pitch) && std::isfinite(r.yaw))
        result.attitude=TimedMeasurement<AttitudeMeasurement>{{r.roll,r.pitch,r.yaw},*f.attitude_measured_at};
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

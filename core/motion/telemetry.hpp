#pragma once
#include "motion_service.hpp"
#include "telemetry_contract.hpp"
#include <condition_variable>
#include <functional>
#include <thread>
#include <atomic>
#include <mutex>
#include <memory>
#include <optional>

namespace yorik::motion {
template<typename T> struct TimedMeasurement {
    T value;
    Clock::time_point measured;
};
struct BatteryMeasurement {
    double soc_percent, voltage_v, current_a, temperature_c, signed_power_w;
};
struct WheelFeedback {
    // All arrays use the native order FR, FL, RL, RR. Encoder RPM is already
    // normalized to physical forward; diagnostic ESC RPM remains raw.
    WheelRpm encoder_rpm;
    robomaster_can_controller::DataEsc raw;
};
struct ImuMeasurement {
    std::array<double,3> acceleration_mps2;
    std::array<double,3> angular_velocity_degps;
};
struct AttitudeMeasurement { double roll_deg, pitch_deg, yaw_deg; };
struct MotionObservation {
    MotionPhase phase;
    MotionFault fault;
    bool running, feedback_ready, esc_fresh, battery_fresh, imu_fresh,
         attitude_fresh, encoder_valid, odometry_valid, stop_observed;
    robomaster_can_controller::TransportDiagnostics transport;
    bool control_ready=false, stop_dispatched=false, fault_rearm_ready=false;
};
struct MotionTelemetry {
    // Local owner observation, independent of successful DJI communication.
    std::optional<TimedMeasurement<MotionObservation>> observation;
    std::optional<TimedMeasurement<BatteryMeasurement>> battery;
    // x/y in m/s; yaw in deg/s for the existing Registry only. The internal
    // kinematic and command contracts continue to use radians.
    std::optional<TimedMeasurement<Twist>> velocity;
    std::optional<TimedMeasurement<WheelFeedback>> wheels;
    std::optional<TimedMeasurement<EncoderPose>> encoder_pose;
    // DJI source frame, not fused or absolute navigation.
    std::optional<TimedMeasurement<ImuMeasurement>> imu;
    std::optional<TimedMeasurement<AttitudeMeasurement>> attitude;
};
MotionTelemetry project_telemetry(const MotionStatus&,Clock::time_point now);
MotionTelemetry current_telemetry(MotionTelemetry,Clock::time_point now);
class TelemetryPort {
public:
    virtual ~TelemetryPort()=default;
    // Bounded publication acknowledgement; throw on unconfirmed result.
    // Called only on the publisher thread. Never retry a publication.
    virtual void publish(TelemetryGroup,const MotionTelemetry&)=0;
};
// One latest observation, not a second telemetry store. Slow SDH cannot
// block Motion owner ticking; no queue/backlog or synthetic sample timestamps.
class TelemetryPump {
public:
    using Factory=std::function<std::unique_ptr<TelemetryPort>()>;
    explicit TelemetryPump(Factory);
    ~TelemetryPump();
    TelemetryPump(const TelemetryPump&)=delete;
    TelemetryPump& operator=(const TelemetryPump&)=delete;
    void offer(MotionTelemetry);
    bool failed() const noexcept {return failed_.load();}
    void close();
private:
    std::mutex mutex_;
    std::condition_variable cv_;
    std::optional<MotionTelemetry> latest_;
    bool closing_=false;
    std::atomic<bool> failed_{false};
    std::thread worker_;
    void run(Factory);
};
}

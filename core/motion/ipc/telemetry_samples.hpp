#pragma once

#include "../telemetry.hpp"
#include "../../sdh/state.hpp"
#include <cmath>

namespace yorik::motion::telemetry {
// Use the existing SDH value model, with the original host receipt time.
// An absent value has neither provenance nor a measurement timestamp.
struct PublicationSample {
    const char* id;
    sdh::Value value;
    Clock::time_point measured{};
    std::optional<sdh::Provenance> provenance;
};
using Samples=std::vector<PublicationSample>;

inline void scalar(Samples& out,const char* id,double value,Clock::time_point at,
                   sdh::Provenance source) {
    if (at!=Clock::time_point{} && std::isfinite(value))
        out.push_back({id,sdh::Value{value},at,source});
    else out.push_back({id,{}, {}, {}});
}
inline void object(Samples& out,const char* id,sdh::Value::Object value,
                   Clock::time_point at,sdh::Provenance source) {
    if (at!=Clock::time_point{}) out.push_back({id,sdh::Value{std::move(value)},at,source});
    else out.push_back({id,{}, {}, {}});
}
template<class T,class F>
inline void field(Samples& out,const char* id,const std::optional<TimedMeasurement<T>>& sample,
                  F read,sdh::Provenance source) {
    scalar(out,id,sample?read(sample->value):0,sample?sample->measured:Clock::time_point{},source);
}
inline Samples battery_samples(const MotionTelemetry& t,bool extended=true) {
    using P=sdh::Provenance;
    Samples out;
    field(out,battery_id,t.battery,[](const auto& b){return b.soc_percent;},P::Reported);
    if (!extended) return out; // Registry 10 publication
    field(out,"power.battery.dji.voltage",t.battery,[](const auto& b){return b.voltage_v;},P::Reported);
    field(out,"power.battery.dji.current",t.battery,[](const auto& b){return b.current_a;},P::Reported);
    field(out,"power.battery.dji.temperature",t.battery,[](const auto& b){return b.temperature_c;},P::Reported);
    field(out,"power.battery.dji.power",t.battery,[](const auto& b){return b.signed_power_w;},P::Calculated);
    return out;
}
inline Samples velocity_samples(const MotionTelemetry& t,bool extended=true) {
    using P=sdh::Provenance;
    Samples out;
    field(out,velocity_ids[0],t.velocity,[](const auto& v){return v.vx;},P::Calculated);
    field(out,velocity_ids[1],t.velocity,[](const auto& v){return v.vy;},P::Calculated);
    field(out,velocity_ids[2],t.velocity,[](const auto& v){return v.yaw;},P::Calculated);
    if (!extended) return out; // Registry 10 publication
    constexpr std::array<const char*,4> ids{
        "motion.wheel.fr.rpm.measured","motion.wheel.fl.rpm.measured",
        "motion.wheel.rl.rpm.measured","motion.wheel.rr.rpm.measured"};
    constexpr std::array<const char*,4> names{"FR","FL","RL","RR"};
    sdh::Value::Object raw;
    for (std::size_t n=0;n<ids.size();++n) {
        field(out,ids[n],t.wheels,[n](const auto& w){return w.encoder_rpm[n];},P::Calculated);
        if (t.wheels) {
            const auto& r=t.wheels->value.raw;
            raw.emplace(names[n],sdh::Value{sdh::Value::Object{
                {"rpm_raw",{std::int64_t(r.speed[n])}},
                {"angle_counts",{std::int64_t(r.angle[n])}},
                {"device_stamp",{std::int64_t(r.time_stamp[n])}},
                {"state_raw",{std::int64_t(r.state[n])}}}});
        }
    }
    object(out,"motion.wheels.esc",std::move(raw),t.wheels?t.wheels->measured:Clock::time_point{},P::Reported);
    sdh::Value::Object pose;
    if (t.encoder_pose) {
        const auto& v=t.encoder_pose->value;
        pose={{"x_m",{v.x}},{"y_m",{v.y}},{"yaw_rad",{v.yaw}}};
    }
    object(out,"motion.odometry.encoder_pose",std::move(pose),t.encoder_pose?t.encoder_pose->measured:Clock::time_point{},P::Calculated);
    return out;
}
inline Samples imu_samples(const MotionTelemetry& t) {
    using P=sdh::Provenance;
    Samples out;
    constexpr std::array<const char*,3> acc{
        "motion.dji.imu.acceleration.x","motion.dji.imu.acceleration.y","motion.dji.imu.acceleration.z"};
    constexpr std::array<const char*,3> gyro{
        "motion.dji.imu.angular_velocity.x","motion.dji.imu.angular_velocity.y","motion.dji.imu.angular_velocity.z"};
    for (std::size_t n=0;n<acc.size();++n) {
        field(out,acc[n],t.imu,[n](const auto& i){return i.acceleration_mps2[n];},P::Reported);
        field(out,gyro[n],t.imu,[n](const auto& i){return i.angular_velocity_degps[n];},P::Reported);
    }
    field(out,"motion.dji.attitude.roll",t.attitude,[](const auto& a){return a.roll_deg;},P::Reported);
    field(out,"motion.dji.attitude.pitch",t.attitude,[](const auto& a){return a.pitch_deg;},P::Reported);
    field(out,"motion.dji.attitude.yaw",t.attitude,[](const auto& a){return a.yaw_deg;},P::Reported);
    return out;
}
inline const char* phase_name(MotionPhase phase) {
    switch (phase) {
        case MotionPhase::Offline:return "OFFLINE";
        case MotionPhase::WaitingFeedback:return "WAITING_FEEDBACK";
        case MotionPhase::Stopping:return "STOPPING";
        case MotionPhase::Idle:return "IDLE";
        case MotionPhase::Enabling:return "ENABLING";
        case MotionPhase::Armed:return "ARMED";
        case MotionPhase::Fault:return "FAULT";
        case MotionPhase::Closed:return "CLOSED";
    }
    return "UNKNOWN";
}
inline const char* fault_name(MotionFault fault) {
    switch (fault) {
        case MotionFault::None:return "NONE";
        case MotionFault::Transport:return "TRANSPORT";
        case MotionFault::Feedback:return "FEEDBACK";
        case MotionFault::Deadline:return "DEADLINE";
        case MotionFault::Admission:return "ADMISSION";
        case MotionFault::StopTimeout:return "STOP_TIMEOUT";
    }
    return "UNKNOWN";
}
inline Samples diagnostic_samples(const MotionTelemetry& t) {
    Samples out;
    sdh::Value::Object value;
    if (t.observation) {
        const auto& o=t.observation->value;
        value={{"phase",{std::string(phase_name(o.phase))}},
               {"fault",{std::string(fault_name(o.fault))}},
               {"running",{o.running}},{"feedback_ready",{o.feedback_ready}},
               {"esc_fresh",{o.esc_fresh}},{"battery_fresh",{o.battery_fresh}},
               {"imu_fresh",{o.imu_fresh}},{"attitude_fresh",{o.attitude_fresh}},
               {"encoder_valid",{o.encoder_valid}},{"odometry_valid",{o.odometry_valid}},
               {"stop_observed",{o.stop_observed}}};
        sdh::Value::Object counters;
        auto counter=[&](const char* name,std::uint64_t n) {
            // SDH integers must be exactly representable by Web clients.
            if (n<=sdh::max_safe_integer) counters.emplace(name,sdh::Value{std::int64_t(n)});
        };
        const auto& d=o.transport;
        counter("packets",d.stream.packets);
        counter("invalid_headers",d.stream.invalid_headers);
        counter("invalid_crc",d.stream.invalid_crc);
        counter("discarded_bytes",d.stream.discarded_bytes);
        counter("partial_timeouts",d.stream.partial_timeouts);
        counter("telemetry",d.telemetry);counter("replies",d.replies);counter("other",d.other);
        counter("rx_overflows",d.rx_overflows);counter("rx_read_errors",d.rx_read_errors);
        counter("tx_failures",d.tx_failures);counter("tx_overflows",d.tx_overflows);
        counter("callback_failures",d.callback_failures);counter("tx_rejected",d.tx_rejected);
        counter("tx_replaced",d.tx_replaced);counter("tx_expired",d.tx_expired);counter("tx_packets",d.tx_packets);
        value.emplace("transport",sdh::Value{std::move(counters)});
    }
    object(out,"motion.propulsion.status",std::move(value),t.observation?t.observation->measured:Clock::time_point{},
           sdh::Provenance::Reported);
    return out;
}
}

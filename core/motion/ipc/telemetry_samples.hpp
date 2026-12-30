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
inline Samples battery_samples(const MotionTelemetry& t) {
    using P=sdh::Provenance;
    Samples out;
    field(out,battery_fields[0].id,t.battery,[](const auto& b){return b.soc_percent;},P::Reported);
    field(out,battery_fields[1].id,t.battery,[](const auto& b){return b.voltage_v;},P::Reported);
    field(out,battery_fields[2].id,t.battery,[](const auto& b){return b.current_a;},P::Reported);
    field(out,battery_fields[3].id,t.battery,[](const auto& b){return b.temperature_c;},P::Reported);
    field(out,battery_fields[4].id,t.battery,[](const auto& b){return b.signed_power_w;},P::Calculated);
    return out;
}
inline Samples velocity_samples(const MotionTelemetry& t) {
    using P=sdh::Provenance;
    Samples out;
    field(out,velocity_fields[0].id,t.velocity,[](const auto& v){return v.vx;},P::Calculated);
    field(out,velocity_fields[1].id,t.velocity,[](const auto& v){return v.vy;},P::Calculated);
    field(out,velocity_fields[2].id,t.velocity,[](const auto& v){return v.yaw;},P::Calculated);
    constexpr std::array<const char*,4> names{"FR","FL","RL","RR"};
    sdh::Value::Object raw;
    for (std::size_t n=0;n<names.size();++n) {
        field(out,velocity_fields[n+3].id,t.wheels,[n](const auto& w){return w.encoder_rpm[n];},P::Calculated);
        if (t.wheels) {
            const auto& r=t.wheels->value.raw;
            raw.emplace(names[n],sdh::Value{sdh::Value::Object{
                {"rpm_raw",{std::int64_t(r.speed[n])}},
                {"angle_counts",{std::int64_t(r.angle[n])}},
                {"device_stamp",{std::int64_t(r.time_stamp[n])}},
                {"state_raw",{std::int64_t(r.state[n])}}}});
        }
    }
    object(out,velocity_fields[7].id,std::move(raw),t.wheels?t.wheels->measured:Clock::time_point{},P::Reported);
    sdh::Value::Object pose;
    if (t.encoder_pose) {
        const auto& v=t.encoder_pose->value;
        pose={{"x_m",{v.x}},{"y_m",{v.y}},{"yaw_rad",{v.yaw}}};
    }
    object(out,velocity_fields[8].id,std::move(pose),t.encoder_pose?t.encoder_pose->measured:Clock::time_point{},P::Calculated);
    return out;
}
inline Samples imu_samples(const MotionTelemetry& t) {
    using P=sdh::Provenance;
    Samples out;
    for (std::size_t n=0;n<3;++n) {
        field(out,imu_fields[n*2].id,t.imu,[n](const auto& i){return i.acceleration_mps2[n];},P::Reported);
        field(out,imu_fields[n*2+1].id,t.imu,[n](const auto& i){return i.angular_velocity_degps[n];},P::Reported);
    }
    field(out,imu_fields[6].id,t.attitude,[](const auto& a){return a.roll_deg;},P::Reported);
    field(out,imu_fields[7].id,t.attitude,[](const auto& a){return a.pitch_deg;},P::Reported);
    field(out,imu_fields[8].id,t.attitude,[](const auto& a){return a.yaw_deg;},P::Reported);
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
               {"stop_observed",{o.stop_observed}},{"control_ready",{o.control_ready}},
               {"stop_dispatched",{o.stop_dispatched}},{"fault_rearm_ready",{o.fault_rearm_ready}}};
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
    object(out,diagnostic_fields[0].id,std::move(value),t.observation?t.observation->measured:Clock::time_point{},
           sdh::Provenance::Reported);
    return out;
}
inline Samples group_samples(TelemetryGroup group,const MotionTelemetry& t) {
    switch (group) {
        case TelemetryGroup::Battery:return battery_samples(t);
        case TelemetryGroup::Velocity:return velocity_samples(t);
        case TelemetryGroup::Imu:return imu_samples(t);
        case TelemetryGroup::Diagnostics:return diagnostic_samples(t);
    }
    throw std::invalid_argument("Unknown telemetry group");
}
}

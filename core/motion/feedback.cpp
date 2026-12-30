#include "feedback.hpp"
#include <cmath>
#include <algorithm>
#include <cstdlib>

namespace yorik::motion {
using namespace std::chrono_literals;
namespace {
bool fresh(std::optional<Clock::time_point> at,Clock::time_point now,Clock::duration age) {
    return at && now>=*at && now-*at<=age;
}
bool validImu(const robomaster_can_controller::DataImu& i) {
    return i.has_data && std::isfinite(i.acc_x) && std::isfinite(i.acc_y) &&
      std::isfinite(i.acc_z) && std::isfinite(i.gyro_x) && std::isfinite(i.gyro_y) && std::isfinite(i.gyro_z);
}
bool validAttitude(const robomaster_can_controller::DataAttitude& a) {
    return a.has_data && std::isfinite(a.roll)&&std::isfinite(a.pitch)&&std::isfinite(a.yaw);
}
}
const char* feedback_reject_name(FeedbackReject reason) {
    switch (reason) {
    case FeedbackReject::ReceiptTime: return "RECEIPT_TIME";
    case FeedbackReject::MissingEsc: return "MISSING_ESC";
    case FeedbackReject::EscState: return "ESC_STATE";
    case FeedbackReject::Angle: return "ANGLE";
    case FeedbackReject::Interval: return "INTERVAL";
    case FeedbackReject::PartialStamp: return "PARTIAL_STAMP";
    case FeedbackReject::StampReset: return "STAMP_RESET";
    case FeedbackReject::AmbiguousDelta: return "AMBIGUOUS_DELTA";
    case FeedbackReject::ImplausibleDelta: return "IMPLAUSIBLE_DELTA";
    }
    return "UNKNOWN";
}
void FeedbackTracker::resetBaseline() {
    if (odom_started_) odom_continuous_=false;
    esc_baseline_=false; baseline_at_.reset(); steps_.clear();
}
void FeedbackTracker::rejectEsc(FeedbackRejection rejection,bool hard) {
    last_rejection_=rejection;
    ++rejected_intervals_;
    resetBaseline();
    // Discard the interval, never refresh the last accepted measurement.
    // Timing/coherence gaps may use the previous measurement only within
    // its original freshness budget. Explicit invalid hardware data may not.
    if (hard) { rpm_.reset(); coherent_esc_.reset(); }
}
void FeedbackTracker::ingest(const DjiState& s) {
    auto t=s.received_at;
    if (t==Clock::time_point{} || (last_packet_ && t<=*last_packet_)) {
        rejectEsc({FeedbackReject::ReceiptTime,last_packet_.value_or(t)},false); return;
    }
    last_packet_=t; latest_=s;
    if (s.battery.has_data && s.battery.percent<=100 && s.battery.adc_value>0) battery_at_=t;
    else battery_at_.reset();
    if (validImu(s.imu)) imu_at_=t; else imu_at_.reset();
    if (validAttitude(s.attitude)) attitude_at_=t; else attitude_at_.reset();
    if (!s.esc.has_data) { rejectEsc({FeedbackReject::MissingEsc,t},false); return; }
    for (size_t i=0;i<4;++i) {
        // State 0 was the observed bench value; other meanings remain unqualified.
        if (s.esc.state[i]!=0) {
            rejectEsc({FeedbackReject::EscState,t,int(i),0,s.esc.state[i]},true); return;
        }
        if (s.esc.angle[i]<0) {
            rejectEsc({FeedbackReject::Angle,t,int(i),0,s.esc.angle[i]},true); return;
        }
    }
    auto baseline=[&] {
        resetBaseline();
        odom_started_=true;
        angles_=s.esc.angle; speeds_=s.esc.speed; stamps_=s.esc.time_stamp; baseline_at_=t;
        esc_baseline_=true;
    };
    if (!esc_baseline_) { baseline(); return; }
    bool all_duplicate=true;
    for (size_t i=0;i<4;++i) all_duplicate &= (s.esc.time_stamp[i]==stamps_[i]);
    if (all_duplicate) return; // Cannot renew ESC freshness with old samples.
    const auto previous=*baseline_at_;
    const auto dt=t-previous;
    const auto interval_us=std::chrono::duration_cast<std::chrono::microseconds>(dt).count();
    // A backwards controller stamp is not merely a late host packet.
    for (size_t i=0;i<4;++i) {
        const uint32_t delta=s.esc.time_stamp[i]-stamps_[i];
        if (delta>=0x80000000u) {
            rejectEsc({FeedbackReject::StampReset,t,int(i),interval_us,0,delta},true);
            baseline(); return;
        }
    }
    // Bound host intervals for diagnostic unwrapping, independently of command cap.
    if (dt<5ms || dt>25ms) {
        rejectEsc({FeedbackReject::Interval,t,-1,interval_us},false); baseline(); return;
    }
    Step step{previous,t,{}};
    WheelRpm rpm{};
    const double seconds=std::chrono::duration<double>(dt).count();
    // Check explicit inconsistencies on every wheel before tolerating a partial stamp.
    int partial=-1;
    for (size_t i=0;i<4;++i) {
        const uint32_t seq_delta=s.esc.time_stamp[i]-stamps_[i];
        if (seq_delta==0) { partial=int(i); continue; }
        int delta=int(s.esc.angle[i])-int(angles_[i]);
        if (delta==Mecanum::encoder_counts/2 || delta==-Mecanum::encoder_counts/2) {
            rejectEsc({FeedbackReject::AmbiguousDelta,t,int(i),interval_us,delta,seq_delta},true);
            baseline(); return;
        }
        if (delta>Mecanum::encoder_counts/2) delta-=Mecanum::encoder_counts;
        if (delta<-Mecanum::encoder_counts/2) delta+=Mecanum::encoder_counts;
        // A sufficiently fast raw source may make the modulo angle ambiguous.
        // This is a measurement-quality check, never a command/transport fence.
        const auto reported=std::max(std::abs(int(s.esc.speed[i])),std::abs(int(speeds_[i])));
        if (reported*seconds>=30.0) {
            rejectEsc({FeedbackReject::AmbiguousDelta,t,int(i),interval_us,delta,seq_delta},true);
            baseline(); return;
        }
        step.absolute[i]=std::abs(delta);
        rpm[i]=delta*Mecanum::polarity[i]*60.0/(Mecanum::encoder_counts*seconds);
    }
    if (partial>=0) {
        rejectEsc({FeedbackReject::PartialStamp,t,partial,interval_us},false); baseline(); return;
    }
    angles_=s.esc.angle; speeds_=s.esc.speed; stamps_=s.esc.time_stamp; baseline_at_=esc_at_=t; rpm_=rpm; coherent_esc_=s.esc;
    // Integrate each coherent interval at acquisition, not from a polled RPM.
    // SE(2) exponential: exact constant body twist over this interval.
    if (odom_continuous_) {
        auto body=kinematics_.forward(rpm);
        if (!body) odom_continuous_=false;
        else {
            const double half=body->yaw*seconds/2;
            const double scale=std::abs(half)<1e-8 ? 1.0 : std::sin(half)/half;
            const double heading=pose_.yaw+half;
            pose_.x+=seconds*scale*(std::cos(heading)*body->vx-std::sin(heading)*body->vy);
            pose_.y+=seconds*scale*(std::sin(heading)*body->vx+std::cos(heading)*body->vy);
            pose_.yaw=std::remainder(pose_.yaw+2*half,2*3.14159265358979323846);
        }
    }
    steps_.push_back(step);
    while (steps_.size()>1 && t-steps_[1].begin>=still_interval) steps_.pop_front();
    // At minimum accepted 5 ms, 250 ms requires at most 51 intervals.
    if (steps_.size()>64) { steps_.clear(); rpm_.reset(); coherent_esc_.reset(); }
}
FeedbackView FeedbackTracker::view(Clock::time_point now) const {
    FeedbackView v;
    v.latest=latest_;
    v.last_rejection=last_rejection_; v.rejected_intervals=rejected_intervals_;
    v.esc_measured_at=esc_at_; v.battery_measured_at=battery_at_;
    v.imu_measured_at=imu_at_; v.attitude_measured_at=attitude_at_;
    v.esc_fresh=fresh(esc_at_,now,esc_age) && rpm_.has_value();
    v.battery_fresh=fresh(battery_at_,now,battery_age);
    v.imu_fresh=fresh(imu_at_,now,esc_age);
    v.attitude_fresh=fresh(attitude_at_,now,esc_age);
    v.encoder_valid=v.esc_fresh;
    if (odom_started_) v.encoder_pose=pose_;
    v.odometry_valid=v.encoder_valid && odom_continuous_;
    if (v.encoder_valid) { v.encoder_rpm=rpm_; v.coherent_esc=coherent_esc_; }
    v.transport_feedback_ready=v.esc_fresh && v.battery_fresh;
    if (v.esc_fresh && !steps_.empty() && steps_.back().end-steps_.front().begin>=still_interval) {
        std::array<unsigned,4> total{};
        for (const auto& step:steps_) for(size_t i=0;i<4;++i) total[i]+=step.absolute[i];
        v.stationary=true;
        for(auto n:total) if(n>64) v.stationary=false;
        if(v.stationary) v.stationary_since=steps_.front().begin;
    }
    return v;
}
}

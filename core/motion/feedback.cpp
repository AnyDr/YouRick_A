#include "feedback.hpp"
#include <cmath>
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
void FeedbackTracker::invalidateEsc() {
    if (odom_started_) odom_continuous_=false;
    esc_baseline_=false; esc_at_.reset(); rpm_.reset(); coherent_esc_.reset(); steps_.clear();
}
void FeedbackTracker::ingest(const DjiState& s) {
    auto t=s.received_at;
    if (t==Clock::time_point{} || (last_packet_ && t<=*last_packet_)) {
        invalidateEsc(); return;
    }
    last_packet_=t; latest_=s;
    if (s.battery.has_data && s.battery.percent<=100 && s.battery.adc_value>0) battery_at_=t;
    else battery_at_.reset();
    if (validImu(s.imu)) imu_at_=t; else imu_at_.reset();
    if (validAttitude(s.attitude)) attitude_at_=t; else attitude_at_.reset();
    if (!s.esc.has_data) { invalidateEsc(); return; }
    for (size_t i=0;i<4;++i) {
        // State 0 was the observed bench value; other meanings remain unqualified.
        if (s.esc.angle[i]<0 || s.esc.state[i]!=0) { invalidateEsc(); return; }
    }
    auto baseline=[&] {
        if (odom_started_) odom_continuous_=false;
        odom_started_=true;
        angles_=s.esc.angle; stamps_=s.esc.time_stamp; esc_at_=t;
        esc_baseline_=true; rpm_.reset(); coherent_esc_.reset(); steps_.clear();
    };
    if (!esc_baseline_) { baseline(); return; }
    bool all_duplicate=true;
    for (size_t i=0;i<4;++i) all_duplicate &= (s.esc.time_stamp[i]==stamps_[i]);
    if (all_duplicate) return; // Cannot renew ESC freshness with old samples.
    const auto previous=*esc_at_;
    const auto dt=t-previous;
    // At 1000 RPM half of one revolution takes 30 ms; reject long/short host gaps
    // and implausible deltas rather than ambiguously unwrap. Not an absolute speed proof.
    if (dt<5ms || dt>25ms) { baseline(); return; }
    Step step{previous,t,{}};
    WheelRpm rpm{};
    const double seconds=std::chrono::duration<double>(dt).count();
    for (size_t i=0;i<4;++i) {
        const uint32_t seq_delta=s.esc.time_stamp[i]-stamps_[i];
        if (seq_delta==0 || seq_delta>=0x80000000u) { baseline(); return; }
        int delta=int(s.esc.angle[i])-int(angles_[i]);
        if (delta==Mecanum::encoder_counts/2 || delta==-Mecanum::encoder_counts/2) { baseline(); return; }
        if (delta>Mecanum::encoder_counts/2) delta-=Mecanum::encoder_counts;
        if (delta<-Mecanum::encoder_counts/2) delta+=Mecanum::encoder_counts;
        if (std::abs(delta)>Mecanum::encoder_counts*1000.0*seconds/60+2) { baseline(); return; }
        step.absolute[i]=std::abs(delta);
        rpm[i]=delta*Mecanum::polarity[i]*60.0/(Mecanum::encoder_counts*seconds);
    }
    angles_=s.esc.angle; stamps_=s.esc.time_stamp; esc_at_=t; rpm_=rpm; coherent_esc_=s.esc;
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
    v.esc_measured_at=esc_at_; v.battery_measured_at=battery_at_;
    v.imu_measured_at=imu_at_; v.attitude_measured_at=attitude_at_;
    v.esc_fresh=esc_baseline_ && fresh(esc_at_,now,esc_age) && rpm_.has_value();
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

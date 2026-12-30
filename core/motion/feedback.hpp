#pragma once
#include "kinematics.hpp"
#include "robomaster_can_controller/data.h"
#include <chrono>
#include <deque>
#include <optional>

namespace yorik::motion {
using Clock = std::chrono::steady_clock;
using DjiState = robomaster_can_controller::DataRoboMasterState;
struct EncoderPose { double x=0, y=0, yaw=0; };
enum class FeedbackReject {
    ReceiptTime, MissingEsc, EscState, Angle, Interval, PartialStamp,
    StampReset, AmbiguousDelta, ImplausibleDelta
};
const char* feedback_reject_name(FeedbackReject reason);
struct FeedbackRejection {
    FeedbackReject reason;
    Clock::time_point at;
    int wheel=-1; // raw ESC index, FR FL RL RR
    int64_t interval_us=0;
    int detail=0; // raw state, angle or wrapped delta, depending on reason
    uint32_t stamp_delta=0;
};
struct FeedbackView {
    // All validity refers to now; retained values are not automatically fresh.
    DjiState latest{};
    bool esc_fresh=false, battery_fresh=false, imu_fresh=false, attitude_fresh=false;
    bool encoder_valid=false, transport_feedback_ready=false, stationary=false;
    std::optional<EncoderPose> encoder_pose; // retained local estimate, not fused/global pose
    bool odometry_valid=false;
    // ESC raw fields from the same accepted interval as encoder_rpm.
    std::optional<robomaster_can_controller::DataEsc> coherent_esc;
    std::optional<WheelRpm> encoder_rpm; // physical forward-normalized interval average
    std::optional<Clock::time_point> esc_measured_at, battery_measured_at, imu_measured_at, attitude_measured_at;
    std::optional<Clock::time_point> stationary_since;
    std::optional<FeedbackRejection> last_rejection;
    uint64_t rejected_intervals=0;
};
class FeedbackTracker {
public:
    // Provisional source-side freshness/standstill bounds, not field acceptance.
    static constexpr auto esc_age=std::chrono::milliseconds(100);
    static constexpr auto battery_age=std::chrono::milliseconds(3000);
    static constexpr auto still_interval=std::chrono::milliseconds(250);
    explicit FeedbackTracker(bool allow_new_origin=true):odom_continuous_(allow_new_origin) {}
    void ingest(const DjiState& state);
    FeedbackView view(Clock::time_point now) const;
private:
    struct Step { Clock::time_point begin,end; std::array<int,4> absolute{}; };
    DjiState latest_{};
    std::optional<Clock::time_point> last_packet_, baseline_at_, esc_at_, battery_at_, imu_at_, attitude_at_;
    std::array<int16_t,4> angles_{}, speeds_{};
    std::array<uint32_t,4> stamps_{};
    std::optional<WheelRpm> rpm_;
    std::optional<robomaster_can_controller::DataEsc> coherent_esc_;
    std::deque<Step> steps_;
    bool esc_baseline_=false;
    Mecanum kinematics_{original_mecanum};
    EncoderPose pose_{};
    bool odom_started_=false, odom_continuous_=true;
    std::optional<FeedbackRejection> last_rejection_;
    uint64_t rejected_intervals_=0;
    void rejectEsc(FeedbackRejection rejection,bool hard);
    void resetBaseline();
};
}

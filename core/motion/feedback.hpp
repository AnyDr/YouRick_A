#pragma once
#include "kinematics.hpp"
#include "robomaster_can_controller/data.h"
#include <chrono>
#include <deque>
#include <optional>

namespace yorik::motion {
using Clock = std::chrono::steady_clock;
using DjiState = robomaster_can_controller::DataRoboMasterState;
struct FeedbackView {
    // All validity refers to now; retained values are not automatically fresh.
    DjiState latest{};
    bool esc_fresh=false, battery_fresh=false, imu_fresh=false, attitude_fresh=false;
    bool encoder_valid=false, transport_feedback_ready=false, stationary=false;
    std::optional<WheelRpm> encoder_rpm; // physical forward-normalized interval average
    std::optional<Clock::time_point> esc_measured_at, battery_measured_at, imu_measured_at, attitude_measured_at;
    std::optional<Clock::time_point> stationary_since;
};
class FeedbackTracker {
public:
    // Provisional source-side freshness/standstill bounds, not field acceptance.
    static constexpr auto esc_age=std::chrono::milliseconds(100);
    static constexpr auto battery_age=std::chrono::milliseconds(3000);
    static constexpr auto still_interval=std::chrono::milliseconds(250);
    void ingest(const DjiState& state);
    FeedbackView view(Clock::time_point now) const;
private:
    struct Step { Clock::time_point begin,end; std::array<int,4> absolute{}; };
    DjiState latest_{};
    std::optional<Clock::time_point> last_packet_, esc_at_, battery_at_, imu_at_, attitude_at_;
    std::array<int16_t,4> angles_{};
    std::array<uint32_t,4> stamps_{};
    std::optional<WheelRpm> rpm_;
    std::deque<Step> steps_;
    bool esc_baseline_=false;
    void invalidateEsc();
};
}

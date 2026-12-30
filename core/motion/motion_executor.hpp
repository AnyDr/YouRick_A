#pragma once
#include "motion_service.hpp"

namespace yorik::motion {
// Internal endpoint state, fed only by the authenticated, pinned SCH capability.
// The endpoint cannot mint permission; the source deadline is immutable.
enum class ExecutorResult { Accepted, Stale, Invalid, Denied };
class MotionExecutor {
public:
    explicit MotionExecutor(MotionService& service):service_(service) {}
    void tick(Clock::time_point now);
    ExecutorResult reset_fault(uint64_t control_sequence,Clock::time_point deadline,Clock::time_point now);
    ExecutorResult arm(uint64_t control_sequence,uint64_t gesture,
                       Clock::time_point deadline,Clock::time_point now);
    ExecutorResult setpoint(uint64_t control_sequence,uint64_t gesture,
                            const MotionRequest&,Clock::time_point now);
    ExecutorResult neutral(uint64_t control_sequence,uint64_t gesture,uint64_t dispatch_sequence,
                           Clock::time_point now);
    ExecutorResult stop(uint64_t control_sequence,Clock::time_point now);
    void disconnect(Clock::time_point now) { revoke(now); }
    MotionStatus status() const { return service_.status(); }
private:
    MotionService& service_;
    uint64_t last_control_=0, highest_gesture_=0, gesture_=0;
    Clock::time_point permitted_until_{};
    bool consume(uint64_t sequence);
    void revoke(Clock::time_point now);
};
}

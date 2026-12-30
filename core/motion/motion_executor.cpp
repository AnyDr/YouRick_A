#include "motion_executor.hpp"

namespace yorik::motion {
using namespace std::chrono_literals;
namespace {
bool current(Clock::time_point deadline,Clock::time_point now) {
    return deadline>now && deadline-now<=100ms;
}
}
bool MotionExecutor::consume(uint64_t sequence) {
    if (!sequence || sequence<=last_control_) return false;
    last_control_=sequence; return true;
}
void MotionExecutor::revoke(Clock::time_point now) {
    gesture_=0; permitted_until_={};
    service_.stop(now);
}
void MotionExecutor::tick(Clock::time_point now) {
    if (gesture_ && now>=permitted_until_) {
        // The source is retired even if the driver already stopped independently.
        service_.tick(now,true);
        revoke(now);
    } else service_.tick(now,gesture_!=0);
    const auto phase=service_.status().phase;
    if (gesture_ && phase!=MotionPhase::Armed && phase!=MotionPhase::Enabling) {
        gesture_=0; permitted_until_={};
    }
}
ExecutorResult MotionExecutor::reset_fault(uint64_t sequence,Clock::time_point deadline,
                                          Clock::time_point now) {
    tick(now);
    if (!consume(sequence)) return ExecutorResult::Stale;
    if (!current(deadline,now)) return ExecutorResult::Invalid;
    if (gesture_ || !service_.reset_fault(now)) return ExecutorResult::Denied;
    return ExecutorResult::Accepted;
}
ExecutorResult MotionExecutor::arm(uint64_t sequence,uint64_t gesture,
                                  Clock::time_point deadline,Clock::time_point now) {
    tick(now);
    if (!consume(sequence)) return ExecutorResult::Stale;
    if (!gesture || gesture<=highest_gesture_) return ExecutorResult::Stale;
    highest_gesture_=gesture; // denied arms cannot be replayed after recovery
    if (!current(deadline,now)) return ExecutorResult::Invalid;
    if (gesture_ || !service_.arm(now,true,deadline)) return ExecutorResult::Denied;
    gesture_=gesture; permitted_until_=deadline;
    return ExecutorResult::Accepted;
}
ExecutorResult MotionExecutor::setpoint(uint64_t sequence,uint64_t gesture,
                                       const MotionRequest& request,Clock::time_point now) {
    tick(now);
    if (!consume(sequence)) return ExecutorResult::Stale;
    if (!gesture_ && gesture>highest_gesture_) {
        // Only a healthy enabled-idle (explicit prior neutral) may accept a
        // first Setpoint atomically. Actual hardware enable still uses Arm.
        const auto status=service_.status();
        if (status.phase!=MotionPhase::Idle || !status.adapter.enable_sent ||
            !status.adapter.enable_requested) return ExecutorResult::Denied;
        highest_gesture_=gesture;
        if (!current(request.deadline,now) || !request.sequence ||
            (request.target.vx==0 && request.target.vy==0 && request.target.yaw==0))
            return ExecutorResult::Invalid;
        if (!service_.arm(now,true,request.deadline)) return ExecutorResult::Denied;
        gesture_=gesture;
    }
    if (!gesture_ || gesture!=gesture_) return ExecutorResult::Denied;
    if (!current(request.deadline,now)) { revoke(now); return ExecutorResult::Invalid; }
    if (!service_.submit(request,now,true)) { revoke(now); return ExecutorResult::Denied; }
    if (service_.status().phase!=MotionPhase::Armed) {
        gesture_=0; permitted_until_={}; // zero is a stop, never another arm
    } else permitted_until_=request.deadline;
    return ExecutorResult::Accepted;
}
ExecutorResult MotionExecutor::neutral(uint64_t sequence,uint64_t gesture,uint64_t dispatch,
                                       Clock::time_point now) {
    tick(now);
    if (!consume(sequence)) return ExecutorResult::Stale;
    if (!gesture || !dispatch) return ExecutorResult::Invalid;
    if (gesture!=gesture_) return ExecutorResult::Stale; // never cancel a newer gesture
    if (!service_.neutral(dispatch,now,true)) { revoke(now); return ExecutorResult::Denied; }
    gesture_=0; permitted_until_={};
    return ExecutorResult::Accepted;
}
ExecutorResult MotionExecutor::stop(uint64_t sequence,Clock::time_point now) {
    // A valid trusted protective STOP is harmless to repeat; retain the
    // maximum sequence so a delayed older arm/setpoint cannot reopen motion.
    if (!sequence) return ExecutorResult::Invalid;
    if (sequence>last_control_) last_control_=sequence;
    revoke(now);
    return ExecutorResult::Accepted;
}
}

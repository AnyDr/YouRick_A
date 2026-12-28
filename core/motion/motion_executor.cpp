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
        // Preserve the service/lower-layer latched source-deadline fault.
        // Do not turn expiry into a successful voluntary STOP.
        service_.tick(now,true);
        revoke(now);
    } else service_.tick(now,gesture_!=0);
    if (service_.status().phase==MotionPhase::Fault) {
        gesture_=0; permitted_until_={};
    }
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
    if (!gesture_ || gesture!=gesture_) return ExecutorResult::Denied;
    if (!current(request.deadline,now)) { revoke(now); return ExecutorResult::Invalid; }
    if (!service_.submit(request,now,true)) { revoke(now); return ExecutorResult::Denied; }
    if (service_.status().phase!=MotionPhase::Armed) {
        gesture_=0; permitted_until_={}; // zero is a stop, never another arm
    } else permitted_until_=request.deadline;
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

#include "motion_bridge.hpp"
#include <chrono>
#include <limits>

namespace yorik::sch {
using namespace std::chrono_literals;
namespace {
constexpr Ns poll_ns=10000000ULL, stop_timeout=2000000000ULL;
Ns now() { return logger::observed_now(); }
bool valid_deadline(Ns d,Ns t) { return t && d>t && d-t<=MotionLane::ttl; }
bool fresh(const BridgeEvidence& s,Ns t) {
    return s.esc_fresh && s.measured && s.measured<=t && t-s.measured<MotionLane::ttl;
}
bool ready(const BridgeEvidence& s,Ns t) { return s.healthy && s.running && s.ready && fresh(s,t); }
bool stopped(const BridgeEvidence& s,Ns fence,Ns t) {
    return s.phase==BridgePhase::Idle && ready(s,t) && !s.enabled && s.stop_observed &&
        s.stop_requested && s.stop_requested>=fence &&
        s.stationary_since>=s.stop_requested && s.measured>=s.stationary_since;
}
}
MotionBridge::MotionBridge(std::string instance,Factory factory):instance_(std::move(instance)) {
    if (instance_.empty() || !factory) throw std::invalid_argument("invalid motion bridge");
    worker_=std::thread([this,factory=std::move(factory)]() mutable {run(std::move(factory));});
}
MotionBridge::~MotionBridge() { close(); }
bool MotionBridge::post_arm(MotionArmDispatch a) {
    std::lock_guard<std::mutex> lock(mutex_);
    auto t=now();
    if (closing_ || view_.fault || view_.stop_required || view_.active ||
        a.target_instance!=instance_ || !a.gesture || a.gesture<=high_gesture_ ||
        !valid_deadline(a.deadline,t) || !stopped(view_.evidence,0,t)) return false;
    gesture_=high_gesture_=a.gesture; permitted_until_=a.deadline;
    arm_=std::move(a); arm_sent_=false; view_.active=true;
    cv_.notify_one(); return true;
}
bool MotionBridge::post_setpoint(MotionDispatch d) {
    std::lock_guard<std::mutex> lock(mutex_);
    auto t=now();
    if (closing_ || view_.fault || !view_.active || view_.stop_required ||
        d.target_instance!=instance_ || d.gesture!=gesture_ || !d.sequence ||
        d.sequence<=high_dispatch_) return false;
    if (!valid_deadline(d.deadline,t) || t>=permitted_until_) {
        stop_locked(t); cv_.notify_one(); return false;
    }
    high_dispatch_=d.sequence; latest_=std::move(d); cv_.notify_one(); return true;
}
void MotionBridge::stop_locked(Ns t) {
    arm_.reset(); latest_.reset(); gesture_=0; permitted_until_=0; arm_sent_=false;
    view_.active=false;
    if (!view_.stop_required) {
        view_.stop_required=true; view_.stop_fence=t; stop_pending_=true;
    }
}
void MotionBridge::post_stop() {
    std::lock_guard<std::mutex> lock(mutex_);
    if (!closing_) { stop_locked(now()); cv_.notify_one(); }
}
void MotionBridge::request_status() {
    std::lock_guard<std::mutex> lock(mutex_);
    if (!closing_) { status_pending_=true; cv_.notify_one(); }
}
BridgeView MotionBridge::view() const {
    std::lock_guard<std::mutex> lock(mutex_); return view_;
}
void MotionBridge::close() {
    {
        std::lock_guard<std::mutex> lock(mutex_);
        if (!closing_) { if (view_.active) stop_locked(now()); closing_=true; cv_.notify_one(); }
    }
    if (worker_.joinable()) worker_.join();
}
void MotionBridge::run(Factory factory) {
    try {
        auto port=factory();
        if (!port) throw std::runtime_error("motion port unavailable");
        for (;;) {
            BridgeCall call;
            {
                std::unique_lock<std::mutex> lock(mutex_);
                for (;;) {
                    const auto t=now();
                    if (view_.active && (!t || t>=permitted_until_)) stop_locked(t);
                    if (view_.stop_required && !stop_pending_ &&
                        (!t || t-view_.stop_fence>=stop_timeout)) {
                        view_.fault=true; return; // unresolved; no retry
                    }
                    if (stop_pending_) {
                        call.kind=BridgeKind::Stop; stop_pending_=false; break;
                    }
                    if (closing_) return;
                    if (arm_) {
                        call.kind=BridgeKind::Arm; call.arm=std::move(*arm_);
                        arm_.reset(); break;
                    }
                    if (view_.active && arm_sent_ && ready(view_.evidence,t) &&
                        view_.evidence.phase==BridgePhase::Armed && view_.evidence.enabled && latest_) {
                        if (!valid_deadline(latest_->deadline,t)) { stop_locked(t); continue; }
                        call.kind=BridgeKind::Setpoint; call.setpoint=std::move(*latest_);
                        latest_.reset(); break;
                    }
                    if (status_pending_ || ((view_.active || view_.stop_required) && t>=next_status_)) {
                        call.kind=BridgeKind::Status; status_pending_=false; break;
                    }
                    if (view_.active || view_.stop_required) cv_.wait_for(lock,5ms);
                    else cv_.wait(lock);
                }
                if (call.kind!=BridgeKind::Status) {
                    if (control_==std::numeric_limits<std::uint64_t>::max()) throw std::runtime_error("control sequence exhausted");
                    call.control_sequence=++control_;
                }
            }
            // One in-flight exchange maximum. STOP can invalidate it while
            // unlocked; no in-flight reply may then reopen the gesture.
            auto reply=port->exchange(call,20);
            std::lock_guard<std::mutex> lock(mutex_);
            const auto t=now();
            if (reply.evidence.instance!=instance_) throw std::runtime_error("motion instance mismatch");
            view_.evidence=std::move(reply.evidence);
            next_status_=t+poll_ns;
            if (call.kind!=BridgeKind::Status && !reply.admitted) {
                view_.fault=true;
                if (call.kind==BridgeKind::Stop) return; // unresolved, no retry
                stop_locked(t); continue;
            }
            if (view_.stop_required) {
                if (!stop_pending_ && stopped(view_.evidence,view_.stop_fence,t))
                    view_.stop_required=false;
                continue;
            }
            if (view_.active && !arm_) {
                // A successfully admitted replacement already carries its own
                // immutable expiry; its ACK may cross the previous deadline.
                const auto confirmed_until=call.kind==BridgeKind::Setpoint
                    ? call.setpoint.deadline : permitted_until_;
                if (!ready(view_.evidence,t) ||
                    (view_.evidence.phase!=BridgePhase::Enabling && view_.evidence.phase!=BridgePhase::Armed) ||
                    t>=confirmed_until) {
                    view_.fault=true; stop_locked(t); continue;
                }
                if (call.kind==BridgeKind::Arm) arm_sent_=true;
                if (call.kind==BridgeKind::Setpoint) permitted_until_=call.setpoint.deadline;
            }
        }
    } catch (...) {
        std::lock_guard<std::mutex> lock(mutex_);
        view_.fault=true; stop_locked(now()); stop_pending_=false;
        // Ambiguous transport: do not reconnect/replay; lower watchdog
        // expires, physical stop remains unconfirmed.
    }
}
}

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
bool stop_proof(const BridgeEvidence& s,Ns fence,Ns t) {
    return s.running && s.ready && fresh(s,t) && !s.enabled && s.stop_observed &&
        s.stop_requested && s.stop_requested>=fence &&
        s.stationary_since>=s.stop_requested && s.measured>=s.stationary_since;
}
bool stopped(const BridgeEvidence& s,Ns fence,Ns t) {
    return s.phase==BridgePhase::Idle && s.healthy && stop_proof(s,fence,t);
}
bool rearm_stopped(const BridgeEvidence& s,Ns fence,Ns t) {
    return s.phase==BridgePhase::Fault && !s.healthy && s.fault_rearm_ready &&
        stop_proof(s,fence,t);
}
}
MotionBridge::MotionBridge(std::string instance,Factory factory):instance_(std::move(instance)) {
    if (instance_.empty() || !factory) throw std::invalid_argument("invalid motion bridge");
    worker_=std::thread([this,factory=std::move(factory)]() mutable {run(std::move(factory));});
}
MotionBridge::~MotionBridge() { close(); }
bool MotionBridge::post_reset_fault(Ns deadline) {
    std::lock_guard<std::mutex> lock(mutex_);
    const auto t=now();
    if (closing_ || view_.active || view_.neutral_path || view_.stop_required ||
        view_.reset_pending || !view_.fault || !valid_deadline(deadline,t) ||
        !rearm_stopped(view_.evidence,last_motion_dispatch_,t)) return false;
    reset_deadline_=deadline;
    view_.reset_pending=true;
    cv_.notify_one();
    return true; // mailbox admission, never proof of fault clearance
}
bool MotionBridge::post_arm(MotionArmDispatch a) {
    std::lock_guard<std::mutex> lock(mutex_);
    auto t=now();
    if (closing_ || view_.fault || view_.reset_pending || view_.stop_required || view_.active ||
        a.target_instance!=instance_ || !a.gesture || a.gesture<=high_gesture_ ||
        !valid_deadline(a.deadline,t) ||
        (!stopped(view_.evidence,0,t) && !(view_.neutral_path && ready(view_.evidence,t)))) return false;
    gesture_=high_gesture_=a.gesture; permitted_until_=a.deadline;
    last_selected_={}; selected_at_=reply_at_=0; selected_control_=0;
    arm_=std::move(a); arm_sent_=false; view_.active=true; view_.neutral_path=false;
    cv_.notify_one(); return true;
}
bool MotionBridge::post_setpoint(MotionDispatch d) {
    std::lock_guard<std::mutex> lock(mutex_);
    auto t=now();
    if (closing_ || view_.fault || !view_.active || view_.stop_required ||
        d.target_instance!=instance_ || d.gesture!=gesture_ || !d.sequence ||
        d.sequence<=high_dispatch_) return false;
    if (!valid_deadline(d.deadline,t) || t>=permitted_until_) {
        stop_locked(t,"POST_DEADLINE",&d); cv_.notify_one(); return false;
    }
    high_dispatch_=d.sequence; latest_=std::move(d); cv_.notify_one(); return true;
}
bool MotionBridge::post_neutral(MotionNeutralDispatch d) {
    std::lock_guard<std::mutex> lock(mutex_);
    if (closing_ || view_.fault || view_.stop_required || !view_.active ||
        d.target_instance!=instance_ || d.gesture!=gesture_ ||
        !d.sequence || d.sequence<=high_dispatch_) return false;
    high_dispatch_=d.sequence;
    // Preserve the earliest pending barrier. If the next gesture is released
    // before dispatch it had no opportunity to reach Motion. A worker-owned
    // in-flight call finishes first; its reply cannot restore the old gesture.
    if (!neutral_) neutral_=std::move(d);
    arm_.reset(); latest_.reset(); gesture_=0; permitted_until_=0; arm_sent_=false;
    view_.active=false; view_.neutral_path=true;
    cv_.notify_one(); return true;
}
void MotionBridge::stop_locked(Ns t, const char* reason, const MotionDispatch* attempted) {
    if (reason && view_.active) {
        std::ostringstream line;
        line<<"MOTION_SCH_BRIDGE_END reason="<<reason<<" gesture="<<gesture_
            <<" observed_ns="<<t<<" confirmed_deadline_ns="<<permitted_until_
            <<" selected_sample="<<last_selected_.input_sequence
            <<" selected_dispatch="<<last_selected_.sequence<<" control="<<selected_control_
            <<" issued_ns="<<last_selected_.issued
            <<" input_deadline_ns="<<last_selected_.input_deadline
            <<" admitted_ns="<<last_selected_.admitted_at
            <<" selected_deadline_ns="<<last_selected_.deadline
            <<" selected_ns="<<selected_at_<<" reply_ns="<<reply_at_;
        const auto* pending=attempted?attempted:(latest_?&*latest_:nullptr);
        if (pending) line<<" pending_sample="<<pending->input_sequence
            <<" pending_dispatch="<<pending->sequence
            <<" pending_deadline_ns="<<pending->deadline
            <<" pending_input_deadline_ns="<<pending->input_deadline
            <<" pending_admitted_ns="<<pending->admitted_at;
        std::clog<<line.str()<<'\n';
    }
    arm_.reset(); latest_.reset(); neutral_.reset(); gesture_=0; permitted_until_=0; arm_sent_=false;
    view_.active=false; view_.neutral_path=false;
    // Cancel a reset still in the mailbox. An in-flight reset cannot send
    // motion; STOP remains the next work item and retains its own fence.
    if (reset_deadline_) {reset_deadline_=0; view_.reset_pending=false; view_.reset_fence=t;}
    if (!view_.stop_required) {
        view_.stop_required=true; view_.stop_fence=t; stop_pending_=true;
    }
}
void MotionBridge::post_stop() {
    std::lock_guard<std::mutex> lock(mutex_);
    if (!closing_) { stop_locked(now(),"OWNER_STOP"); cv_.notify_one(); }
}
void MotionBridge::request_status() {
    std::lock_guard<std::mutex> lock(mutex_);
    if (!closing_) { status_pending_=true; cv_.notify_one(); }
}
BridgeView MotionBridge::view() const {
    std::lock_guard<std::mutex> lock(mutex_);
    auto copy=view_;
    copy.rearm_available=!closing_ && !copy.active && !copy.stop_required && !copy.reset_pending &&
        rearm_stopped(copy.evidence,last_motion_dispatch_,now());
    return copy;
}
void MotionBridge::close() {
    {
        std::lock_guard<std::mutex> lock(mutex_);
        if (!closing_) { if (view_.active || view_.neutral_path) stop_locked(now()); closing_=true; cv_.notify_one(); }
    }
    if (worker_.joinable()) worker_.join();
}
void MotionBridge::run(Factory factory) {
    for (;;) {
    try {
        auto port=factory();
        if (!port) throw std::runtime_error("motion port unavailable");
        for (;;) {
            BridgeCall call;
            {
                std::unique_lock<std::mutex> lock(mutex_);
                for (;;) {
                    const auto t=now();
                    if (view_.active && (!t || t>=permitted_until_)) stop_locked(t,"CONFIRMED_DEADLINE");
                    if (stop_pending_) {
                        call.kind=BridgeKind::Stop; stop_pending_=false; break;
                    }
                    if (closing_) return;
                    if (reset_deadline_) {
                        const auto deadline=reset_deadline_;
                        reset_deadline_=0;
                        if (!valid_deadline(deadline,t) ||
                            !rearm_stopped(view_.evidence,last_motion_dispatch_,t)) {
                            view_.reset_pending=false; view_.reset_fence=t; continue;
                        }
                        call.kind=BridgeKind::ResetFault; call.reset_deadline=deadline; break;
                    }
                    if (neutral_) {
                        auto d=std::move(*neutral_); neutral_.reset();
                        // No remote gesture if Arm/first AXES never left the
                        // mailbox. A prior in-flight request has already
                        // returned before this worker can select the barrier.
                        if (remote_gesture_!=d.gesture) continue;
                        call.kind=BridgeKind::Neutral; call.neutral=std::move(d); break;
                    }
                    if (arm_ && (!arm_->first_axes || latest_)) {
                        if (!ready(view_.evidence,t) || !valid_deadline(arm_->deadline,t)) {
                            stop_locked(t,"ARM_NOT_READY"); continue;
                        }
                        if (arm_->first_axes && view_.evidence.phase==BridgePhase::Idle &&
                            view_.evidence.enabled) {
                            // First AXES itself opens a fresh gesture on the
                            // healthy enabled Idle executor. No extra Arm RPC.
                            arm_.reset(); arm_sent_=true;
                        } else {
                            if (!stopped(view_.evidence,0,t) &&
                                !(view_.evidence.phase==BridgePhase::Idle && view_.evidence.enabled)) {
                                stop_locked(t,"ARM_STOP_EVIDENCE"); continue;
                            }
                            call.kind=BridgeKind::Arm; call.arm=std::move(*arm_);
                            arm_.reset(); break;
                        }
                    }
                    if (view_.active && arm_sent_ && ready(view_.evidence,t) &&
                        (view_.evidence.phase==BridgePhase::Armed ||
                         (view_.evidence.phase==BridgePhase::Idle && !remote_gesture_)) &&
                        view_.evidence.enabled && latest_) {
                        if (!valid_deadline(latest_->deadline,t)) { stop_locked(t,"QUEUED_DEADLINE"); continue; }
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
                    if (call.kind==BridgeKind::Arm || call.kind==BridgeKind::Setpoint)
                        last_motion_dispatch_=now();
                    if (call.kind==BridgeKind::Setpoint) {
                        const auto& d=call.setpoint;
                        last_selected_={d.input_sequence,d.sequence,d.issued,d.input_deadline,
                                        d.admitted_at,d.deadline};
                        selected_at_=last_motion_dispatch_; reply_at_=0;
                        selected_control_=call.control_sequence;
                    }
                }
            }
            // One in-flight exchange maximum. STOP can invalidate it while
            // unlocked; no in-flight reply may then reopen the gesture.
            auto reply=port->exchange(call,20);
            std::lock_guard<std::mutex> lock(mutex_);
            const auto t=now();
            if (call.kind==BridgeKind::Setpoint && selected_control_==call.control_sequence)
                reply_at_=t;
            if (reply.evidence.instance!=instance_) throw std::runtime_error("motion instance mismatch");
            view_.evidence=std::move(reply.evidence);
            // A prolonged unresolved stop remains fenced, not an extra
            // permanent fault. Slow status checks after the existing budget.
            next_status_=t+((view_.stop_required && t-view_.stop_fence>=stop_timeout)
                ? 50000000ULL : poll_ns);
            const auto& e=view_.evidence;
            if (e.phase==BridgePhase::Fault && !e.input_expired) {
                view_.fault=true; link_recovery_=false;
            }
            if (call.kind==BridgeKind::ResetFault) {
                // A delivered denial is not a new transport incident. The
                // native owner's actual state remains authoritative.
                if (reply.admitted) {
                    if (!e.healthy || e.phase!=BridgePhase::Idle || e.enabled)
                        throw std::runtime_error("MOTION_RESET_INCONSISTENT");
                    view_.fault=false; link_recovery_=false;
                }
                view_.reset_pending=false;
                view_.reset_fence=t;
                continue;
            }
            // Keep remote admission identity independent of the current
            // queued gesture: a newer gesture may already follow a release.
            if (reply.admitted) {
                if (call.kind==BridgeKind::Arm) remote_gesture_=call.arm.gesture;
                else if (call.kind==BridgeKind::Setpoint) remote_gesture_=call.setpoint.gesture;
                else if (call.kind==BridgeKind::Neutral || call.kind==BridgeKind::Stop) remote_gesture_=0;
            }
            if (call.kind!=BridgeKind::Status && !reply.admitted) {
                // A delivered denial is not an ambiguous transport failure.
                // A deadline/release race may find the target already stopped.
                // Do not permanently fault that ordinary input lifecycle.
                if (call.kind==BridgeKind::Stop) throw std::runtime_error("STOP unconfirmed");
                if (!e.healthy && !e.input_expired) {view_.fault=true; link_recovery_=false;}
                stop_locked(t,"RPC_DENIED"); continue;
            }
            if (view_.stop_required) {
                // STOP may already be in progress when the RPC arrives.
                // Require observed zero/disable after the last dispatched
                // moving intent and fresh evidence after the local fence;
                // do not require a second physical stop solely for the ACK.
                if (!stop_pending_ &&
                    (stopped(e,last_motion_dispatch_,t) || rearm_stopped(e,last_motion_dispatch_,t)) &&
                    e.measured>=view_.stop_fence) {
                    view_.stop_required=false;
                    if (view_.reset_pending) {
                        view_.reset_pending=false;
                        view_.reset_fence=t;
                    }
                    if (link_recovery_) {view_.fault=false; link_recovery_=false;}
                }
                continue;
            }
            if (call.kind==BridgeKind::Neutral) {
                if (!ready(e,t) || e.phase!=BridgePhase::Idle || !e.enabled) {
                    // Release during pending enable can require protective
                    // STOP. Do not retain or replay a new queued gesture.
                    if (!e.healthy && !e.input_expired) {view_.fault=true; link_recovery_=false;}
                    stop_locked(t);
                }
                continue;
            }
            if (!e.healthy && (view_.active || view_.neutral_path)) {
                if (!e.input_expired) view_.fault=true;
                stop_locked(t,"TARGET_FAULT"); continue;
            }
            const bool current_call=call.kind==BridgeKind::Status ||
                (call.kind==BridgeKind::Arm && call.arm.gesture==gesture_) ||
                (call.kind==BridgeKind::Setpoint && call.setpoint.gesture==gesture_);
            if (view_.active && !arm_ && current_call) {
                const auto confirmed_until=call.kind==BridgeKind::Setpoint
                    ? call.setpoint.deadline : permitted_until_;
                if (t>=confirmed_until) { stop_locked(t,"REPLY_DEADLINE"); continue; }
                if (!ready(e,t) ||
                    (e.phase!=BridgePhase::Enabling && e.phase!=BridgePhase::Armed)) {
                    // An independently expired input may already be stopped.
                    // Genuine target faults are still visible.
                    if (!e.healthy && !e.input_expired) {view_.fault=true; link_recovery_=false;}
                    stop_locked(t,"TARGET_NOT_READY"); continue;
                }
                if (call.kind==BridgeKind::Arm) arm_sent_=true;
                if (call.kind==BridgeKind::Setpoint) permitted_until_=call.setpoint.deadline;
            }
        }
    } catch (...) {
        // The failed client's socket is destroyed before a new one is
        // constructed. Keep the original boot pair and sequence fences.
        // Never retry Arm/AXES/Neutral. Only protective STOP on rebind.
        std::unique_lock<std::mutex> lock(mutex_);
        // An explicitly dispatched reset may have succeeded before its
        // reply was lost. Reconcile only on actual healthy stopped IDLE;
        // a native genuine fault still disables link-only reconciliation.
        if (!view_.fault || view_.reset_pending) link_recovery_=true;
        // Preserve in-flight reset ambiguity until STOP evidence arrives;
        // stop_locked cancels a not-yet-dispatched reset itself.
        view_.fault=true; stop_locked(now(),"RPC_UNCONFIRMED"); stop_pending_=false;
        if (cv_.wait_for(lock,500ms,[&]{return closing_;})) return;
        stop_pending_=true;
    }
    }
}
}

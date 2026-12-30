#include "motion_service.hpp"
#include <stdexcept>
#include <algorithm>
#include <iostream>
#include <future>
#include <sstream>
namespace yorik::motion {
using namespace std::chrono_literals;
namespace {
// The sender may hit the original deadline before the owner can enqueue
// STOP. Preserve its independent transport shutdown; only a clearly isolated
// expiry is recoverable as expiry, not a simultaneous CAN/feedback failure.
bool isolated_driver_expiry(const AdapterView& v) {
    const auto& d=v.transport;
    return !v.running && d.tx_expired && !d.tx_failures && !d.tx_overflows &&
        !d.rx_read_errors && !d.rx_overflows && !d.callback_failures;
}
class DjiPort final : public MotionPort {
    const bool telemetry_only_;
    bool origin_lost_=false;
    std::unique_ptr<DjiAdapter> adapter_;
    AdapterView closed_{};
    std::future<AdapterView> retiring_;
    void record_retired(const AdapterView& last) {
        // Keep relative pose unavailable across an unobserved interval; a
        // fresh connection is not a localization reset.
        origin_lost_ |= last.feedback.encoder_pose.has_value();
        closed_.transport=last.transport;
    }
    bool collect_retired(bool wait) {
        if (!retiring_.valid()) return true;
        if (!wait && retiring_.wait_for(0ms)!=std::future_status::ready) return false;
        record_retired(retiring_.get());
        return true;
    }
public:
    explicit DjiPort(bool telemetry_only):telemetry_only_(telemetry_only) {}
    bool start() override {
        // Never overlap CAN owners. A failed/recovering Handler is single-use.
        if (adapter_ || !collect_retired(false)) return false;
        adapter_=std::make_unique<DjiAdapter>(true,!origin_lost_);
        return adapter_->start();
    }
    void close() override {
        if (adapter_) {
            adapter_->close(true); // explicit owner close: bounded protective drain
            record_retired(adapter_->view());
            adapter_.reset(); // close the CAN socket as well as joining workers
        }
        collect_retired(true);
    }
    void retire() override {
        if (!adapter_) return;
        record_retired(adapter_->view());
        // Joining a receiver waiting in read() can exceed the 20 ms SCH RPC
        // budget. Detach ownership from the endpoint immediately, then join
        // on a one-shot worker. Start is fenced until this future completes.
        retiring_=std::async(std::launch::async,[old=std::move(adapter_)]() mutable {
            old->close();
            auto last=old->view();
            old.reset(); // destroy socket and callback state before completion
            return last;
        });
    }
    AdapterView view() const override {
        auto v=adapter_?adapter_->view():closed_;
        // Passive telemetry-only mode keeps its existing acquisition recovery.
        if (telemetry_only_) v.ready=v.ready && v.feedback.transport_feedback_ready;
        return v;
    }
    bool requestStop() override { return adapter_ && adapter_->requestStop(); }
    bool requestNeutral() override { return !telemetry_only_ && adapter_ && adapter_->requestNeutral(); }
    bool requestEnable(Clock::time_point deadline) override { return !telemetry_only_ && adapter_ && adapter_->requestEnable(deadline); }
    bool requestDisable() override { return adapter_ && adapter_->requestDisable(); }
    bool commandWheels(const CommandRpm& r,Clock::time_point d) override { return !telemetry_only_ && adapter_ && adapter_->commandWheels(r,d); }
};
}
MotionService::MotionService(MotionMode mode):MotionService(std::make_unique<DjiPort>(mode==MotionMode::TelemetryOnly),mode) {}
MotionService::MotionService(std::unique_ptr<MotionPort> port,MotionMode mode):port_(std::move(port)),mode_(mode) {
    if (!port_) throw std::invalid_argument("missing motion port");
}
MotionService::~MotionService() { close(); }
void MotionService::transition(MotionPhase p,Clock::time_point now) {
    phase_=p; phase_at_=now;
}
bool MotionService::start(Clock::time_point now) {
    if (phase_!=MotionPhase::Offline) return false;
    if (!port_->start()) {
        fail(MotionFault::Transport,now);
        return true; // runtime alive with unavailable telemetry and fault latch
    }
    transition(MotionPhase::WaitingFeedback,now);
    return true;
}
void MotionService::fail(MotionFault f,Clock::time_point now,Clock::time_point attempted_deadline) {
    const auto previous_deadline=command_until_;
    target_.reset(); command_limits_.reset(); slew_at_={}; command_until_={};
    if (phase_==MotionPhase::Fault || phase_==MotionPhase::Closed) return;
    const bool retry=fault_!=MotionFault::None;
    fault_=f;
    if (mode_==MotionMode::TelemetryOnly) {
        // This mode has never admitted Enable or nonzero drive. Retire
        // immediately from the control endpoint, then wait before a fresh passive transport attempt.
        port_->retire();
        retry_at_=now+2s;
        if (retry) note_retry_failure(now,f);
        else std::clog<<"MOTION_TELEMETRY_TRANSPORT_LOST fault="<<static_cast<int>(f)<<"\n";
    } else {
        // Keep the actuation fault latched. Preserve an admitted protective
        // STOP on the original transport; closing immediately could cancel it.
        const auto v=port_->view();
        const auto age_ms=[now](std::optional<Clock::time_point> time) {
            return time ? std::chrono::duration_cast<std::chrono::milliseconds>(now-*time).count() : -1;
        };
        std::ostringstream line;
        line<<"MOTION_CONTROL_FAULT fault="<<static_cast<int>(f)
            <<" tx_expired="<<v.transport.tx_expired<<" tx_failures="<<v.transport.tx_failures
            <<" rx_errors="<<v.transport.rx_read_errors<<" rx_overflows="<<v.transport.rx_overflows
            <<" phase="<<static_cast<int>(phase_)
            <<" esc_valid="<<v.feedback.esc_fresh<<" esc_age_ms="<<age_ms(v.feedback.esc_measured_at)
            <<" battery_valid="<<v.feedback.battery_fresh<<" battery_age_ms="<<age_ms(v.feedback.battery_measured_at)
            <<" rejected_intervals="<<v.feedback.rejected_intervals;
        if (const auto& r=v.feedback.last_rejection) {
            line<<" last_reject="<<feedback_reject_name(r->reason)
                <<" reject_age_ms="<<age_ms(r->at)<<" wheel="<<r->wheel
                <<" interval_us="<<r->interval_us<<" detail="<<r->detail
                <<" stamp_delta="<<r->stamp_delta;
        } else line<<" last_reject=NONE";
        if (previous_deadline!=Clock::time_point{})
            line<<" previous_deadline_ns="<<
                std::chrono::duration_cast<std::chrono::nanoseconds>(previous_deadline.time_since_epoch()).count()
                <<" previous_deadline_remaining_us="<<
                std::chrono::duration_cast<std::chrono::microseconds>(previous_deadline-now).count();
        if (attempted_deadline!=Clock::time_point{})
            line<<" attempted_deadline_ns="<<
                std::chrono::duration_cast<std::chrono::nanoseconds>(attempted_deadline.time_since_epoch()).count()
                <<" attempted_deadline_remaining_us="<<
                std::chrono::duration_cast<std::chrono::microseconds>(attempted_deadline-now).count();
        line<<" observed_ns="<<std::chrono::duration_cast<std::chrono::nanoseconds>(now.time_since_epoch()).count();
        std::clog<<line.str()<<'\n';
        if (v.running && phase_!=MotionPhase::Offline &&
            (phase_!=MotionPhase::WaitingFeedback || v.ready) && port_->requestStop()) {
            recovery_=Recovery::Monitoring;
            retry_at_=now+2s;
        } else retire_for_retry(now);
    }
    transition(MotionPhase::Fault,now);
}
void MotionService::retire_for_retry(Clock::time_point now) {
    port_->retire();
    recovery_=Recovery::Backoff;
    retry_at_=now+2s;
}
// Preserve actual retry cadence. Only diagnostic output is rate-limited:
// first failed attempt, cumulative totals at most once per minute thereafter,
// and a final summary at recovery or shutdown. No polling-based counts.
void MotionService::report_retries(const char* outcome) const {
    const auto count=[this](MotionFault f) { return retry_failures_[static_cast<std::size_t>(f)]; };
    std::clog<<"MOTION_TELEMETRY_RETRIES outcome="<<outcome
             <<" failures="<<retry_total_
             <<" transport="<<count(MotionFault::Transport)
             <<" feedback="<<count(MotionFault::Feedback)
             <<" admission="<<count(MotionFault::Admission)
             <<" stop_timeout="<<count(MotionFault::StopTimeout)
             <<" deadline="<<count(MotionFault::Deadline)<<"\n";
}
void MotionService::note_retry_failure(Clock::time_point now,MotionFault reason) {
    ++retry_failures_[static_cast<std::size_t>(reason)];
    ++retry_total_;
    if (retry_total_==1 || now>=retry_report_at_) {
        report_retries("PENDING");
        retry_report_at_=now+60s;
    }
}
void MotionService::finish_retries(const char* outcome) {
    if (retry_total_) report_retries(outcome);
    retry_failures_={}; retry_total_=0; retry_report_at_={};
}
void MotionService::recover_latched_telemetry(Clock::time_point now) {
    // Fault remains visible while data recovers. Genuine faults need a new
    // explicit Reset Fault plus successful protective STOP transmission; a telemetry tick
    // never enables motion. Isolated input expiry may recover readiness.
    if (recovery_==Recovery::Backoff) {
        if (now<retry_at_) return;
        if (!port_->start()) {
            retire_for_retry(now); note_retry_failure(now,MotionFault::Transport); return;
        }
        recovery_=Recovery::AwaitFeedback;
        retry_at_=now+5s;
        return;
    }
    const auto v=port_->view();
    if (!v.running) {
        const bool retry=recovery_==Recovery::AwaitFeedback;
        retire_for_retry(now);
        if (retry) note_retry_failure(now,MotionFault::Transport);
        return;
    }
    if (recovery_==Recovery::AwaitFeedback) {
        if (v.ready) {
            // New handler has no prior command state. Only STOP is permitted
            // after peer/command setup; no subscription flush before peer traffic.
            if (!port_->requestStop()) {
                retire_for_retry(now); note_retry_failure(now,MotionFault::Admission); return;
            }
            recovery_=Recovery::Monitoring;
            retry_at_=now+2s;
            finish_retries("FEEDBACK_RESTORED_FAULT_RETAINED");
            std::clog<<"MOTION_TELEMETRY_RECOVERED (actuation fault remains latched)\n";
        } else if (now>=retry_at_) {
            retire_for_retry(now); note_retry_failure(now,MotionFault::Feedback);
        }
        return;
    }
    // A healthy original transport may continue publishing after a command
    // fault. Only command transport/setup loss triggers replacement, with bounded
    // grace for the protective STOP. Preserve genuine fault reasons until explicit reset.
    if (v.ready) {
        retry_at_=now+2s;
        if (fault_==MotionFault::Deadline && v.stop_dispatched() &&
            !v.enable_requested && !v.enable_sent) {
            // The local watchdog stopped communication, not an operator
            // hardware fault. Recover readiness only after protective STOP transmission.
            fault_=MotionFault::None;
            transition(MotionPhase::Idle,now);
            std::clog<<"MOTION_INPUT_EXPIRY_RECOVERED (new gesture required)\n";
        }
    } else if (now>=retry_at_) retire_for_retry(now);
}
void MotionService::stop(Clock::time_point now) {
    const bool active=phase_==MotionPhase::Armed || phase_==MotionPhase::Enabling;
    const bool timed_out=active && now>=command_until_;
    target_.reset(); command_limits_.reset(); slew_at_={};
    if (phase_==MotionPhase::Offline || phase_==MotionPhase::Closed ||
        phase_==MotionPhase::Fault || phase_==MotionPhase::Stopping ||
        (phase_==MotionPhase::WaitingFeedback && !port_->view().ready)) {
        command_until_={}; return;
    }
    if (!port_->requestStop()) {
        fail(active && isolated_driver_expiry(port_->view()) ?
             MotionFault::Deadline : MotionFault::Admission,now);
        return;
    }
    command_until_={};
    transition(MotionPhase::Stopping,now);
    if (timed_out) std::clog<<"MOTION_INPUT_EXPIRED (new gesture required)\n";
}
void MotionService::tick(Clock::time_point now,bool permitted) {
    if (phase_==MotionPhase::Offline || phase_==MotionPhase::Closed) return;
    if (phase_==MotionPhase::Fault) {
        if (mode_==MotionMode::Latched) { recover_latched_telemetry(now); return; }
        if (now<retry_at_) return;
        if (!port_->start()) {
            port_->retire(); retry_at_=now+2s;
            note_retry_failure(now,MotionFault::Transport);
            return;
        }
        transition(MotionPhase::WaitingFeedback,now);
        return;
    }
    auto v=port_->view();
    if (!v.running) {
        const bool expired=(phase_==MotionPhase::Armed || phase_==MotionPhase::Enabling) &&
            isolated_driver_expiry(v);
        fail(expired?MotionFault::Deadline:MotionFault::Transport,now);
        return;
    }
    if (phase_==MotionPhase::WaitingFeedback) {
        // Do not flush queued boot subscriptions before peer/transport readiness.
        if (v.ready) stop(now);
        else if (now-phase_at_>=5s) fail(MotionFault::Feedback,now);
        return;
    }
    if (!v.ready) { fail(MotionFault::Feedback,now); return; }
    if (phase_==MotionPhase::Stopping) {
        if (mode_==MotionMode::TelemetryOnly ? v.standstill_after_stop : v.stop_dispatched()) {
            if (mode_==MotionMode::TelemetryOnly && fault_!=MotionFault::None) {
                finish_retries("STOP_OBSERVED");
                std::clog<<"MOTION_TELEMETRY_RECOVERED (not actuation ready)\n";
            }
            fault_=MotionFault::None;
            transition(MotionPhase::Idle,now);
        }
        else if (now-phase_at_>=2s) fail(MotionFault::StopTimeout,now);
        return;
    }
    if (phase_==MotionPhase::Idle) return;
    if (!permitted) { stop(now); return; }
    if (phase_==MotionPhase::Enabling) {
        if (now>=command_until_) { stop(now); return; }
        if (v.enable_sent && v.enable_requested) {
            slew_at_=now;
            transition(MotionPhase::Armed,now);
        }
        return;
    }
    if (phase_==MotionPhase::Armed) {
        if (now>=command_until_) { stop(now); return; }
        if (!v.enable_sent || !v.enable_requested) { fail(MotionFault::Admission,now); return; }
    }
}
bool MotionService::fault_rearm_ready(const AdapterView& v) const noexcept {
    return mode_==MotionMode::Latched && phase_==MotionPhase::Fault &&
        recovery_==Recovery::Monitoring && v.running && v.ready &&
        v.stop_dispatched();
}
bool MotionService::reset_fault(Clock::time_point now) {
    // Fault recovery is not Arm. Do not send Enable, Neutral or a wheel
    // target, reset any sequence, or invent an observed stop.
    if (!fault_rearm_ready(port_->view())) return false;
    fault_=MotionFault::None;
    transition(MotionPhase::Idle,now);
    std::clog<<"MOTION_FAULT_RESET (new gesture required)\n";
    return true;
}
bool MotionService::arm(Clock::time_point now,bool permitted,
                        std::optional<Clock::time_point> deadline) {
    tick(now,permitted);
    if (mode_==MotionMode::TelemetryOnly || !permitted ||
        (deadline && (*deadline<=now || *deadline-now>100ms))) return false;
    const auto until=std::min(now+100ms,deadline.value_or(now+100ms));
    auto v=port_->view();
    if (phase_!=MotionPhase::Idle) return false;
    if (!v.ready) return false;
    if (v.enable_requested && v.enable_sent) {
        // Local readiness remains valid after an explicit Neutral. No hardware
        // enable or standstill wait is needed for the next deliberate gesture.
        command_until_=until;
        slew_at_=now;
        transition(MotionPhase::Armed,now);
        return true;
    }
    if (!v.stop_dispatched()) return false;
    if (!port_->requestEnable(until)) { fail(MotionFault::Admission,now,until); return false; }
    command_until_=until;
    transition(MotionPhase::Enabling,now);
    return true;
}
bool MotionService::submit(const MotionRequest& r,Clock::time_point now,bool permitted) {
    tick(now,permitted);
    // Reject replay even if it would otherwise be an eligible command.
    if (r.sequence<=last_sequence_) return false;
    last_sequence_=r.sequence;
    if (mode_==MotionMode::TelemetryOnly || !permitted || phase_!=MotionPhase::Armed) return false;
    if (r.deadline<=now || r.deadline-now>100ms) { stop(now); return false; }
    auto wheel=model_.inverse(r.target,r.limits);
    if (!wheel) { stop(now); return false; }
    // Legacy zero Setpoint requests protective STOP; coordinated peers use Neutral. A nonzero request
    // inside the physical wheel deadband instead transmits a zero setpoint
    // with its original deadline, keeping only the CURRENT gesture alive.
    // This lets a slowly displaced joystick cross the working threshold
    // without requiring a new pointer-down; no nonzero target is replayed.
    if (r.target.vx==0 && r.target.vy==0 && r.target.yaw==0) {
        stop(now); return phase_==MotionPhase::Stopping;
    }
    // Limits are immutable over one gesture. Never slew a prior vector
    // under a changed cap; require an observed STOP and a new gesture.
    if (command_limits_ && (command_limits_->translation_mps!=r.limits.translation_mps ||
        command_limits_->yaw_radps!=r.limits.yaw_radps || command_limits_->wheel_rpm!=r.limits.wheel_rpm)) {
        stop(now); return false;
    }
    wheel=Mecanum::slew(target_?target_->ideal_normalized:WheelRpm{},*wheel,
                        std::chrono::duration<double>(now-slew_at_).count(),r.limits.wheel_rpm);
    if (!wheel) { stop(now); return false; }
    if (!port_->commandWheels(wheel->raw,r.deadline)) { fail(MotionFault::Admission,now,r.deadline); return false; }
    target_=wheel; command_limits_=r.limits; slew_at_=now; command_until_=r.deadline;
    return true;
}
bool MotionService::neutral(uint64_t sequence,Clock::time_point now,bool permitted) {
    tick(now,permitted);
    if (!sequence || sequence<=last_sequence_) return false;
    last_sequence_=sequence;
    if (mode_==MotionMode::TelemetryOnly || !permitted) return false;
    if (phase_==MotionPhase::Enabling) {
        // A release before enable dispatch must cancel the pending enable.
        stop(now);
        return phase_==MotionPhase::Stopping;
    }
    if (phase_!=MotionPhase::Armed) return false;
    if (!port_->requestNeutral()) { fail(MotionFault::Admission,now); return false; }
    target_.reset(); command_limits_.reset(); slew_at_={}; command_until_={};
    transition(MotionPhase::Idle,now);
    return true;
}
void MotionService::close() {
    if (phase_==MotionPhase::Closed) return;
    if (phase_!=MotionPhase::Offline) {
        port_->requestStop();
        port_->requestDisable();
    }
    // Retire communication even if stop evidence is unavailable. The real
    // port gives queued STOP/DISABLE a bounded dispatch drain; neither local
    // packet dispatch nor closure certifies mechanical stop.
    port_->close(); target_.reset(); command_limits_.reset(); slew_at_={}; phase_=MotionPhase::Closed;
    finish_retries("CLOSED");
}
MotionStatus MotionService::status() const {
    auto v=port_->view();
    const bool rearm=fault_rearm_ready(v);
    return {phase_,fault_,std::move(v),target_,rearm};
}
}

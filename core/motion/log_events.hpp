#pragma once
#include "motion_service.hpp"
#include "../../logger/cpp/outbox.hpp"

namespace yorik::motion {
// Observes the same owner snapshot as telemetry. No acquisition, command,
// blocking I/O, authority change, or inference of physical stop from a phase.
class MotionEvents {
public:
    explicit MotionEvents(logger::Sink* sink, bool control) noexcept
        : sink_(sink), control_(control) {}
    void observe(const MotionStatus& s, std::uint64_t now) noexcept {
        if (!sink_) return;
        using logger::Severity;
        const bool first = !seen_;
        const bool ready = s.adapter.running && s.adapter.feedback.transport_feedback_ready;
        // A passive retry without fresh feedback is still the same outage.
        // Do not publish the temporary WaitingFeedback as a recovery. Report
        // each distinct failure reason once while feedback remains unavailable.
        const bool passive_outage=!control_ && !ready && s.fault!=MotionFault::None;
        const bool retrying=passive_outage && s.phase==MotionPhase::WaitingFeedback &&
            phase_==MotionPhase::Fault;
        if (first || (!retrying && phase_!=s.phase)) {
            emit(now, Severity::Notice, "MOTION_PHASE", phase_name(s.phase));
            phase_=s.phase;
        }
        if (!passive_outage) passive_faults_seen_=0;
        bool new_fault=first || fault_!=s.fault;
        if (passive_outage) {
            const auto bit=std::uint32_t{1}<<static_cast<unsigned>(s.fault);
            new_fault=!(passive_faults_seen_ & bit);
            passive_faults_seen_|=bit;
        }
        if (new_fault && s.fault != MotionFault::None) {
            emit(now, control_ ? Severity::Critical : Severity::Warning,
                 control_ ? "MOTION_CONTROL_FAULT" : "MOTION_TELEMETRY_FAULT",
                 fault_name(s.fault), logger::Phase::Failed);
        }
        if (!first && fault_ != MotionFault::None && s.fault == MotionFault::None)
            emit(now, Severity::Notice, "MOTION_FAULT_CLEARED", "OWNER_STATE");
        if (first || ready_ != ready) {
            emit(now, !first && !ready ? Severity::Warning : Severity::Notice,
                 "MOTION_FEEDBACK", ready ? (s.fault == MotionFault::None ?
                 "READY" : "READY_FAULT_RETAINED") : "UNAVAILABLE");
        }
        if (control_ && s.input_expiries!=input_expiries_) {
            emit(now, Severity::Warning, "MOTION_INPUT_EXPIRED", "DEADLINE");
            input_expiries_=s.input_expiries;
            expiry_recovering_=true;
        }
        if (s.fault!=MotionFault::None) expiry_recovering_=false;
        if (expiry_recovering_ && s.phase==MotionPhase::Idle && s.fault==MotionFault::None &&
            s.adapter.stop_dispatched()) {
            emit(now, Severity::Notice, "MOTION_INPUT_RECOVERED", "STOP_DISPATCHED");
            expiry_recovering_=false;
        }
        // Feedback can lose and regain standstill evidence for the same
        // admitted STOP/Neutral. Record the request once, not every edge.
        const auto& stop=s.adapter.stop_requested_at;
        if (s.adapter.standstill_after_stop && s.adapter.stop_admitted && stop &&
            (!observed_stop_ || *stop > *observed_stop_)) {
            emit(now, Severity::Notice, "MOTION_STOP_OBSERVED", "ENCODER_FEEDBACK");
            observed_stop_=stop;
        }
        seen_=true; fault_=s.fault; ready_=ready;
    }
private:
    logger::Sink* sink_;
    bool control_, seen_=false, ready_=false, expiry_recovering_=false;
    uint64_t input_expiries_=0;
    std::optional<Clock::time_point> observed_stop_;
    std::uint32_t passive_faults_seen_=0;
    MotionPhase phase_=MotionPhase::Offline;
    MotionFault fault_=MotionFault::None;
    void emit(std::uint64_t now, logger::Severity severity, std::string_view code,
              std::string_view reason, logger::Phase phase=logger::Phase::Observed) noexcept {
        sink_->offer({now,severity,phase,logger::Role::System,code,reason});
    }
    static std::string_view phase_name(MotionPhase phase) noexcept {
        switch (phase) {
        case MotionPhase::Offline: return "OFFLINE";
        case MotionPhase::WaitingFeedback: return "WAITING_FEEDBACK";
        case MotionPhase::Stopping: return "STOPPING";
        case MotionPhase::Idle: return "IDLE";
        case MotionPhase::Enabling: return "ENABLING";
        case MotionPhase::Armed: return "ARMED";
        case MotionPhase::Fault: return "FAULT";
        case MotionPhase::Closed: return "CLOSED";
        }
        return "UNKNOWN";
    }
    static std::string_view fault_name(MotionFault fault) noexcept {
        switch (fault) {
        case MotionFault::None: return "NONE";
        case MotionFault::Transport: return "TRANSPORT";
        case MotionFault::Feedback: return "FEEDBACK";
        case MotionFault::Deadline: return "DEADLINE";
        case MotionFault::Admission: return "ADMISSION";
        case MotionFault::StopTimeout: return "STOP_TIMEOUT";
        }
        return "UNKNOWN";
    }
};
}

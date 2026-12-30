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
        if (first || phase_ != s.phase) {
            emit(now, Severity::Notice, "MOTION_PHASE", phase_name(s.phase));
        }
        if ((first || fault_ != s.fault) && s.fault != MotionFault::None) {
            emit(now, control_ ? Severity::Critical : Severity::Warning,
                 control_ ? "MOTION_CONTROL_FAULT" : "MOTION_TELEMETRY_FAULT",
                 fault_name(s.fault), logger::Phase::Failed);
        }
        if (!first && fault_ != MotionFault::None && s.fault == MotionFault::None)
            emit(now, Severity::Notice, "MOTION_FAULT_CLEARED", "OWNER_STATE");
        const bool ready = s.adapter.running && s.adapter.ready;
        if (first || ready_ != ready) {
            emit(now, !first && !ready ? Severity::Warning : Severity::Notice,
                 "MOTION_FEEDBACK", ready ? (s.fault == MotionFault::None ?
                 "READY" : "READY_FAULT_RETAINED") : "UNAVAILABLE");
        }
        // Feedback can lose and regain standstill evidence for the same
        // admitted STOP/Neutral. Record the request once, not every edge.
        const auto& stop=s.adapter.stop_requested_at;
        if (s.adapter.standstill_after_stop && s.adapter.stop_admitted && stop &&
            (!observed_stop_ || *stop > *observed_stop_)) {
            emit(now, Severity::Notice, "MOTION_STOP_OBSERVED", "ENCODER_FEEDBACK");
            observed_stop_=stop;
        }
        seen_=true; phase_=s.phase; fault_=s.fault; ready_=ready;
    }
private:
    logger::Sink* sink_;
    bool control_, seen_=false, ready_=false;
    std::optional<Clock::time_point> observed_stop_;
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

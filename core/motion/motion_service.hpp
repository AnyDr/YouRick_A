#pragma once
#include "dji_adapter.hpp"
#include <memory>
#include <array>

namespace yorik::motion {
// Internal, single-thread owner contract. SCH supplies permission and source
// identity; neither local admission nor CAN success is a grant. Recovery
// never enables motion automatically; genuine fault reset and Arm are separate.
enum class MotionMode { Latched, TelemetryOnly };
enum class MotionPhase { Offline, WaitingFeedback, Stopping, Idle, Enabling, Armed, Fault, Closed };
enum class MotionFault { None, Transport, Feedback, Deadline, Admission, StopTimeout };
struct MotionRequest {
    uint64_t sequence; // strictly increasing over the service lifetime
    Clock::time_point deadline; // original monotonic source deadline, never extended
    Twist target;
    MotionLimits limits;
};
struct MotionStatus {
    MotionPhase phase=MotionPhase::Offline;
    MotionFault fault=MotionFault::None;
    AdapterView adapter;
    std::optional<WheelTarget> admitted_target;
    bool fault_rearm_ready=false; // local Reset Fault eligibility only; never permission
    uint64_t input_expiries=0; // owner-observed ordinary expiry episodes
};
// Narrow port for deterministic tests; only DjiAdapter is production hardware.
class MotionPort {
public:
    virtual ~MotionPort()=default;
    virtual bool start()=0;
    virtual void close()=0;
    // Fault teardown may finish asynchronously in the production
    // port; start must refuse until the previous transport is fully retired.
    virtual void retire() { close(); }
    virtual AdapterView view() const=0;
    virtual bool requestStop()=0;
    virtual bool requestNeutral()=0;
    virtual bool requestEnable(Clock::time_point deadline)=0;
    virtual bool requestDisable()=0;
    virtual bool commandWheels(const CommandRpm&,Clock::time_point)=0;
};
class MotionService {
public:
    explicit MotionService(MotionMode mode=MotionMode::Latched);
    explicit MotionService(std::unique_ptr<MotionPort> port,MotionMode mode=MotionMode::Latched);
    ~MotionService();
    bool start(Clock::time_point now);
    // Must be called by owner at nominal 20 ms and on permission loss.
    // Lower-layer deadline remains effective if this owner stops ticking.
    void tick(Clock::time_point now,bool permitted);
    bool reset_fault(Clock::time_point now);
    bool arm(Clock::time_point now,bool permitted,
             std::optional<Clock::time_point> deadline = {});
    bool submit(const MotionRequest&,Clock::time_point now,bool permitted);
    bool neutral(uint64_t sequence,Clock::time_point now,bool permitted);
    void stop(Clock::time_point now);
    void close();
    MotionStatus status() const;
private:
    std::unique_ptr<MotionPort> port_;
    const MotionMode mode_;
    enum class Recovery { Backoff, AwaitFeedback, Monitoring };
    Recovery recovery_=Recovery::Backoff; // only used while control remains Fault
    Clock::time_point retry_at_{};
    // Diagnostic-only cumulative failures during a recovery episode.
    std::array<std::uint64_t,static_cast<std::size_t>(MotionFault::StopTimeout)+1> retry_failures_{};
    std::uint64_t retry_total_=0;
    Clock::time_point retry_report_at_{};
    Mecanum model_{original_mecanum};
    MotionPhase phase_=MotionPhase::Offline;
    MotionFault fault_=MotionFault::None;
    Clock::time_point phase_at_{}, command_until_{};
    uint64_t last_sequence_=0, arm_tx_expired_=0, input_expiries_=0;
    std::optional<WheelTarget> target_;
    std::optional<MotionLimits> command_limits_;
    Clock::time_point slew_at_{};
    void transition(MotionPhase,Clock::time_point);
    void fail(MotionFault,Clock::time_point,Clock::time_point attempted_deadline={});
    void retire_for_retry(Clock::time_point);
    void note_retry_failure(Clock::time_point,MotionFault);
    void report_retries(const char*) const;
    void finish_retries(const char*);
    void recover_latched_telemetry(Clock::time_point);
    bool fault_rearm_ready(const AdapterView&) const noexcept;
};
}

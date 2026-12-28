#pragma once
#include "dji_adapter.hpp"
#include <memory>

namespace yorik::motion {
// Internal, single-thread owner contract. Future SCH/SSM binding must provide
// real permission and source identity. Neither this nor CAN success is a grant.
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
};
// Narrow port for deterministic tests; only DjiAdapter is production hardware.
class MotionPort {
public:
    virtual ~MotionPort()=default;
    virtual bool start()=0;
    virtual void close()=0;
    virtual AdapterView view() const=0;
    virtual bool requestStop()=0;
    virtual bool requestEnable(Clock::time_point deadline)=0;
    virtual bool requestDisable()=0;
    virtual bool commandWheels(const CommandRpm&,Clock::time_point)=0;
};
class MotionService {
public:
    MotionService();
    explicit MotionService(std::unique_ptr<MotionPort> port);
    ~MotionService();
    bool start(Clock::time_point now);
    // Must be called by owner at nominal 20 ms and on permission loss.
    // Lower-layer deadline remains effective if this owner stops ticking.
    void tick(Clock::time_point now,bool permitted);
    bool arm(Clock::time_point now,bool permitted,
             std::optional<Clock::time_point> deadline = {});
    bool submit(const MotionRequest&,Clock::time_point now,bool permitted);
    void stop(Clock::time_point now);
    void close();
    MotionStatus status() const;
private:
    std::unique_ptr<MotionPort> port_;
    Mecanum model_{original_mecanum};
    MotionPhase phase_=MotionPhase::Offline;
    MotionFault fault_=MotionFault::None;
    Clock::time_point phase_at_{}, command_until_{};
    uint64_t last_sequence_=0;
    std::optional<WheelTarget> target_;
    void transition(MotionPhase,Clock::time_point);
    void fail(MotionFault,Clock::time_point);
};
}

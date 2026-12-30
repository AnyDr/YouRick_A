#pragma once
#include "motion_lane.hpp"
#include <condition_variable>
#include <memory>
#include <mutex>
#include <thread>

namespace yorik::sch {
enum class BridgeKind { Arm, Setpoint, Neutral, Stop, Status, ResetFault };
enum class BridgePhase { Unknown, Offline, WaitingFeedback, Stopping, Idle, Enabling, Armed, Fault, Closed };
struct BridgeCall {
    BridgeKind kind=BridgeKind::Status;
    std::uint64_t control_sequence=0;
    MotionArmDispatch arm;
    MotionDispatch setpoint;
    MotionNeutralDispatch neutral;
    Ns reset_deadline=0;
};
struct BridgeEvidence {
    std::string instance;
    BridgePhase phase=BridgePhase::Unknown;
    bool healthy=false, running=false, ready=false, enabled=false, esc_fresh=false, stop_observed=false;
    Ns measured=0, stationary_since=0, stop_requested=0;
    bool input_expired=false, fault_rearm_ready=false;
    Ns stop_sent=0, observed=0; // command write and verified RPC observation, not encoder data
};
struct BridgeReply { bool admitted=false; BridgeEvidence evidence; };
// Worker-only port. Implementation must bound every exchange, never retry,
// verify both pinned generations and throw on unconfirmed delivery.
class MotionBridgePort {
public:
    virtual ~MotionBridgePort()=default;
    virtual BridgeReply exchange(const BridgeCall&,int timeout_ms)=0;
};
struct BridgeView {
    BridgeEvidence evidence;
    bool active=false, stop_required=false, fault=false;
    Ns stop_fence=0;
    bool neutral_path=false; // scoped release, no physical standstill claim
    bool rearm_available=false, reset_pending=false; // native reset eligibility / one admitted reset
    Ns reset_fence=0; // completed/cancelled recovery boundary, monotonic
};
// Single SCH producer, one RPC owner; no network call under mailbox mutex.
// No permission minting or motion replay. A bounded transport rebind uses the
// same pinned identity and must obtain fresh protective-stop evidence.
class MotionBridge {
public:
    using Factory=std::function<std::unique_ptr<MotionBridgePort>()>;
    MotionBridge(std::string instance,Factory);
    ~MotionBridge();
    MotionBridge(const MotionBridge&)=delete;
    MotionBridge& operator=(const MotionBridge&)=delete;
    bool post_reset_fault(Ns deadline);
    bool post_arm(MotionArmDispatch);
    bool post_setpoint(MotionDispatch);
    bool post_neutral(MotionNeutralDispatch);
    void post_stop();
    void request_status();
    BridgeView view() const;
    void close(); // supervisor only; joins bounded worker, not owner tick
private:
    const std::string instance_;
    mutable std::mutex mutex_;
    std::condition_variable cv_;
    BridgeView view_;
    std::optional<MotionArmDispatch> arm_;
    std::optional<MotionDispatch> latest_;
    std::optional<MotionNeutralDispatch> neutral_;
    std::uint64_t gesture_=0, remote_gesture_=0, high_gesture_=0, high_dispatch_=0, control_=0;
    Ns reset_deadline_=0, permitted_until_=0, next_status_=0, last_motion_dispatch_=0;
    bool link_recovery_=false; // true only for ambiguous IPC, not a genuine target fault
    bool arm_sent_=false, stop_pending_=false, status_pending_=true, closing_=false;
    std::thread worker_;
    // Latest selected vector only; mailbox timestamps survive until incident.
    struct SelectionTiming {
        std::uint64_t input_sequence=0, sequence=0;
        Ns issued=0, input_deadline=0, admitted_at=0, deadline=0;
    } last_selected_;
    Ns selected_at_=0, reply_at_=0;
    std::uint64_t selected_control_=0;
    void stop_locked(Ns, const char* reason=nullptr, const MotionDispatch* attempted=nullptr);
    void run(Factory);
};
}

#pragma once
#include "motion_bridge.hpp"

namespace yorik::sch {
// Facts supplied by the existing SCH owner, not command payloads. A scoped
// SSM observation deadline is necessary but never sufficient for admission.
inline const char* bridge_phase_name(BridgePhase p) {
    switch(p) {
        case BridgePhase::Offline:return "OFFLINE";
        case BridgePhase::WaitingFeedback:return "WAITING_FEEDBACK";
        case BridgePhase::Stopping:return "STOPPING";
        case BridgePhase::Idle:return "IDLE";
        case BridgePhase::Enabling:return "ENABLING";
        case BridgePhase::Armed:return "ARMED";
        case BridgePhase::Fault:return "FAULT";
        case BridgePhase::Closed:return "CLOSED";
        default:return "UNKNOWN";
    }
}
struct MotionPolicy {
    bool manual=false, inhibited=true;
    Ns evidence_until=0;
    motion::MotionLimits limits{};
};
// One owner (SCH), not a new arbiter. The target generation and RPC worker
// are fixed for this lifetime. Rebind of the transport never replays input.
class MotionOwner {
public:
    MotionOwner(std::string sch,std::string target,MotionBridge::Factory factory)
        :lane_(std::move(sch)),bridge_(std::move(target),std::move(factory)) {}
    struct Snapshot { BridgeView bridge; bool settled=false; };
    Snapshot snapshot(Ns now) const {
        auto v=read(now);
        // Keep unresolved lane-side fences visible even if a bridge reply
        // has completed its own (possibly earlier) stop fence.
        v.active=v.active || lane_.active();
        v.stop_required=v.stop_required || lane_.stop_required();
        const bool still=settled(v,now);
        return {std::move(v),still};
    }
    bool settled(Ns now) const {
        const auto v=read(now);
        return !lane_.active() && !lane_.stop_required() && settled(v,now);
    }
    // Configuration does not dispatch motion or certify standstill.
    // The active gesture retains its captured limits.
    bool configuration_idle(Ns now) const {
        const auto v=read(now);
        return !lane_.active() && !v.active;
    }
    // Pi-only power management for the immutable telemetry-only launch.
    // No motion can be admitted for this mode, even if feedback is lost.
    // Reject any contradictory observation of active/enabled propulsion.
    // This is NOT a physical standstill certification.
    bool telemetry_only_power_admissible(Ns now) const {
        const auto v=read(now);
        return !lane_.active() && !lane_.stop_required() && !v.active && !v.evidence.enabled &&
            v.evidence.phase!=BridgePhase::Enabling && v.evidence.phase!=BridgePhase::Armed;
    }
    // The existing SCH authority admits one discrete recovery request.
    // No motion lane or gesture is created and no new permission is minted.
    bool reset_fault(const Context& context,const Authority& a,const MotionPolicy& p,
                     Ns deadline,Ns now) {
        advance(a,p,now);
        const auto v=read(now);
        if (!(context==a.context) || a.expires<=now ||
            (a.role!=Role::Inspector && a.role!=Role::Developer) ||
            !p.manual || p.inhibited || p.evidence_until<=now ||
            lane_.active() || lane_.stop_required() || lane_.requires_authority() ||
            !v.rearm_available || v.stop_required || v.active || deadline<=now)
            return false;
        if (!bridge_.post_reset_fault(std::min({deadline,a.expires,p.evidence_until}))) return false;
        // A gesture issued before Reset may not become executable after
        // fault clearance, even if it had not yet reached the owner.
        lane_.revoke(now);
        return true;
    }
    bool begin(const MotionGesture& g,const Authority& a,const MotionPolicy& p,Ns now) {
        advance(a,p,now);
        const auto v=read(now);
        finish_reset_fence(v);
        if (!lane_.begin(g,a,conditions(p,v,now),now)) return false;
        return dispatch(a,p,now);
    }
    bool offer(const MotionIntent& i,const Authority& a,const MotionPolicy& p,Ns now) {
        advance(a,p,now);
        const auto v=read(now);
        if (!lane_.offer(i,a,conditions(p,v,now),now)) {
            advance(a,p,now); return false;
        }
        // Legacy all-zero AXES is a revoke; scoped RELEASE uses release().
        return dispatch(a,p,now);
    }
    bool axes(const MotionIntent& i,const Authority& a,const MotionPolicy& p,Ns now) {
        advance(a,p,now);
        const auto v=read(now);
        finish_reset_fence(v);
        const bool ok=lane_.axes(i,a,conditions(p,v,now),now);
        return dispatch(a,p,now) && ok;
    }
    bool release(const Context& context,std::uint64_t gesture,std::uint64_t sequence,
                 const Authority& a,const MotionPolicy& p,Ns now) {
        advance(a,p,now);
        const auto v=read(now);
        const bool ok=lane_.release(context,gesture,sequence,a,conditions(p,v,now),now);
        return dispatch(a,p,now) && ok;
    }
    void protect(Ns now) {
        lane_.revoke(now);
        bridge_.post_stop();
        stop_posted_=lane_.stop_required();
    }
    // Background work only. New input always supplies current authority
    // and policy, even when the previous gesture has been fully retired.
    // No drive can be pending without an active/retained lane. With neither,
    // a deny-by-default snapshot still services status and STOP evidence.
    template<class ReadFacts>
    void advance_background(Ns now,ReadFacts&& read_facts) {
        if (lane_.requires_authority()) {
            const auto facts=read_facts();
            advance(facts.first,facts.second,now);
        } else advance(Authority{},MotionPolicy{},now);
    }
    void advance(const Authority& a,const MotionPolicy& p,Ns now) {
        // Internal measurement refresh, not a UI status subscription. Idle
        // evidence is needed by admission and maintenance; slot capacity is 1.
        if (now>=next_refresh_) {
            const auto v=bridge_.view();
            if (!v.active && !v.stop_required) bridge_.request_status();
            next_refresh_=now+50000000ULL;
        }
        dispatch(a,p,now);
    }
    void close(Ns now) {
        // Shutdown owner only. STOP submission is not proof of stopping.
        lane_.revoke(now); bridge_.post_stop(); bridge_.close();
    }
private:
    MotionLane lane_;
    MotionBridge bridge_;
    Ns next_refresh_=0;
    bool stop_posted_=false;
    Ns applied_reset_fence_=0;
    void finish_reset_fence(const BridgeView& v) {
        if (v.reset_fence>applied_reset_fence_) {
            // Retire gestures created while reset was in flight as well.
            // Use the worker's actual completion time, not an idle poll time.
            lane_.revoke(v.reset_fence);
            applied_reset_fence_=v.reset_fence;
        }
    }
    BridgeView read(Ns& now) const {
        auto v=bridge_.view();
        // Worker can publish between owner clock sample and snapshot. Check
        // actual measurement age against a clock sampled after the snapshot.
        now=std::max(now,logger::observed_now());
        return v;
    }
    static bool fresh(const BridgeEvidence& e,Ns now) {
        return e.observed && e.observed<=now && now-e.observed<MotionLane::ttl;
    }
    static bool ready(const BridgeEvidence& e,Ns now) {
        return e.healthy && e.running && e.ready && fresh(e,now);
    }
    static bool command_settled(const BridgeView& v,Ns now) {
        const auto& e=v.evidence;
        return !v.active && !v.stop_required && !v.fault && ready(e,now) &&
            e.phase==BridgePhase::Idle && !e.enabled && e.stop_requested &&
            e.stop_sent>=e.stop_requested && e.stop_sent<=e.observed;
    }
    static bool settled(const BridgeView& v,Ns now) {
        const auto& e=v.evidence;
        return command_settled(v,now) && e.esc_fresh && e.measured && e.measured<=now &&
            now-e.measured<MotionLane::ttl && e.stop_observed &&
            e.stop_requested && e.stationary_since>=e.stop_requested &&
            e.measured>=e.stationary_since;
    }
    static MotionConditions conditions(const MotionPolicy& p,const BridgeView& v,Ns now) {
        MotionConditions c;
        c.instance=v.evidence.instance; c.manual=p.manual;
        // A recovered fault is eligible for Reset Fault only, never a
        // gesture. Native stop evidence remains distinct from healthy IDLE.
        c.ready=ready(v.evidence,now);
        c.inhibited=p.inhibited || v.fault || v.reset_pending || v.stop_required;
        c.evidence_until=p.evidence_until; c.limits=p.limits;
        c.standstill=command_settled(v,now);
        c.reengage=v.neutral_path && c.ready && !v.stop_required && !v.fault;
        return c;
    }
    bool dispatch(const Authority& a,const MotionPolicy& p,Ns now) {
        auto v=read(now);
        finish_reset_fence(v);
        auto c=conditions(p,v,now);
        lane_.advance(a,c,now);
        bool accepted=true;
        if (auto neutral=lane_.take_neutral()) {
            if (!bridge_.post_neutral(std::move(*neutral))) {lane_.revoke(now); accepted=false;}
        }
        if (auto arm=lane_.take_arm(a,c,now)) {
            if (!bridge_.post_arm(std::move(*arm))) {lane_.revoke(now); accepted=false;}
        }
        if (auto setpoint=lane_.take(a,c,now)) {
            if (!bridge_.post_setpoint(std::move(*setpoint))) {lane_.revoke(now); accepted=false;}
        }
        if (lane_.stop_required()) {
            if (!stop_posted_) {
                bridge_.post_stop(); stop_posted_=true;
            }
            v=read(now);
            const auto& e=v.evidence;
            // Retire the manual lane only with verified post-intent zero transmission.
            // The physical settled() predicate remains independent for maintenance.
            if ((command_settled(v,now) || v.rearm_available) &&
                lane_.confirm_stop(e.instance,e.stop_sent!=0,e.stop_sent,e.observed,now))
                stop_posted_=false;
        }
        return accepted;
    }
};
}

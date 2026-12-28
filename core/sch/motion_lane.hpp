#pragma once
#include "core.hpp"
#include "../motion/kinematics.hpp"
#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>
#include <utility>

namespace yorik::sch {
// Internal source candidate only. These facts must come from distinct trusted
// owners at the future SCH binding, NEVER from a Web request. Existing SSM
// deny-only operation provides no motion evidence (deadline zero).
struct MotionConditions {
    std::string instance;
    bool manual=false, ready=false, inhibited=true;
    Ns evidence_until=0; // scoped SSM observation deadline, not a lease/grant
    motion::MotionLimits limits{};
    bool standstill=false; // current target measurement, not logical IDLE
};
struct MotionGesture {
    std::string sch_generation;
    Context context;
    std::uint64_t sequence=0;
    Ns issued=0, deadline=0;
};
struct MotionIntent {
    Context context;
    std::uint64_t gesture=0, sequence=0;
    Ns issued=0, deadline=0;
    double drive=0, slide=0, turn=0; // normalized independent axes [-1,1]
};
struct MotionArmDispatch {
    std::string target_instance;
    std::uint64_t gesture=0;
    Ns deadline=0;
};
struct MotionDispatch {
    std::string target_instance;
    std::uint64_t sequence=0, gesture=0;
    Ns deadline=0;
    motion::Twist target;
    motion::MotionLimits limits;
};
// Single owner SCH lane; independent of the discrete command ledger/FIFO.
// No IPC, CAN, permission source, authority duplication or automatic resume.
class MotionLane {
public:
    static constexpr Ns ttl=100000000ULL; // current provisional 100 ms local bound
    explicit MotionLane(std::string generation):generation_(std::move(generation)) {
        if (generation_.empty()) throw std::invalid_argument("missing SCH generation");
    }
    bool begin(const MotionGesture& g,const Authority& a,const MotionConditions& c,Ns now) {
        advance(a,c,now);
        if (g.sch_generation!=generation_ || g.sequence<=highest_gesture_ ||
            !valid_time(g.issued,g.deadline,now) || !authorized(g.context,a,now)) return false;
        // Consume an authenticated, fresh BEGIN even if readiness denies it.
        // A retry of that gesture must not become an arm after recovery.
        highest_gesture_=g.sequence;
        if (active_ || stop_required_ || g.issued<=revoke_at_ ||
            !allowed(g.context,a,c,now) || !c.standstill) return false;
        gesture_=g;
        target_instance_=c.instance;
        authorization_until_=std::min({g.deadline,a.expires,c.evidence_until});
        limits_=c.limits;
        last_intent_=0; last_issued_=g.issued;
        active_=true;
        pending_arm_=MotionArmDispatch{target_instance_,g.sequence,authorization_until_};
        return true;
    }
    bool offer(const MotionIntent& i,const Authority& a,const MotionConditions& c,Ns now) {
        advance(a,c,now);
        if (!active_ || i.gesture!=gesture_.sequence || !(i.context==gesture_.context) ||
            i.sequence<=last_intent_) return false;
        if (!valid_time(i.issued,i.deadline,now) || i.issued<last_issued_ ||
            !axis(i.drive)||!axis(i.slide)||!axis(i.turn)) {
            revoke(now);
            return false;
        }
        last_intent_=i.sequence; last_issued_=i.issued;
        // Releasing all axes ends this gesture; a queued zero must not be
        // overtaken by an old nonzero packet.
        if (i.drive==0 && i.slide==0 && i.turn==0) { revoke(now); return true; }
        if (dispatch_sequence_==std::numeric_limits<std::uint64_t>::max()) {
            revoke(now); return false;
        }
        auto deadline=std::min({i.deadline,a.expires,c.evidence_until});
        authorization_until_=deadline;
        pending_=MotionDispatch{target_instance_,++dispatch_sequence_,gesture_.sequence,deadline,
            {i.drive*limits_.translation_mps,i.slide*limits_.translation_mps*0.5,
             i.turn*limits_.yaw_radps},limits_};
        return true;
    }
    std::optional<MotionArmDispatch> take_arm(const Authority& a,const MotionConditions& c,Ns now) {
        advance(a,c,now);
        auto result=std::move(pending_arm_); pending_arm_.reset();
        if (result) {
            result->deadline=std::min({result->deadline,a.expires,c.evidence_until});
            if (result->deadline<=now) { revoke(now); return {}; }
        }
        return result;
    }
    std::optional<MotionDispatch> take(const Authority& a,const MotionConditions& c,Ns now) {
        advance(a,c,now);
        if (pending_arm_) return {}; // explicit arm must be consumed first
        // No periodic replay. The executor receives the original effective
        // deadline and independently checks it; loss of this reply is a timeout.
        auto result=std::move(pending_); pending_.reset();
        if (result) result->deadline=std::min({result->deadline,a.expires,c.evidence_until});
        return result;
    }
    void advance(const Authority& a,const MotionConditions& c,Ns now) {
        if (active_ && (now>=authorization_until_ || !allowed(gesture_.context,a,c,now) ||
                        c.instance!=target_instance_ || !same_limits(c.limits,limits_)))
            revoke(now);
    }
    void revoke(Ns now) {
        // Called by existing protective/maintenance/lease transition paths.
        // May be invoked even without a current gesture, fencing delayed Begin.
        revoke_at_=std::max(revoke_at_,now);
        if (active_) { stop_required_=true; stop_fence_=now; }
        active_=false; pending_arm_.reset(); pending_.reset(); authorization_until_=0;
    }
    bool stop_required() const { return stop_required_; }
    bool active() const { return active_; }
    // Called only by future authenticated Motion evidence endpoint. A STOP
    // admission/ACK or prior stationary sample is insufficient. New target
    // instance after fault requires explicit supervisor reconciliation, not this.
    bool confirm_stop(const std::string& instance,bool post_stop_observed,
                      Ns stationary_since,Ns measured,Ns now) {
        if (!stop_required_ || !post_stop_observed || instance!=target_instance_ ||
            !stationary_since || stationary_since<stop_fence_ ||
            measured<stationary_since || measured>now || now-measured>=ttl) return false;
        stop_required_=false;
        return true;
    }
private:
    const std::string generation_;
    MotionGesture gesture_{};
    std::string target_instance_;
    motion::MotionLimits limits_{};
    std::uint64_t highest_gesture_=0,last_intent_=0,dispatch_sequence_=0;
    Ns authorization_until_=0,revoke_at_=0,stop_fence_=0,last_issued_=0;
    bool active_=false,stop_required_=false;
    std::optional<MotionArmDispatch> pending_arm_;
    std::optional<MotionDispatch> pending_;
    static bool valid_time(Ns issued,Ns expires,Ns now) {
        return issued && issued<=now && expires>now && expires-issued<=ttl;
    }
    static bool axis(double v) { return std::isfinite(v) && std::abs(v)<=1; }
    static bool positive(double v) { return std::isfinite(v) && v>0; }
    static bool same_limits(const motion::MotionLimits& a,const motion::MotionLimits& b) {
        return a.translation_mps==b.translation_mps && a.yaw_radps==b.yaw_radps && a.wheel_rpm==b.wheel_rpm;
    }
    static bool authorized(const Context& context,const Authority& a,Ns now) {
        return (a.role==Role::Inspector || a.role==Role::Developer) && a.expires>now &&
            !context.session.empty() && !context.lease.empty() && !context.epoch.empty() && context==a.context;
    }
    static bool allowed(const Context& context,const Authority& a,const MotionConditions& c,Ns now) {
        return authorized(context,a,now) && c.manual && c.ready && !c.inhibited &&
            !c.instance.empty() && c.evidence_until>now &&
            positive(c.limits.translation_mps) && positive(c.limits.yaw_radps) &&
            positive(c.limits.wheel_rpm) && c.limits.wheel_rpm<=motion::Mecanum::max_command_rpm;
    }
};
}

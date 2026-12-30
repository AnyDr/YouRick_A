#pragma once
#include "core.hpp"
#include "motion_speed.hpp"
#include <algorithm>
#include <cmath>
#include <limits>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <utility>

namespace yorik::sch {
// Facts must come from distinct trusted owners at the SCH binding, NEVER
// from a Web request. Scoped SSM evidence is not global hardware permission.
struct MotionConditions {
    std::string instance;
    bool manual=false, ready=false, inhibited=true;
    Ns evidence_until=0; // scoped SSM observation deadline, not a lease/grant
    motion::MotionLimits limits{};
    bool standstill=false; // manual command fence settled, not physical standstill
    bool reengage=false; // healthy scoped neutral path, never physical stop proof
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
    bool first_axes=false;
};
struct MotionNeutralDispatch {
    std::string target_instance;
    std::uint64_t sequence=0, gesture=0;
};
struct MotionDispatch {
    std::string target_instance;
    std::uint64_t sequence=0, gesture=0;
    Ns deadline=0;
    motion::Twist target;
    motion::MotionLimits limits;
    // Diagnostic correlation only; never used to renew authority.
    std::uint64_t input_sequence=0;
    Ns issued=0, input_deadline=0, admitted_at=0;
};
// Single owner SCH lane; independent of the discrete command ledger/FIFO.
// No IPC, CAN, permission source, authority duplication or automatic resume.
class MotionLane {
public:
    static constexpr Ns ttl=100000000ULL; // current provisional 100 ms local bound
    explicit MotionLane(std::string generation):generation_(std::move(generation)) {
        if (generation_.empty()) throw std::invalid_argument("missing SCH generation");
    }
    bool begin(const MotionGesture& g,const Authority& a,const MotionConditions& c,Ns now,bool first_axes=false) {
        advance(a,c,now);
        if (g.sch_generation!=generation_ || g.sequence<=highest_gesture_ ||
            !valid_time(g.issued,g.deadline,now) || !authorized(g.context,a,now)) return false;
        // Consume an authenticated, fresh BEGIN even if readiness denies it.
        // A retry of that gesture must not become an arm after recovery.
        highest_gesture_=g.sequence;
        if (active_ || stop_required_ || g.issued<=revoke_at_ ||
            !allowed(g.context,a,c,now) || (!c.standstill && !c.reengage)) return false;
        gesture_=g;
        target_instance_=c.instance;
        authorization_until_=std::min({g.deadline,a.expires,c.evidence_until});
        limits_=c.limits;
        last_intent_=0; last_issued_=g.issued; last_input_deadline_=g.deadline; last_admitted_=now;
        active_=true; retained_=false;
        pending_arm_=MotionArmDispatch{target_instance_,g.sequence,authorization_until_,first_axes};
        return true;
    }
    bool axes(const MotionIntent& i,const Authority& a,const MotionConditions& c,Ns now) {
        advance(a,c,now);
        if (!active_) {
            if (!i.sequence || !axis(i.drive)||!axis(i.slide)||!axis(i.turn) ||
                (i.drive==0 && i.slide==0 && i.turn==0) ||
                i.gesture<=revoke_at_) return false;
            if (!begin({generation_,i.context,i.gesture,i.issued,i.deadline},a,c,now,true))
                return false;
        }
        // Zero in the AXES stream is still the legacy protective STOP until
        // all peers use the separate scoped RELEASE operation.
        return offer(i,a,c,now);
    }
    bool release(const Context& context,std::uint64_t gesture,std::uint64_t sequence,
                 const Authority& a,const MotionConditions& c,Ns now) {
        advance(a,c,now);
        if (!gesture || !sequence || !authorized(context,a,now)) return false;
        // A release may beat the first AXES; retire that unopened request.
        // Never cancel a different active gesture or reopen retired input.
        if (!active_ || gesture!=gesture_.sequence || !(context==gesture_.context)) {
            highest_gesture_=std::max(highest_gesture_,gesture);
            return true;
        }
        if (sequence<=last_intent_) return true;
        if (dispatch_sequence_==std::numeric_limits<std::uint64_t>::max()) {
            revoke(now); return false;
        }
        pending_neutral_=MotionNeutralDispatch{target_instance_,++dispatch_sequence_,gesture};
        active_=false; retained_=true; authorization_until_=0;
        pending_arm_.reset(); pending_.reset();
        return true;
    }
    std::optional<MotionNeutralDispatch> take_neutral() {
        auto result=std::move(pending_neutral_); pending_neutral_.reset(); return result;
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
        last_intent_=i.sequence; last_issued_=i.issued; last_input_deadline_=i.deadline; last_admitted_=now;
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
             manual_yaw(i,limits_)},limits_,i.sequence,i.issued,i.deadline,now};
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
        if (active_ && now>=authorization_until_) {
            std::ostringstream line;
            line<<"MOTION_SCH_INPUT_EXPIRED gesture="<<gesture_.sequence
                <<" sample="<<last_intent_<<" dispatch="<<dispatch_sequence_
                <<" issued_ns="<<last_issued_<<" input_deadline_ns="<<last_input_deadline_
                <<" admitted_ns="<<last_admitted_<<" effective_deadline_ns="<<authorization_until_
                <<" observed_ns="<<now<<" pending="<<bool(pending_);
            std::clog<<line.str()<<'\n';
        }
        if ((active_ || retained_) && (!allowed(gesture_.context,a,c,now) ||
            c.instance!=target_instance_ || (active_ &&
            (now>=authorization_until_ || !same_limits(c.limits,limits_)))))
            revoke(now);
    }
    void revoke(Ns now) {
        // Called by existing protective/maintenance/lease transition paths.
        // May be invoked even without a current gesture, fencing delayed Begin.
        revoke_at_=std::max(revoke_at_,now);
        if (active_ || retained_) { stop_required_=true; stop_fence_=now; }
        active_=false; retained_=false; pending_arm_.reset(); pending_.reset(); pending_neutral_.reset(); authorization_until_=0;
    }
    bool stop_required() const { return stop_required_; }
    bool active() const { return active_; }
    // Neutral leaves the native enabled path retained. It still needs
    // continuous permission checks, unlike a fully revoked idle lane.
    bool requires_authority() const { return active_ || retained_; }
    // Only the bridge supplies verified post-intent zero transmission.
    // This releases the manual fence, not a physical standstill claim.
    bool confirm_stop(const std::string& instance,bool stop_dispatched,
                      Ns sent,Ns observed,Ns now) {
        if (!stop_required_ || !stop_dispatched || instance!=target_instance_ ||
            !sent || observed<stop_fence_ || observed<sent || observed>now || now-observed>=ttl) return false;
        stop_required_=false;
        return true;
    }
private:
    const std::string generation_;
    MotionGesture gesture_{};
    std::string target_instance_;
    motion::MotionLimits limits_{};
    std::uint64_t highest_gesture_=0,last_intent_=0,dispatch_sequence_=0;
    Ns authorization_until_=0,revoke_at_=0,stop_fence_=0,last_issued_=0,last_input_deadline_=0,last_admitted_=0;
    bool active_=false,retained_=false,stop_required_=false;
    std::optional<MotionArmDispatch> pending_arm_;
    std::optional<MotionDispatch> pending_;
    std::optional<MotionNeutralDispatch> pending_neutral_;
    // Pure pivot spans the working range. Fade the minimum increment out
    // over one minimum wheel-equivalent translation speed to avoid a yaw
    // step at the horizontal sector edge; normal mixed mapping is unchanged.
    static double manual_yaw(const MotionIntent& i,const motion::MotionLimits& l) {
        const double linear=i.turn*l.yaw_radps;
        if (i.turn==0) return 0;
        const double minimum=motion::Mecanum::min_working_rpm*MotionSpeed::rpm_to_yaw;
        const double maximum=std::min(l.yaw_radps,l.wheel_rpm*MotionSpeed::rpm_to_yaw);
        if (maximum<minimum) return linear;
        const double pivot=std::copysign(minimum+std::abs(i.turn)*(maximum-minimum),i.turn);
        const double translation=(std::abs(i.drive)+0.5*std::abs(i.slide))*l.translation_mps;
        const double working=motion::Mecanum::min_working_rpm*MotionSpeed::rpm_to_translation;
        const double weight=std::clamp(1-translation/working,0.0,1.0);
        return linear+weight*(pivot-linear);
    }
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

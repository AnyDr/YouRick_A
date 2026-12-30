#include "sch_motion_port.hpp"

namespace yorik::motion {
namespace {
sch::BridgePhase phase(v1::Phase p) {
    using P=sch::BridgePhase;
    switch(p) {
        case v1::OFFLINE:return P::Offline;
        case v1::WAITING_FEEDBACK:return P::WaitingFeedback;
        case v1::STOPPING:return P::Stopping;
        case v1::IDLE:return P::Idle;
        case v1::ENABLING:return P::Enabling;
        case v1::ARMED:return P::Armed;
        case v1::FAULT:return P::Fault;
        case v1::CLOSED:return P::Closed;
        default:throw ycl::Error("MOTION_BRIDGE_PHASE");
    }
}
class Port final:public sch::MotionBridgePort {
    const std::string motion_;
    MotionRpcClient client_;
public:
    Port(const std::filesystem::path& path,ycl::SharedAccess access,
         const std::string& sch,const std::string& motion)
        :motion_(motion),client_(path,access,sch,motion) {}
    sch::BridgeReply exchange(const sch::BridgeCall& call,int timeout_ms) override {
        v1::Request request;
        switch(call.kind) {
            case sch::BridgeKind::Arm: {
                if (call.arm.target_instance!=motion_) throw ycl::Error("MOTION_BRIDGE_TARGET");
                auto* a=request.mutable_arm();
                a->set_control_sequence(call.control_sequence);
                a->set_gesture_sequence(call.arm.gesture);
                a->set_source_deadline_ns(call.arm.deadline);
                break;
            }
            case sch::BridgeKind::Setpoint: {
                const auto& d=call.setpoint;
                if (d.target_instance!=motion_) throw ycl::Error("MOTION_BRIDGE_TARGET");
                auto* p=request.mutable_setpoint();
                p->set_control_sequence(call.control_sequence);
                p->set_gesture_sequence(d.gesture);
                p->set_dispatch_sequence(d.sequence);
                p->set_source_deadline_ns(d.deadline);
                p->set_vx_mps(d.target.vx); p->set_vy_mps(d.target.vy);
                p->set_yaw_radps(d.target.yaw);
                p->set_max_translation_mps(d.limits.translation_mps);
                p->set_max_yaw_radps(d.limits.yaw_radps);
                p->set_max_wheel_rpm(d.limits.wheel_rpm);
                break;
            }
            case sch::BridgeKind::Neutral: {
                const auto& d=call.neutral;
                if (d.target_instance!=motion_) throw ycl::Error("MOTION_BRIDGE_TARGET");
                auto* n=request.mutable_neutral();
                n->set_control_sequence(call.control_sequence);
                n->set_gesture_sequence(d.gesture);
                n->set_dispatch_sequence(d.sequence);
                break;
            }
            case sch::BridgeKind::ResetFault: {
                auto* r=request.mutable_reset_fault();
                r->set_control_sequence(call.control_sequence);
                r->set_source_deadline_ns(call.reset_deadline);
                break;
            }
            case sch::BridgeKind::Stop:request.mutable_stop()->set_control_sequence(call.control_sequence);break;
            case sch::BridgeKind::Status:request.mutable_status();break;
        }
        auto reply=client_.exchange(std::move(request),timeout_ms);
        const auto& s=reply.status();
        return {call.kind==sch::BridgeKind::Status || reply.disposition()==v1::ADMITTED,
            {motion_,phase(s.phase()),s.fault()==v1::NO_FAULT,s.running(),s.ready(),
             s.enable_requested() && s.enable_sent(),s.esc_fresh(),s.stop_observed() &&
                 !s.enable_requested() && !s.enable_sent(),s.esc_measured_monotonic_ns(),
             s.stationary_since_monotonic_ns(),s.stop_requested_monotonic_ns(),s.fault()==v1::DEADLINE,s.fault_rearm_ready(),s.stop_sent_monotonic_ns()}};
    }
};
}
sch::MotionBridge::Factory make_sch_motion_port(std::filesystem::path path,ycl::SharedAccess access,
                                               std::string sch_instance,std::string motion_instance) {
    return [path=std::move(path),access,sch_instance=std::move(sch_instance),
            motion_instance=std::move(motion_instance)] {
        return std::make_unique<Port>(path,access,sch_instance,motion_instance);
    };
}
}

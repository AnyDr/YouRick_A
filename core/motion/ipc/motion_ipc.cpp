#include "motion_ipc.hpp"
#include <algorithm>

namespace yorik::motion {
using Ns=uint64_t;
using namespace std::chrono_literals;
namespace {
std::string checked_id(std::string id) {
    if (!ycl::valid_id(id)) throw ycl::Error("MOTION_INSTANCE");
    return id;
}
ycl::SharedAccess checked_access(ycl::SharedAccess access) {
    if (access.owner==0 || access.group==0) throw ycl::Error("MOTION_CAPABILITY");
    return access;
}
v1::Disposition disposition(ExecutorResult r) {
    switch(r) {
        case ExecutorResult::Accepted:return v1::ADMITTED;
        case ExecutorResult::Stale:return v1::STALE;
        case ExecutorResult::Invalid:return v1::INVALID;
        case ExecutorResult::Denied:return v1::DENIED;
    }
    return v1::DISPOSITION_UNSPECIFIED;
}
v1::Phase phase(MotionPhase p) {
    switch(p) {
        case MotionPhase::Offline:return v1::OFFLINE;
        case MotionPhase::WaitingFeedback:return v1::WAITING_FEEDBACK;
        case MotionPhase::Stopping:return v1::STOPPING;
        case MotionPhase::Idle:return v1::IDLE;
        case MotionPhase::Enabling:return v1::ENABLING;
        case MotionPhase::Armed:return v1::ARMED;
        case MotionPhase::Fault:return v1::FAULT;
        case MotionPhase::Closed:return v1::CLOSED;
    }
    return v1::PHASE_UNSPECIFIED;
}
v1::Fault fault(MotionFault f) {
    switch(f) {
        case MotionFault::None:return v1::NO_FAULT;
        case MotionFault::Transport:return v1::TRANSPORT;
        case MotionFault::Feedback:return v1::FEEDBACK;
        case MotionFault::Deadline:return v1::DEADLINE;
        case MotionFault::Admission:return v1::ADMISSION;
        case MotionFault::StopTimeout:return v1::STOP_TIMEOUT;
    }
    return v1::FAULT_UNSPECIFIED;
}
// Sample steady clock BEFORE Linux monotonic for incoming deadlines (never
// extend by conversion latency); don't assume their numerical epochs match.
std::optional<Clock::time_point> deadline(Ns source,Ns envelope,Ns ns,Clock::time_point before) {
    if (!source || source<=ns || source-ns>100000000ULL || envelope<=ns) return {};
    // The RPC envelope bounds delivery, not execution. Only the original
    // authorized source deadline controls actuation after delivery.
    return before+std::chrono::nanoseconds(source-ns);
}
// Linux monotonic sampled BEFORE steady for outgoing evidence; timestamps
// are rounded conservatively earlier, never synthesized from publication time.
Ns stamp(std::optional<Clock::time_point> measurement,Ns ns,Clock::time_point after) {
    if (!measurement || *measurement>after) return 0;
    auto age=std::chrono::duration_cast<std::chrono::nanoseconds>(after-*measurement).count();
    return age<0 || static_cast<Ns>(age)>=ns ? 0 : ns-static_cast<Ns>(age);
}
void status(v1::Status& out,const MotionStatus& s) {
    const auto ns=ycl::monotonic_ns(); const auto after=Clock::now();
    const auto& a=s.adapter; const auto& f=a.feedback;
    out.set_phase(phase(s.phase)); out.set_fault(fault(s.fault));
    out.set_running(a.running); out.set_ready(a.ready);
    out.set_enable_requested(a.enable_requested); out.set_enable_sent(a.enable_sent);
    out.set_esc_fresh(f.esc_fresh); out.set_battery_fresh(f.battery_fresh);
    out.set_odometry_valid(f.odometry_valid);
    auto measured=stamp(f.esc_measured_at,ns,after);
    auto still=stamp(f.stationary_since,ns,after);
    auto requested=stamp(a.stop_requested_at,ns,after);
    out.set_esc_measured_monotonic_ns(measured);
    out.set_stationary_since_monotonic_ns(still);
    out.set_stop_requested_monotonic_ns(requested);
    out.set_stop_observed(a.standstill_after_stop && measured && still && requested &&
                          still>=requested && measured>=still && ns-measured<100000000ULL);
    auto sent=stamp(a.stop_sent_at,ns,after);
    if (a.stop_dispatched() && sent && requested && sent>=requested) out.set_stop_sent_monotonic_ns(sent);
    out.set_fault_rearm_ready(s.fault_rearm_ready && out.stop_sent_monotonic_ns()!=0);
}
}
MotionWire::MotionWire(MotionExecutor& executor,std::string sch,std::string motion,EndpointMode mode)
    :executor_(executor),sch_instance_(checked_id(std::move(sch))),
     motion_instance_(checked_id(std::move(motion))),mode_(mode) {}
MotionEndpoint::MotionEndpoint(MotionExecutor& executor,const std::filesystem::path& path,
    ycl::SharedAccess access,std::string sch,std::string motion,EndpointMode mode)
    :executor_(executor),wire_(executor,std::move(sch),std::move(motion),mode),
     router_(path,checked_access(access)) {}
v1::Reply MotionWire::respond(const v1::Request& r) {
    const auto before=Clock::now(); const auto ns=ycl::monotonic_ns();
    if (!r.has_header()) throw ycl::Error("MOTION_MISSING_HEADER");
    auto result=ycl::validate_request_header(r.header(),motion_instance_,ns);
    if (result==ycl::v1::OK && (!r.has_header() || r.header().source_instance_id()!=sch_instance_ ||
        !r.header().has_expected_worker_generation() ||
        r.header().expected_worker_generation()!=motion_instance_))
        result=ycl::v1::STALE_GENERATION;
    v1::Reply reply;
    *reply.mutable_header()=ycl::make_reply_header(r.header(),motion_instance_,result);
    if (result!=ycl::v1::OK) return reply;
    if (ycl::monotonic_ns()>=r.header().deadline_monotonic_ns()) {
        reply.mutable_header()->set_result(ycl::v1::DEADLINE_EXPIRED);
        return reply;
    }
    ExecutorResult d=ExecutorResult::Invalid;
    if (mode_==EndpointMode::TelemetryOnly && (r.has_arm() || r.has_setpoint() || r.has_neutral() || r.has_reset_fault())) {
        d=ExecutorResult::Denied; // immutable runtime mode; STOP/Status remain available
    } else if (r.has_reset_fault()) {
        const auto& reset=r.reset_fault();
        auto a=deadline(reset.source_deadline_ns(),r.header().deadline_monotonic_ns(),ns,before);
        d=executor_.reset_fault(reset.control_sequence(),a.value_or(Clock::time_point{}),Clock::now());
    } else if (r.has_arm()) {
        auto a=deadline(r.arm().source_deadline_ns(),r.header().deadline_monotonic_ns(),ns,before);
        d=executor_.arm(r.arm().control_sequence(),r.arm().gesture_sequence(),
                        a.value_or(Clock::time_point{}),Clock::now());
    } else if (r.has_setpoint()) {
        const auto& p=r.setpoint();
        auto a=deadline(p.source_deadline_ns(),r.header().deadline_monotonic_ns(),ns,before);
        // Even a malformed/expired current setpoint reaches the executor's
        // reject/revoke path with an expired deadline, never a new command.
        MotionRequest m{p.dispatch_sequence(),a.value_or(Clock::time_point{}),
            {p.vx_mps(),p.vy_mps(),p.yaw_radps()},
            {p.max_translation_mps(),p.max_yaw_radps(),p.max_wheel_rpm()}};
        d=executor_.setpoint(p.control_sequence(),p.gesture_sequence(),m,Clock::now());
    } else if (r.has_neutral()) {
        const auto& n=r.neutral();
        d=executor_.neutral(n.control_sequence(),n.gesture_sequence(),n.dispatch_sequence(),Clock::now());
    } else if (r.has_stop()) {
        d=executor_.stop(r.stop().control_sequence(),Clock::now());
    } else if (r.has_status()) {
        // Status does not renew authority/deadlines or establish permission.
    } else {
        reply.mutable_header()->set_result(ycl::v1::INVALID_REQUEST);
        return reply;
    }
    if (!r.has_status()) reply.set_disposition(disposition(d));
    status(*reply.mutable_status(),executor_.status());
    if (mode_==EndpointMode::TelemetryOnly) reply.mutable_status()->set_fault_rearm_ready(false);
    return reply;
}
void MotionEndpoint::step() {
    executor_.tick(Clock::now());
    try {
        auto msg=router_.receive(5); // bounded control-watchdog wake, not UI polling
        if (msg) {
            v1::Request r;
            if (r.ParseFromString(msg->payload)) {
                auto reply=wire_.respond(r); std::string bytes;
                if (!reply.SerializeToString(&bytes) || bytes.size()>ycl::max_message_bytes)
                    throw ycl::Error("MOTION_REPLY_ENCODING");
                router_.reply(*msg,bytes); // failure propagates; no retry
            }
        }
    } catch (...) {
        executor_.disconnect(Clock::now());
        throw; // endpoint owner must stop/close service; no reconnect/replay
    }
    executor_.tick(Clock::now());
}
void MotionEndpoint::close() { executor_.disconnect(Clock::now()); router_.close(); }
MotionRpcClient::MotionRpcClient(const std::filesystem::path& path,ycl::SharedAccess access,
    std::string sch,std::string motion):sch_instance_(checked_id(std::move(sch))),
    motion_instance_(checked_id(std::move(motion))),dealer_(path,checked_access(access)) {}
v1::Reply MotionRpcClient::exchange(v1::Request r,int timeout_ms) {
    if (timeout_ms<1 || timeout_ms>20) throw ycl::Error("MOTION_RPC_TIMEOUT");
    *r.mutable_header()=ycl::make_request_header(sch_instance_,timeout_ms,motion_instance_);
    std::string bytes;
    if (!r.SerializeToString(&bytes) || bytes.size()>ycl::max_message_bytes)
        throw ycl::Error("MOTION_REQUEST_ENCODING");
    try {
        v1::Reply reply;
        if (!reply.ParseFromString(dealer_.exchange(bytes,timeout_ms)) || !reply.has_header())
            throw ycl::Error("MOTION_INVALID_REPLY");
        ycl::validate_reply_header(reply.header(),r.header());
        if (reply.header().result()!=ycl::v1::OK || !reply.has_status() ||
            reply.status().phase()==v1::PHASE_UNSPECIFIED || reply.status().fault()==v1::FAULT_UNSPECIFIED ||
            (!r.has_status() && reply.disposition()==v1::DISPOSITION_UNSPECIFIED) ||
            ycl::monotonic_ns()>=r.header().deadline_monotonic_ns())
            throw ycl::Error("MOTION_REPLY_UNCONFIRMED");
        return reply;
    } catch (...) { dealer_.close(); throw; }
}
}

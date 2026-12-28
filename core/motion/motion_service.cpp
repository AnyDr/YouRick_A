#include "motion_service.hpp"
#include <stdexcept>
#include <algorithm>
namespace yorik::motion {
using namespace std::chrono_literals;
namespace {
class DjiPort final : public MotionPort {
    DjiAdapter adapter_;
public:
    bool start() override { return adapter_.start(); }
    void close() override { adapter_.close(); }
    AdapterView view() const override { return adapter_.view(); }
    bool requestStop() override { return adapter_.requestStop(); }
    bool requestEnable(Clock::time_point deadline) override { return adapter_.requestEnable(deadline); }
    bool requestDisable() override { return adapter_.requestDisable(); }
    bool commandWheels(const CommandRpm& r,Clock::time_point d) override { return adapter_.commandWheels(r,d); }
};
}
MotionService::MotionService():MotionService(std::make_unique<DjiPort>()) {}
MotionService::MotionService(std::unique_ptr<MotionPort> port):port_(std::move(port)) {
    if (!port_) throw std::invalid_argument("missing motion port");
}
MotionService::~MotionService() { close(); }
void MotionService::transition(MotionPhase p,Clock::time_point now) {
    phase_=p; phase_at_=now;
}
bool MotionService::start(Clock::time_point now) {
    if (phase_!=MotionPhase::Offline) return false;
    if (!port_->start()) { fail(MotionFault::Transport,now); return false; }
    transition(MotionPhase::WaitingFeedback,now);
    return true;
}
void MotionService::fail(MotionFault f,Clock::time_point now) {
    target_.reset(); command_until_={};
    if (phase_==MotionPhase::Fault || phase_==MotionPhase::Closed) return;
    fault_=f;
    // Best-effort protective request, then inhibit further TX if admission fails.
    if (!port_->requestStop()) port_->close();
    transition(MotionPhase::Fault,now);
}
void MotionService::stop(Clock::time_point now) {
    target_.reset(); command_until_={};
    if (phase_==MotionPhase::Offline || phase_==MotionPhase::Closed ||
        phase_==MotionPhase::Fault || phase_==MotionPhase::Stopping) return;
    if (!port_->requestStop()) { fail(MotionFault::Admission,now); return; }
    transition(MotionPhase::Stopping,now);
}
void MotionService::tick(Clock::time_point now,bool permitted) {
    if (phase_==MotionPhase::Offline || phase_==MotionPhase::Closed || phase_==MotionPhase::Fault) return;
    auto v=port_->view();
    if (!v.running) { fail(MotionFault::Transport,now); return; }
    if (phase_==MotionPhase::WaitingFeedback) {
        // Do not flush queued boot subscriptions before the first genuine feedback.
        if (v.ready) stop(now);
        else if (now-phase_at_>=5s) fail(MotionFault::Feedback,now);
        return;
    }
    if (!v.ready) { fail(MotionFault::Feedback,now); return; }
    if (phase_==MotionPhase::Stopping) {
        if (v.standstill_after_stop) transition(MotionPhase::Idle,now);
        else if (now-phase_at_>=2s) fail(MotionFault::StopTimeout,now);
        return;
    }
    if (phase_==MotionPhase::Idle) return;
    if (!permitted) { stop(now); return; }
    if (phase_==MotionPhase::Enabling) {
        if (now>=command_until_) { fail(MotionFault::Deadline,now); return; }
        if (v.enable_sent && v.enable_requested) transition(MotionPhase::Armed,now);
        return;
    }
    if (phase_==MotionPhase::Armed) {
        if (!v.enable_sent || !v.enable_requested) { fail(MotionFault::Admission,now); return; }
        if (now>=command_until_) fail(MotionFault::Deadline,now);
    }
}
bool MotionService::arm(Clock::time_point now,bool permitted,
                        std::optional<Clock::time_point> deadline) {
    tick(now,permitted);
    if (!permitted || phase_!=MotionPhase::Idle ||
        (deadline && *deadline<=now)) return false;
    const auto until=std::min(now+100ms,deadline.value_or(now+100ms));
    auto v=port_->view();
    if (!v.ready || !v.standstill_after_stop) return false;
    if (!port_->requestEnable(until)) { fail(MotionFault::Admission,now); return false; }
    command_until_=until;
    transition(MotionPhase::Enabling,now);
    return true;
}
bool MotionService::submit(const MotionRequest& r,Clock::time_point now,bool permitted) {
    tick(now,permitted);
    // Reject replay even if it would otherwise be an eligible command.
    if (r.sequence<=last_sequence_) return false;
    last_sequence_=r.sequence;
    if (!permitted || phase_!=MotionPhase::Armed) return false;
    if (r.deadline<=now || r.deadline-now>100ms) { fail(MotionFault::Deadline,now); return false; }
    auto wheel=model_.inverse(r.target,r.limits);
    if (!wheel || wheel->below_working_minimum) { stop(now); return false; }
    if (wheel->raw==CommandRpm{}) { stop(now); return phase_==MotionPhase::Stopping; }
    if (!port_->commandWheels(wheel->raw,r.deadline)) { fail(MotionFault::Admission,now); return false; }
    target_=wheel; command_until_=r.deadline;
    return true;
}
void MotionService::close() {
    if (phase_==MotionPhase::Closed) return;
    if (phase_!=MotionPhase::Offline) {
        port_->requestStop();
        port_->requestDisable();
    }
    // Shutdown of communication is not proof of protective packet dispatch.
    // Normal coordinated shutdown must first obtain post-STOP evidence.
    port_->close(); target_.reset(); phase_=MotionPhase::Closed;
}
MotionStatus MotionService::status() const {
    return {phase_,fault_,port_->view(),target_};
}
}

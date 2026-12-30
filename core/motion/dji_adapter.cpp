#include "dji_adapter.hpp"
#include <cstdlib>

namespace yorik::motion {
using namespace std::chrono_literals;
DjiAdapter::DjiAdapter(bool passive_start,bool allow_new_origin)
    :tracker_(allow_new_origin),passive_start_(passive_start) {
    robot_.bindCallbackDataRobotMasterState([this](const DjiState& s) {
        std::lock_guard<std::mutex> lock(mutex_);
        tracker_.ingest(s);
    });
    robot_.bindCallbackReply([this](const robomaster_can_controller::Message& m) {
        std::lock_guard<std::mutex> lock(mutex_);
        reply_=ReplyObservation{m.getType(),m.getSequence(),m.getPayload(),Clock::now()};
    });
}
DjiAdapter::~DjiAdapter() { close(); }
bool DjiAdapter::start() {
    if (started_) return false;
    started_=true;
    return robot_.init("can0",passive_start_);
}
void DjiAdapter::close(bool drain_protection) {
    // Transport closure is not mechanical stop/hold confirmation.
    robot_.stopTransport(drain_protection);
    std::lock_guard<std::mutex> lock(mutex_);
    enable_requested_=false; stop_admitted_=false; stop_at_.reset();
}
AdapterView DjiAdapter::view() const {
    AdapterView v;
    {
        std::lock_guard<std::mutex> lock(mutex_);
        v.feedback=tracker_.view(Clock::now());
        v.last_reply=reply_;
        v.enable_requested=enable_requested_;
        v.stop_requested_at=stop_at_;
        v.stop_admitted=stop_admitted_;
    }
    v.running=robot_.isRunning();
    v.enable_sent=robot_.enableSent();
    v.transport=robot_.diagnostics();
    v.ready=robot_.commandReady();
    v.stop_sent_at=robot_.stopSentAt();
    // Physical observation remains a diagnostic/maintenance fact, not a manual gate.
    v.standstill_after_stop=v.running && v.feedback.transport_feedback_ready && v.stop_admitted && v.stop_requested_at &&
        v.feedback.stationary_since && *v.feedback.stationary_since>=*v.stop_requested_at;
    return v;
}
bool DjiAdapter::requestStop() {
    {
        std::lock_guard<std::mutex> lock(mutex_);
        enable_requested_=false; stop_admitted_=false; stop_at_=Clock::now();
    }
    const bool admitted=robot_.commandStop();
    std::lock_guard<std::mutex> lock(mutex_);
    stop_admitted_=admitted;
    return admitted;
}
bool DjiAdapter::requestNeutral() {
    const auto v=view();
    if (!v.ready || !v.enable_requested || !v.enable_sent) return false;
    {
        std::lock_guard<std::mutex> lock(mutex_);
        stop_admitted_=false; stop_at_=Clock::now();
    }
    const bool admitted=robot_.commandNeutral();
    std::lock_guard<std::mutex> lock(mutex_);
    stop_admitted_=admitted;
    return admitted;
}
bool DjiAdapter::requestDisable() {
    {
        std::lock_guard<std::mutex> lock(mutex_);
        enable_requested_=false; stop_admitted_=false; stop_at_.reset();
    }
    return robot_.commandDisable();
}
bool DjiAdapter::requestEnable(std::optional<Clock::time_point> deadline) {
    const auto v=view();
    if (!v.stop_dispatched()) return false;
    const bool admitted=robot_.commandEnable(deadline);
    std::lock_guard<std::mutex> lock(mutex_);
    enable_requested_=admitted;
    stop_admitted_=false; stop_at_.reset();
    return admitted;
}
bool DjiAdapter::commandWheels(const CommandRpm& raw, Clock::time_point deadline) {
    const auto v=view();
    const auto now=Clock::now();
    bool valid=v.ready && v.enable_requested && v.enable_sent && deadline>now && deadline-now<=100ms;
    for (int rpm:raw) {
        const int magnitude=std::abs(rpm);
        valid &= magnitude<=Mecanum::max_command_rpm &&
            (magnitude==0 || magnitude>=Mecanum::min_working_rpm);
    }
    if (valid && robot_.commandWheelRPM(raw[0],raw[1],raw[2],raw[3],deadline)) {
        // The last neutral observation must not certify a newly admitted drive.
        std::lock_guard<std::mutex> lock(mutex_);
        stop_admitted_=false; stop_at_.reset();
        return true;
    }
    if (v.enable_requested) requestStop();
    return false;
}
}

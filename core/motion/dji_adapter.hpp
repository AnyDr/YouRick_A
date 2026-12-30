#pragma once
#include "feedback.hpp"
#include "robomaster_can_controller/robomaster.h"
#include <mutex>

namespace yorik::motion {
struct ReplyObservation {
    uint16_t type=0, sequence=0;
    std::vector<uint8_t> payload;
    Clock::time_point received_at{};
};
struct AdapterView {
    FeedbackView feedback;
    robomaster_can_controller::TransportDiagnostics transport;
    std::optional<ReplyObservation> last_reply;
    bool running=false, ready=false, enable_requested=false, enable_sent=false;
    bool stop_admitted=false, standstill_after_stop=false;
    std::optional<Clock::time_point> stop_requested_at, stop_sent_at;
    // Protective zero actually sent, local enable gate closed; not physical stop.
    bool stop_dispatched() const {
        return running && ready && stop_admitted && !enable_requested && !enable_sent &&
            stop_requested_at && stop_sent_at && *stop_sent_at>=*stop_requested_at;
    }
};
// Single lifecycle and command owner (future Motion Service). Snapshot is
// thread-safe. Admission is NOT a physical acknowledgement or an SSM grant.
class DjiAdapter {
public:
    explicit DjiAdapter(bool passive_start=false,bool allow_new_origin=true);
    ~DjiAdapter();
    DjiAdapter(const DjiAdapter&)=delete;
    DjiAdapter& operator=(const DjiAdapter&)=delete;
    bool start();
    void close(bool drain_protection=false);
    AdapterView view() const;
    bool requestStop();
    bool requestNeutral();
    bool requestDisable();
    bool requestEnable(std::optional<Clock::time_point> deadline = {});
    bool commandWheels(const CommandRpm& raw, Clock::time_point deadline);
private:
    mutable std::mutex mutex_;
    FeedbackTracker tracker_;
    std::optional<ReplyObservation> reply_;
    std::optional<Clock::time_point> stop_at_;
    const bool passive_start_;
    bool started_=false, enable_requested_=false, stop_admitted_=false;
    robomaster_can_controller::RoboMaster robot_;
};
}

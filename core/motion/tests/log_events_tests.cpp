#include "log_events.hpp"
#include <cassert>
#include <cstdlib>
#include <iostream>

using namespace yorik;
#define CHECK(x) do { if (!(x)) { std::cerr << "FAIL line " << __LINE__ << '\n'; std::exit(1); } } while (false)
struct Sink final : logger::Sink {
    std::array<logger::EventView,32> entries{};
    std::size_t count=0;
    void offer(const logger::EventView& e) noexcept override {
        if(count==entries.size()) std::abort();
        entries[count++]=e;
    }
};
int main() {
    Sink sink;
    motion::MotionEvents events(&sink,true);
    motion::MotionStatus s;
    s.phase=motion::MotionPhase::WaitingFeedback;
    events.observe(s,1);
    CHECK(sink.count==2);
    for(int i=0;i<1000;++i) events.observe(s,2+i);
    CHECK(sink.count==2);
    s.phase=motion::MotionPhase::Fault; s.fault=motion::MotionFault::Feedback;
    events.observe(s,1002);
    CHECK(sink.count==4 && sink.entries[3].code=="MOTION_CONTROL_FAULT");
    CHECK(sink.entries[3].reason=="FEEDBACK" && sink.entries[3].severity==logger::Severity::Critical);
    s.adapter.running=s.adapter.ready=s.adapter.feedback.transport_feedback_ready=true; events.observe(s,1003);
    CHECK(sink.count==5 && sink.entries[4].reason=="READY_FAULT_RETAINED");
    events.observe(s,1004); CHECK(sink.count==5);
    // No invented STOP proof without a corresponding admitted request.
    s.adapter.standstill_after_stop=true; events.observe(s,1005);
    CHECK(sink.count==5);
    const auto first_stop=motion::Clock::time_point(std::chrono::milliseconds(1));
    s.adapter.stop_requested_at=first_stop;
    events.observe(s,1006); CHECK(sink.count==5);
    s.adapter.stop_admitted=true; events.observe(s,1007);
    CHECK(sink.count==6 && sink.entries[5].code=="MOTION_STOP_OBSERVED");
    // Encoder jitter, temporary evidence loss, and repeated snapshots are
    // not new commands. The record's original time is retained.
    for(int i=0;i<1000;++i) {
        s.adapter.standstill_after_stop=false; events.observe(s,1008+2*i);
        s.adapter.standstill_after_stop=true; events.observe(s,1009+2*i);
    }
    CHECK(sink.count==6 && sink.entries[5].observed==1007);
    s.adapter.stop_requested_at.reset(); events.observe(s,3008);
    s.adapter.stop_requested_at=first_stop; events.observe(s,3009);
    CHECK(sink.count==6);
    s.adapter.stop_requested_at=first_stop+std::chrono::milliseconds(1);
    s.adapter.standstill_after_stop=false; events.observe(s,3010);
    CHECK(sink.count==6);
    s.adapter.standstill_after_stop=true; events.observe(s,3011);
    CHECK(sink.count==7 && sink.entries[6].code=="MOTION_STOP_OBSERVED");
    s.adapter.stop_requested_at=first_stop; events.observe(s,3012);
    CHECK(sink.count==7);
    // A genuine new fault, clearance or new stop cannot be hidden by
    // suppressing duplicates of the preceding request.
    s.fault=motion::MotionFault::None; events.observe(s,3013);
    CHECK(sink.count==8 && sink.entries[7].code=="MOTION_FAULT_CLEARED");
    s.fault=motion::MotionFault::Feedback; events.observe(s,3014);
    CHECK(sink.count==9 && sink.entries[8].severity==logger::Severity::Critical);
    s.phase=motion::MotionPhase::Closed; events.observe(s,3015);
    CHECK(sink.count==10 && sink.entries[9].reason=="CLOSED");
    Sink passive;
    motion::MotionEvents observer(&passive,false);
    s.phase=motion::MotionPhase::Fault; s.adapter={};
    observer.observe(s,3016);
    CHECK(passive.count==3 && passive.entries[1].code=="MOTION_TELEMETRY_FAULT");
    CHECK(passive.entries[1].severity==logger::Severity::Warning);
    // Continuous passive outage: repeated attempts, including alternating
    // causes, must not fill the normal outbox. The first occurrence of
    // every distinct fault remains visible.
    logger::Outbox passive_outbox;
    motion::MotionEvents passive_events(&passive_outbox,false);
    motion::MotionStatus outage;
    outage.phase=motion::MotionPhase::Fault;
    outage.fault=motion::MotionFault::Transport;
    passive_events.observe(outage,1);
    for(int i=0;i<1000;++i) {
        outage.phase=motion::MotionPhase::WaitingFeedback;
        passive_events.observe(outage,2+2*i);
        outage.phase=motion::MotionPhase::Fault;
        outage.fault=i%2 ? motion::MotionFault::Transport : motion::MotionFault::Feedback;
        passive_events.observe(outage,3+2*i);
    }
    CHECK(passive_outbox.counts(false).accepted==4 &&
          passive_outbox.counts(false).dropped==0);
    // Actual fresh feedback and fault clearance are still separate events.
    outage.phase=motion::MotionPhase::Stopping;
    outage.adapter.running=outage.adapter.ready=outage.adapter.feedback.transport_feedback_ready=true;
    passive_events.observe(outage,2002);
    outage.phase=motion::MotionPhase::Idle;
    outage.fault=motion::MotionFault::None;
    passive_events.observe(outage,2003);
    CHECK(passive_outbox.counts(false).accepted==8);
    outage.phase=motion::MotionPhase::Fault;
    outage.adapter={};
    outage.fault=motion::MotionFault::Transport;
    passive_events.observe(outage,2004);
    CHECK(passive_outbox.counts(false).accepted==11);
    logger::Event pe;
    unsigned transport_faults=0,feedback_faults=0,feedback_ready=0,cleared=0;
    while(passive_outbox.take(false,pe)) {
        if(pe.code.view()=="MOTION_TELEMETRY_FAULT") {
            CHECK(pe.severity==logger::Severity::Warning);
            if(pe.reason.view()=="TRANSPORT") ++transport_faults;
            if(pe.reason.view()=="FEEDBACK") ++feedback_faults;
        }
        if(pe.code.view()=="MOTION_FEEDBACK" && pe.reason.view()=="READY_FAULT_RETAINED") ++feedback_ready;
        if(pe.code.view()=="MOTION_FAULT_CLEARED") ++cleared;
    }
    CHECK(transport_faults==2 && feedback_faults==1 && feedback_ready==1 && cleared==1);
    CHECK(passive_outbox.counts(true).accepted==0 && passive_outbox.counts(false).invalid==0);
    motion::MotionEvents disabled(nullptr,true);
    disabled.observe(s,3017);
    logger::Outbox outbox;
    motion::MotionEvents durable(&outbox,true);
    motion::MotionStatus t;
    t.phase=motion::MotionPhase::Idle;
    t.adapter.running=t.adapter.ready=t.adapter.stop_admitted=true;
    t.adapter.stop_requested_at=first_stop;
    t.adapter.standstill_after_stop=true;
    durable.observe(t,1);
    for(int i=0;i<1000;++i) {
        t.adapter.standstill_after_stop=false; durable.observe(t,2+2*i);
        t.adapter.standstill_after_stop=true; durable.observe(t,3+2*i);
    }
    t.fault=motion::MotionFault::Transport; t.phase=motion::MotionPhase::Fault;
    durable.observe(t,2002);
    CHECK(outbox.counts(false).accepted==4 && outbox.counts(false).dropped==0);
    CHECK(outbox.counts(true).accepted==1 && outbox.counts(true).dropped==0);
    logger::Event e;
    CHECK(outbox.take(true,e) && e.code.view()=="MOTION_CONTROL_FAULT" &&
          e.reason.view()=="TRANSPORT" && e.observed==2002);
    CHECK(!outbox.take(true,e));
    unsigned stops=0;
    while(outbox.take(false,e)) if(e.code.view()=="MOTION_STOP_OBSERVED") {
        CHECK(e.observed==1); ++stops;
    }
    CHECK(stops==1 && outbox.counts(false).invalid==0 && outbox.counts(true).invalid==0);
    Sink expiry;
    motion::MotionEvents expiry_events(&expiry,true);
    motion::MotionStatus u;
    u.phase=motion::MotionPhase::Armed;
    u.adapter.running=u.adapter.ready=u.adapter.feedback.transport_feedback_ready=true;
    expiry_events.observe(u,1);
    u.phase=motion::MotionPhase::Stopping;u.input_expiries=1;
    expiry_events.observe(u,2);
    CHECK(expiry.count==4 && expiry.entries[3].code=="MOTION_INPUT_EXPIRED" &&
          expiry.entries[3].severity==logger::Severity::Warning);
    expiry_events.observe(u,3);CHECK(expiry.count==4);
    u.adapter.stop_admitted=true;u.adapter.stop_requested_at=first_stop;
    u.adapter.stop_sent_at=first_stop;u.phase=motion::MotionPhase::Idle;
    expiry_events.observe(u,4);
    CHECK(expiry.count==6 && expiry.entries[5].code=="MOTION_INPUT_RECOVERED" &&
          expiry.entries[5].severity==logger::Severity::Notice);
    expiry_events.observe(u,5);CHECK(expiry.count==6);
    std::cout << "MOTION_LOG_EVENTS_PASS\n";
}

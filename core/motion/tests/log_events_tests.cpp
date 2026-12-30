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
    s.adapter.running=s.adapter.ready=true; events.observe(s,1003);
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
    std::cout << "MOTION_LOG_EVENTS_PASS\n";
}

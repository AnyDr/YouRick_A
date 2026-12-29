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
    s.adapter.standstill_after_stop=true; events.observe(s,1005);
    CHECK(sink.count==6 && sink.entries[5].code=="MOTION_STOP_OBSERVED");
    s.phase=motion::MotionPhase::Closed; events.observe(s,1006);
    CHECK(sink.count==7 && sink.entries[6].reason=="CLOSED");
    Sink passive;
    motion::MotionEvents observer(&passive,false);
    s.phase=motion::MotionPhase::Fault; s.adapter={};
    observer.observe(s,1007);
    CHECK(passive.count==3 && passive.entries[1].code=="MOTION_TELEMETRY_FAULT");
    CHECK(passive.entries[1].severity==logger::Severity::Warning);
    motion::MotionEvents disabled(nullptr,true);
    disabled.observe(s,1008);
    std::cout << "MOTION_LOG_EVENTS_PASS\n";
}

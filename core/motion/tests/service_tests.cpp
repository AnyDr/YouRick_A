#include "motion_service.hpp"
#include "motion_executor.hpp"
#include <iostream>
#include <cstdlib>
using namespace yorik::motion;
using namespace std::chrono_literals;
#define CHECK(...) do { if (!(__VA_ARGS__)) { std::cerr << "FAIL line " << __LINE__ << ": " << #__VA_ARGS__ << '\n'; std::exit(1); } } while(false)
class TestPort : public MotionPort {
public:
    AdapterView v;
    bool admission=true;
    unsigned stops=0,drives=0,enables=0,closes=0;
    Clock::time_point deadline{}, enable_deadline{};
    CommandRpm raw{};
    bool start() override { v.running=true; return true; }
    void close() override { v.running=false; ++closes; }
    AdapterView view() const override { return v; }
    bool requestStop() override { ++stops; v.enable_sent=v.enable_requested=false; v.standstill_after_stop=false; return admission; }
    bool requestEnable(Clock::time_point d) override { enable_deadline=d; ++enables; v.enable_requested=true; return admission; }
    bool requestDisable() override { v.enable_sent=v.enable_requested=false; return admission; }
    bool commandWheels(const CommandRpm& r,Clock::time_point d) override { ++drives; raw=r; deadline=d; return admission; }
};
int main() {
    auto t=Clock::time_point{}+1s;
    auto p=std::make_unique<TestPort>(); auto* port=p.get();
    MotionService s(std::move(p));
    CHECK(s.start(t));
    CHECK(!s.arm(t,true));
    s.tick(t,false); CHECK(port->stops==0);
    port->v.ready=true; s.tick(t+20ms,false);
    CHECK(s.status().phase==MotionPhase::Stopping && port->stops==1);
    CHECK(!s.arm(t+30ms,true));
    port->v.standstill_after_stop=true;
    s.tick(t+300ms,false); CHECK(s.status().phase==MotionPhase::Idle);
    CHECK(!s.arm(t+310ms,false));
    CHECK(s.arm(t+310ms,true));
    MotionRequest r{1,t+380ms,{0.2,0,0},{1,1,950}};
    CHECK(!s.submit(r,t+320ms,true)); // not sent yet; sequence consumed
    port->v.enable_sent=true; s.tick(t+330ms,true);
    CHECK(s.status().phase==MotionPhase::Armed);
    CHECK(!s.submit(r,t+340ms,true)); // no replay
    r.sequence=2; CHECK(s.submit(r,t+340ms,true));
    CHECK(port->deadline==r.deadline && port->drives==1);
    s.tick(t+350ms,false); CHECK(s.status().phase==MotionPhase::Stopping);
    port->v.standstill_after_stop=true; s.tick(t+600ms,true);
    CHECK(s.status().phase==MotionPhase::Idle && port->drives==1);
    CHECK(!s.submit(r,t+600ms,true));
    CHECK(s.arm(t+610ms,true)); port->v.enable_sent=true; s.tick(t+620ms,true);
    r.sequence=3; r.deadline=t+670ms;
    CHECK(s.submit(r,t+620ms,true));
    s.tick(t+670ms,true); CHECK(s.status().phase==MotionPhase::Fault);
    CHECK(s.status().fault==MotionFault::Deadline);
    CHECK(!s.arm(t+680ms,true));
    r.sequence=4; r.deadline=t+710ms; CHECK(!s.submit(r,t+680ms,true));
    CHECK(port->drives==2);
    auto p2=std::make_unique<TestPort>(); auto* port2=p2.get();
    MotionService s2(std::move(p2)); CHECK(s2.start(t));
    port2->v.ready=true; s2.tick(t+20ms,false);
    s2.tick(t+2020ms,false);
    CHECK(s2.status().fault==MotionFault::StopTimeout);
    auto p3=std::make_unique<TestPort>(); auto* port3=p3.get();
    MotionService s3(std::move(p3)); CHECK(s3.start(t));
    port3->v.ready=true; s3.tick(t+20ms,false);
    port3->v.standstill_after_stop=true; s3.tick(t+300ms,false);
    CHECK(s3.arm(t+310ms,true)); port3->v.enable_sent=true; s3.tick(t+320ms,true);
    MotionRequest low{1,t+380ms,{0.001,0,0},{1,1,950}};
    CHECK(!s3.submit(low,t+330ms,true) && port3->drives==0 && s3.status().phase==MotionPhase::Stopping);
    port3->v.ready=false; s3.tick(t+350ms,true);
    CHECK(s3.status().fault==MotionFault::Feedback);
    auto p4=std::make_unique<TestPort>(); auto* port4=p4.get();
    MotionService s4(std::move(p4)); MotionExecutor executor(s4);
    CHECK(s4.start(t)); port4->v.ready=true; executor.tick(t+20ms);
    port4->v.standstill_after_stop=true; executor.tick(t+300ms);
    CHECK(executor.arm(1,1,t+300ms,t+300ms)==ExecutorResult::Invalid);
    CHECK(executor.arm(2,1,t+380ms,t+310ms)==ExecutorResult::Stale);
    CHECK(executor.arm(3,2,t+370ms,t+310ms)==ExecutorResult::Accepted);
    CHECK(port4->enable_deadline==t+370ms);
    port4->v.enable_sent=true; executor.tick(t+320ms);
    MotionRequest e{1,t+380ms,{0.2,0,0},{1,1,950}};
    CHECK(executor.setpoint(4,1,e,t+320ms)==ExecutorResult::Denied);
    CHECK(executor.setpoint(5,2,e,t+320ms)==ExecutorResult::Accepted);
    CHECK(port4->deadline==t+380ms && port4->drives==1);
    CHECK(executor.setpoint(5,2,e,t+330ms)==ExecutorResult::Stale);
    CHECK(executor.stop(6,t+340ms)==ExecutorResult::Accepted);
    CHECK(executor.setpoint(7,2,e,t+350ms)==ExecutorResult::Denied);
    port4->v.standstill_after_stop=true; executor.tick(t+600ms);
    CHECK(executor.arm(8,3,t+680ms,t+610ms)==ExecutorResult::Accepted);
    port4->v.enable_sent=true; executor.tick(t+620ms);
    e.sequence=2; e.deadline=t+670ms;
    CHECK(executor.setpoint(9,3,e,t+620ms)==ExecutorResult::Accepted);
    executor.tick(t+670ms);
    CHECK(executor.status().phase==MotionPhase::Fault);
    CHECK(executor.status().fault==MotionFault::Deadline);
    CHECK(executor.arm(10,4,t+720ms,t+680ms)==ExecutorResult::Denied);
    std::cout << "Executor sequence/gesture fences, original Enable and setpoint deadlines, STOP and latched expiry: PASS\n";
    std::cout << "Motion service boot/enable, replay, permission loss, expiry, low-speed rejection, stop timeout and latched fault: PASS\n";
}

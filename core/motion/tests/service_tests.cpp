#include "motion_service.hpp"
#include "motion_executor.hpp"
#include "telemetry.hpp"
#include <iostream>
#include <cstdlib>
using namespace yorik::motion;
using namespace std::chrono_literals;
#define CHECK(...) do { if (!(__VA_ARGS__)) { std::cerr << "FAIL line " << __LINE__ << ": " << #__VA_ARGS__ << '\n'; std::exit(1); } } while(false)
class TestPort : public MotionPort {
public:
    AdapterView v;
    bool admission=true,start_ok=true;
    unsigned stops=0,drives=0,enables=0,closes=0,starts=0;
    Clock::time_point deadline{}, enable_deadline{};
    CommandRpm raw{};
    bool start() override { ++starts; v.running=start_ok; return start_ok; }
    void close() override { v=AdapterView{}; ++closes; }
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
    MotionRequest low{1,t+420ms,{0.001,0,0},{1,1,950}};
    CHECK(s3.submit(low,t+330ms,true) && port3->drives==1 &&
          port3->raw==CommandRpm{} && port3->deadline==low.deadline &&
          s3.status().phase==MotionPhase::Armed);
    low.sequence=2; low.target={0.2,0,0}; low.deadline=t+470ms;
    CHECK(s3.submit(low,t+390ms,true) && port3->drives==2 &&
          port3->raw==CommandRpm{18,-18,-18,18} && s3.status().phase==MotionPhase::Armed);
    low.sequence=3; low.target={0.001,0,0};
    CHECK(s3.submit(low,t+450ms,true) && port3->raw==CommandRpm{} &&
          s3.status().phase==MotionPhase::Armed);
    low.sequence=4; low.target={};
    CHECK(s3.submit(low,t+460ms,true) && port3->drives==3 &&
          s3.status().phase==MotionPhase::Stopping);
    port3->v.ready=false; s3.tick(t+470ms,true);
    CHECK(s3.status().fault==MotionFault::Feedback);
    auto pr=std::make_unique<TestPort>(); auto* ramp_port=pr.get();
    MotionService ramp(std::move(pr)); CHECK(ramp.start(t));
    ramp_port->v.ready=true; ramp.tick(t+20ms,false);
    ramp_port->v.standstill_after_stop=true; ramp.tick(t+300ms,false);
    CHECK(ramp.arm(t+310ms,true)); ramp_port->v.enable_sent=true; ramp.tick(t+320ms,true);
    MotionRequest high{1,t+410ms,{4,0,0},{4,1,950}};
    CHECK(ramp.submit(high,t+380ms,true) && ramp_port->raw==CommandRpm{18,-18,-18,18});
    high.sequence=2; high.deadline=t+450ms; high.limits.translation_mps=2;
    CHECK(!ramp.submit(high,t+400ms,true) && ramp.status().phase==MotionPhase::Stopping);
    CHECK(ramp_port->drives==1 && ramp_port->stops==2 && !ramp.status().admitted_target);
    ramp_port->v.standstill_after_stop=true; ramp.tick(t+700ms,false);
    CHECK(ramp.arm(t+710ms,true)); ramp_port->v.enable_sent=true; ramp.tick(t+720ms,true);
    high.sequence=3; high.deadline=t+800ms;
    CHECK(ramp.submit(high,t+740ms,true) && ramp_port->raw==CommandRpm{});
    ramp.stop(t+741ms);
    CHECK(ramp.status().phase==MotionPhase::Stopping && ramp_port->stops==3);
    std::cout << "Motion service command slew reset, limit fence and immediate STOP: PASS\n";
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
    // A healthy transport is retained after a deadline fault and admitted STOP.
    s4.tick(t+10s,false);
    CHECK(port4->starts==1 && s4.status().phase==MotionPhase::Fault);
    // Loss after an actuation fault: retire stale measurements, preserve
    // the original fault reason and sequence fences even on fresh feedback.
    port4->v.ready=false; port4->v.running=false;
    executor.tick(t+10020ms);
    CHECK(port4->closes==1 && !executor.status().adapter.running);
    executor.tick(t+12019ms); CHECK(port4->starts==1);
    executor.tick(t+12020ms); CHECK(port4->starts==2);
    CHECK(executor.status().phase==MotionPhase::Fault);
    auto stops_before=port4->stops;
    executor.tick(t+12100ms); CHECK(port4->stops==stops_before);
    port4->v.ready=true; executor.tick(t+12120ms);
    CHECK(port4->stops==stops_before+1);
    port4->v.standstill_after_stop=true;
    port4->v.feedback.battery_fresh=true;
    port4->v.feedback.battery_measured_at=t+12140ms;
    auto& b=port4->v.feedback.latest.battery;
    b.has_data=true; b.percent=69; b.adc_value=11684;
    executor.tick(t+12140ms);
    const auto restored=project_telemetry(executor.status(),t+12140ms);
    CHECK(restored.battery && restored.battery->value.soc_percent==69);
    CHECK(executor.status().phase==MotionPhase::Fault &&
          executor.status().fault==MotionFault::Deadline && !executor.status().admitted_target);
    CHECK(executor.arm(11,3,t+12220ms,t+12150ms)==ExecutorResult::Stale);
    CHECK(executor.arm(12,5,t+12220ms,t+12150ms)==ExecutorResult::Denied);
    e.sequence=3; e.deadline=t+12220ms;
    CHECK(executor.setpoint(13,3,e,t+12150ms)==ExecutorResult::Denied);
    CHECK(port4->enables==2 && port4->drives==2);
    // Cold start with DJI unpowered, followed by another missing-feedback
    // retry: the owner stays alive, publishes unavailable, cannot arm.
    auto pc=std::make_unique<TestPort>(); auto* cold=pc.get();
    MotionService cs(std::move(pc)); MotionExecutor ce(cs);
    cold->start_ok=false;
    CHECK(cs.start(t) && cs.status().fault==MotionFault::Transport && cold->closes==1);
    ce.tick(t+1999ms); CHECK(cold->starts==1);
    ce.tick(t+2s); CHECK(cold->starts==2 && cold->closes==2);
    cold->start_ok=true; ce.tick(t+4s); CHECK(cold->starts==3);
    ce.tick(t+9s); CHECK(cold->closes==3);
    ce.tick(t+11s); CHECK(cold->starts==4);
    cold->v.ready=true; ce.tick(t+11020ms);
    CHECK(cold->stops==1 && cs.status().phase==MotionPhase::Fault);
    CHECK(ce.arm(1,1,t+11100ms,t+11040ms)==ExecutorResult::Denied);
    CHECK(cold->enables==0 && cold->drives==0);
    // Stale feedback on a still-running transport is also recoverable, but
    // retain the protective STOP transport through its bounded grace period.
    cold->v.ready=false; ce.tick(t+13039ms);
    CHECK(cold->closes==3);
    ce.tick(t+13040ms); CHECK(cold->closes==4);
    ce.tick(t+15040ms); CHECK(cold->starts==5);
    cold->v.ready=true; ce.tick(t+15060ms);
    CHECK(cold->stops==2 && cs.status().fault==MotionFault::Transport);
    cs.close(); ce.tick(t+20s);
    CHECK(cold->starts==5 && cs.status().phase==MotionPhase::Closed);
    std::cout << "Control fault telemetry recovery, cold-start retry and persistent actuation latch: PASS\n";
    auto p5=std::make_unique<TestPort>(); auto* port5=p5.get();
    MotionService telemetry(std::move(p5),MotionMode::TelemetryOnly);
    MotionExecutor telemetry_executor(telemetry);
    port5->start_ok=false;
    CHECK(telemetry.start(t) && telemetry.status().phase==MotionPhase::Fault);
    CHECK(port5->starts==1 && port5->closes==1);
    telemetry_executor.tick(t+1999ms); CHECK(port5->starts==1);
    telemetry_executor.tick(t+2s); CHECK(port5->starts==2 && port5->closes==2);
    port5->start_ok=true;
    telemetry_executor.tick(t+4s); CHECK(port5->starts==3 && telemetry.status().phase==MotionPhase::WaitingFeedback);
    // STOP before boot subscription cannot flush the initialization queue.
    CHECK(telemetry_executor.stop(1,t+4100ms)==ExecutorResult::Accepted && port5->stops==0);
    telemetry_executor.tick(t+9s); CHECK(telemetry.status().fault==MotionFault::Feedback && port5->closes==3);
    telemetry_executor.tick(t+11s); CHECK(port5->starts==4);
    port5->v.ready=true; telemetry_executor.tick(t+11020ms);
    CHECK(telemetry.status().phase==MotionPhase::Stopping && port5->stops==1);
    port5->v.standstill_after_stop=true; telemetry_executor.tick(t+11300ms);
    CHECK(telemetry.status().phase==MotionPhase::Idle && telemetry.status().fault==MotionFault::None);
    CHECK(telemetry_executor.arm(2,1,t+11380ms,t+11310ms)==ExecutorResult::Denied);
    CHECK(!telemetry.arm(t+11310ms,true));
    port5->v.feedback.battery_fresh=true;
    port5->v.running=false; telemetry_executor.tick(t+11320ms);
    CHECK(telemetry.status().fault==MotionFault::Transport && !telemetry.status().adapter.feedback.battery_fresh);
    telemetry_executor.tick(t+13319ms); CHECK(port5->starts==4);
    telemetry_executor.tick(t+13320ms); CHECK(port5->starts==5);
    port5->v.ready=true; telemetry_executor.tick(t+13340ms);
    CHECK(telemetry.status().phase==MotionPhase::Stopping && !telemetry.status().adapter.standstill_after_stop);
    port5->v.standstill_after_stop=true; telemetry_executor.tick(t+13620ms);
    CHECK(telemetry.status().phase==MotionPhase::Idle && !telemetry.status().admitted_target);
    CHECK(telemetry_executor.arm(3,1,t+13700ms,t+13630ms)==ExecutorResult::Stale);
    CHECK(telemetry_executor.arm(4,2,t+13700ms,t+13630ms)==ExecutorResult::Denied);
    CHECK(telemetry_executor.setpoint(5,2,e,t+13630ms)==ExecutorResult::Denied);
    CHECK(port5->enables==0 && port5->drives==0);
    telemetry.close(); telemetry_executor.tick(t+20s);
    CHECK(port5->starts==5 && telemetry.status().phase==MotionPhase::Closed);
    std::cout << "Telemetry-only startup/loss retry, fresh STOP, immutable no-actuation and shutdown: PASS\n";
    std::cout << "Executor sequence/gesture fences, original Enable and setpoint deadlines, STOP and latched expiry: PASS\n";
    std::cout << "Motion service boot/enable, replay, permission loss, expiry, low-speed zero/continuation, stop timeout and latched fault: PASS\n";
}

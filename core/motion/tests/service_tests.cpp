#include "motion_service.hpp"
#include "motion_executor.hpp"
#include "telemetry.hpp"
#include <iostream>
#include <cstdlib>
#include <sstream>
using namespace yorik::motion;
using namespace std::chrono_literals;
#define CHECK(...) do { if (!(__VA_ARGS__)) { std::cerr << "FAIL line " << __LINE__ << ": " << #__VA_ARGS__ << '\n'; std::exit(1); } } while(false)
class TestPort : public MotionPort {
public:
    AdapterView v;
    bool admission=true,start_ok=true,expire_on_drive=false;
    unsigned stops=0,neutrals=0,drives=0,enables=0,closes=0,starts=0;
    Clock::time_point deadline{}, enable_deadline{};
    CommandRpm raw{};
    bool start() override { ++starts; v.running=start_ok; return start_ok; }
    void close() override { v=AdapterView{}; ++closes; }
    AdapterView view() const override { return v; }
    bool requestStop() override { ++stops; v.enable_sent=v.enable_requested=false; v.standstill_after_stop=false; v.stop_admitted=admission; v.stop_requested_at=Clock::now(); v.stop_sent_at.reset(); return admission; }
    void complete_stop(bool physical=true) { v.stop_sent_at=v.stop_requested_at; v.standstill_after_stop=physical; }
    bool requestNeutral() override { ++neutrals; raw={}; v.standstill_after_stop=false; return admission; }
    bool requestEnable(Clock::time_point d) override { enable_deadline=d; ++enables; v.enable_requested=true; v.stop_admitted=false; v.stop_sent_at.reset(); return admission; }
    bool requestDisable() override { v.enable_sent=v.enable_requested=false; return admission; }
    bool commandWheels(const CommandRpm& r,Clock::time_point d) override {
        if (expire_on_drive) { ++v.transport.tx_expired; v.enable_sent=false; return false; }
        ++drives; raw=r; deadline=d; return admission;
    }
};
// Execute actual owner retry paths without CAN; assert retry timing and
// diagnostic totals independently. A real fault remains latched in CONTROL.
static void retry_reporting(MotionMode mode) {
    const auto t=Clock::time_point{}+1s;
    std::ostringstream diagnostics;
    auto* previous=std::clog.rdbuf(diagnostics.rdbuf());
    auto p=std::make_unique<TestPort>(); auto* port=p.get();
    MotionService service(std::move(p),mode);
    port->start_ok=false;
    CHECK(service.start(t));
    for(int i=1;i<=31;++i) {
        service.tick(t+2s*i-1ms,false);
        CHECK(port->starts==static_cast<unsigned>(i));
        service.tick(t+2s*i,false);
        CHECK(port->starts==static_cast<unsigned>(i+1));
    }
    port->start_ok=true;
    service.tick(t+64s,false);
    service.tick(t+69s,false); // actual feedback timeout, not a tick count
    CHECK(port->starts==33 && port->closes==33);
    service.tick(t+71s,false);
    port->v.ready=true;
    service.tick(t+71020ms,false);
    port->complete_stop();
    service.tick(t+71300ms,false);
    CHECK(port->starts==34 && port->enables==0 && port->drives==0);
    if(mode==MotionMode::Latched)
        CHECK(service.status().phase==MotionPhase::Fault && service.status().fault==MotionFault::Transport);
    else CHECK(service.status().phase==MotionPhase::Idle && service.status().fault==MotionFault::None);
    // A second outage is independently counted, and shutdown flushes totals.
    port->v.running=false;
    service.tick(t+72s,false);
    port->start_ok=false;
    service.tick(t+74s,false);
    CHECK(port->starts==35);
    service.close();
    std::clog.rdbuf(previous);
    const auto log=diagnostics.str();
    auto count=[&](const std::string& token) {
        unsigned n=0;
        for(auto pos=log.find(token);pos!=std::string::npos;pos=log.find(token,pos+token.size())) ++n;
        return n;
    };
    CHECK(count("MOTION_TELEMETRY_RETRIES outcome=PENDING ")==3);
    CHECK(count("outcome=PENDING failures=1 transport=1 feedback=0")==2);
    CHECK(count("outcome=PENDING failures=31 transport=31 feedback=0")==1);
    const std::string recovery=mode==MotionMode::Latched ? "FEEDBACK_RESTORED_FAULT_RETAINED" : "STOP_OBSERVED";
    CHECK(count("outcome="+recovery+" failures=32 transport=31 feedback=1")==1);
    CHECK(count("outcome=CLOSED failures=1 transport=1 feedback=0")==1);
    CHECK(count("MOTION_TELEMETRY_RETRY_STARTED")==0 && count("MOTION_TELEMETRY_RETRY_FAILED")==0);
}
int main() {
    retry_reporting(MotionMode::TelemetryOnly);
    retry_reporting(MotionMode::Latched);
    std::cout << "Motion retry cadence, bounded summaries, exact counts, recovery and shutdown: PASS\n";
    auto t=Clock::time_point{}+1s;
    auto p=std::make_unique<TestPort>(); auto* port=p.get();
    MotionService s(std::move(p));
    CHECK(s.start(t));
    CHECK(!s.arm(t,true));
    s.tick(t,false); CHECK(port->stops==0);
    port->v.ready=true; s.tick(t+20ms,false);
    CHECK(s.status().phase==MotionPhase::Stopping && port->stops==1);
    CHECK(!s.arm(t+30ms,true));
    port->complete_stop(false);
    s.tick(t+300ms,false); CHECK(s.status().phase==MotionPhase::Idle && !s.status().adapter.standstill_after_stop);
    CHECK(!s.arm(t+310ms,false));
    CHECK(s.arm(t+310ms,true));
    MotionRequest r{1,t+380ms,{0.2,0,0},{1,1,950}};
    CHECK(!s.submit(r,t+320ms,true)); // not sent yet; sequence consumed
    port->v.enable_sent=true; s.tick(t+330ms,true);
    CHECK(s.status().phase==MotionPhase::Armed);
    CHECK(!s.submit(r,t+340ms,true)); // no replay
    r.sequence=2; port->v.feedback={}; CHECK(s.submit(r,t+340ms,true));
    CHECK(s.status().phase==MotionPhase::Armed && s.status().fault==MotionFault::None);
    CHECK(port->deadline==r.deadline && port->drives==1);
    s.tick(t+350ms,false); CHECK(s.status().phase==MotionPhase::Stopping);
    port->complete_stop(); s.tick(t+600ms,true);
    CHECK(s.status().phase==MotionPhase::Idle && port->drives==1);
    CHECK(!s.submit(r,t+600ms,true));
    CHECK(s.arm(t+610ms,true)); port->v.enable_sent=true; s.tick(t+620ms,true);
    r.sequence=3; r.deadline=t+670ms;
    CHECK(s.submit(r,t+620ms,true));
    s.tick(t+670ms,true); CHECK(s.status().phase==MotionPhase::Stopping);
    CHECK(s.status().fault==MotionFault::None);
    CHECK(!s.arm(t+680ms,true));
    r.sequence=4; r.deadline=t+710ms; CHECK(!s.submit(r,t+680ms,true));
    CHECK(port->drives==2);
    port->complete_stop(); s.tick(t+950ms,false);
    CHECK(s.status().phase==MotionPhase::Idle && !s.status().admitted_target);
    CHECK(!s.submit(r,t+950ms,true)); // the old request remains spent
    auto p2=std::make_unique<TestPort>(); auto* port2=p2.get();
    MotionService s2(std::move(p2)); CHECK(s2.start(t));
    port2->v.ready=true; s2.tick(t+20ms,false);
    s2.tick(t+2020ms,false);
    CHECK(s2.status().fault==MotionFault::StopTimeout);
    auto p3=std::make_unique<TestPort>(); auto* port3=p3.get();
    MotionService s3(std::move(p3)); CHECK(s3.start(t));
    port3->v.ready=true; s3.tick(t+20ms,false);
    port3->complete_stop(); s3.tick(t+300ms,false);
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
    ramp_port->complete_stop(); ramp.tick(t+300ms,false);
    CHECK(ramp.arm(t+310ms,true)); ramp_port->v.enable_sent=true; ramp.tick(t+320ms,true);
    MotionRequest high{1,t+410ms,{4,0,0},{4,1,950}};
    CHECK(ramp.submit(high,t+380ms,true) && ramp_port->raw==CommandRpm{18,-18,-18,18});
    high.sequence=2; high.deadline=t+450ms; high.limits.translation_mps=2;
    CHECK(!ramp.submit(high,t+400ms,true) && ramp.status().phase==MotionPhase::Stopping);
    CHECK(ramp_port->drives==1 && ramp_port->stops==2 && !ramp.status().admitted_target);
    ramp_port->complete_stop(); ramp.tick(t+700ms,false);
    CHECK(ramp.arm(t+710ms,true)); ramp_port->v.enable_sent=true; ramp.tick(t+720ms,true);
    high.sequence=3; high.deadline=t+800ms;
    CHECK(ramp.submit(high,t+740ms,true) && ramp_port->raw==CommandRpm{});
    ramp.stop(t+741ms);
    CHECK(ramp.status().phase==MotionPhase::Stopping && ramp_port->stops==3);
    std::cout << "Motion service command slew reset, limit fence and immediate STOP: PASS\n";
    auto p4=std::make_unique<TestPort>(); auto* port4=p4.get();
    MotionService s4(std::move(p4)); MotionExecutor executor(s4);
    CHECK(s4.start(t)); port4->v.ready=true; executor.tick(t+20ms);
    port4->complete_stop(); executor.tick(t+300ms);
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
    port4->complete_stop(); executor.tick(t+600ms);
    CHECK(executor.arm(8,3,t+680ms,t+610ms)==ExecutorResult::Accepted);
    port4->v.enable_sent=true; executor.tick(t+620ms);
    e.sequence=2; e.deadline=t+670ms;
    CHECK(executor.setpoint(9,3,e,t+620ms)==ExecutorResult::Accepted);
    port4->v.ready=false; executor.tick(t+660ms);
    CHECK(executor.status().phase==MotionPhase::Fault);
    CHECK(executor.status().fault==MotionFault::Feedback && !executor.status().fault_rearm_ready);
    CHECK(executor.arm(10,4,t+720ms,t+680ms)==ExecutorResult::Denied);
    CHECK(executor.reset_fault(11,t+740ms,t+690ms)==ExecutorResult::Denied);
    // A recovered feedback stream alone cannot revive the gesture.
    port4->v.ready=true; s4.tick(t+10s,false);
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
    port4->complete_stop(false);
    port4->v.feedback.battery_fresh=true;
    port4->v.feedback.battery_measured_at=t+12140ms;
    auto& b=port4->v.feedback.latest.battery;
    b.has_data=true; b.percent=69; b.adc_value=11684;
    executor.tick(t+12140ms);
    const auto restored=project_telemetry(executor.status(),t+12140ms);
    CHECK(restored.battery && restored.battery->value.soc_percent==69);
    CHECK(executor.status().phase==MotionPhase::Fault &&
          executor.status().fault==MotionFault::Feedback && !executor.status().admitted_target &&
          executor.status().fault_rearm_ready);
    CHECK(executor.arm(12,3,t+12220ms,t+12150ms)==ExecutorResult::Stale);
    e.sequence=3; e.deadline=t+12220ms;
    CHECK(executor.setpoint(13,3,e,t+12150ms)==ExecutorResult::Denied);
    CHECK(port4->enables==2 && port4->drives==2);
    CHECK(executor.arm(14,5,t+12220ms,t+12150ms)==ExecutorResult::Denied);
    CHECK(executor.reset_fault(15,t+12150ms,t+12150ms)==ExecutorResult::Invalid);
    CHECK(executor.reset_fault(16,t+12220ms,t+12150ms)==ExecutorResult::Accepted);
    CHECK(executor.status().phase==MotionPhase::Idle && executor.status().fault==MotionFault::None);
    CHECK(port4->enables==2 && port4->drives==2 && !port4->v.enable_requested);
    CHECK(executor.reset_fault(16,t+12220ms,t+12150ms)==ExecutorResult::Stale);
    CHECK(executor.reset_fault(17,t+12220ms,t+12150ms)==ExecutorResult::Denied);
    CHECK(executor.arm(18,5,t+12220ms,t+12150ms)==ExecutorResult::Stale);
    CHECK(executor.arm(19,6,t+12220ms,t+12150ms)==ExecutorResult::Accepted);
    CHECK(port4->enables==3 && port4->drives==2 && s4.status().phase==MotionPhase::Enabling && !s4.status().fault_rearm_ready);
    CHECK(executor.reset_fault(20,t+12220ms,t+12151ms)==ExecutorResult::Denied);
    executor.stop(21,t+12151ms);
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
    CHECK(cold->stops==1 && cs.status().phase==MotionPhase::Fault && !cs.status().fault_rearm_ready);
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
    cold->complete_stop(); ce.tick(t+15350ms);
    CHECK(cs.status().phase==MotionPhase::Fault && cold->enables==0 && cs.status().fault_rearm_ready);
    CHECK(ce.arm(2,2,t+15400ms,t+15350ms)==ExecutorResult::Denied);
    CHECK(ce.reset_fault(3,t+15400ms,t+15350ms)==ExecutorResult::Accepted);
    CHECK(cold->enables==0 && cold->drives==0 && cs.status().phase==MotionPhase::Idle);
    CHECK(ce.arm(4,3,t+15400ms,t+15350ms)==ExecutorResult::Accepted);
    CHECK(cold->enables==1 && cold->drives==0);
    cs.close(); ce.tick(t+20s);
    CHECK(cold->starts==5 && cs.status().phase==MotionPhase::Closed);
    std::cout << "Control fault telemetry recovery, cold-start retry and explicit-only fault reconciliation: PASS\n";
    // 30 deliberate gestures, each ending in a priority Neutral. No fresh
    // standstill indication and no new hardware enable between them.
    auto pn=std::make_unique<TestPort>(); auto* n=pn.get();
    MotionService ns(std::move(pn)); MotionExecutor ne(ns);
    CHECK(ns.start(t)); n->v.ready=true; ne.tick(t+20ms);
    n->complete_stop(); ne.tick(t+300ms);
    auto now=t+310ms; uint64_t control=1,dispatch=0;
    CHECK(ne.arm(control++,1,now+90ms,now)==ExecutorResult::Accepted);
    n->v.enable_sent=true; now+=10ms; ne.tick(now);
    for (uint64_t gesture=1;gesture<=30;++gesture) {
        MotionRequest vector{++dispatch,now+90ms,{0.2,0,0},{1,1,950}};
        CHECK(ne.setpoint(control++,gesture,vector,now)==ExecutorResult::Accepted);
        now+=60ms;
        vector.sequence=++dispatch; vector.deadline=now+90ms;
        CHECK(ne.setpoint(control++,gesture,vector,now)==ExecutorResult::Accepted);
        CHECK(n->raw!=CommandRpm{});
        CHECK(ne.neutral(control++,gesture,++dispatch,now+1ms)==ExecutorResult::Accepted);
        CHECK(ne.status().phase==MotionPhase::Idle && ne.status().fault==MotionFault::None &&
              !ne.status().admitted_target && n->v.enable_sent && !n->v.standstill_after_stop &&
              n->raw==CommandRpm{});
        CHECK(ne.setpoint(control++,gesture,vector,now+2ms)==ExecutorResult::Denied);
        CHECK(ne.neutral(control++,gesture,dispatch,now+2ms)==ExecutorResult::Stale);
        now+=3ms;
    }
    CHECK(n->enables==1 && n->neutrals==30 && n->stops==1 && n->drives==60);
    MotionRequest resumed{++dispatch,now+90ms,{0.4,0,0},{1,1,950}};
    CHECK(ne.setpoint(control++,31,resumed,now)==ExecutorResult::Accepted);
    // Even a subsequently numbered release of the older gesture is harmless.
    CHECK(ne.neutral(control++,30,++dispatch,now+1ms)==ExecutorResult::Stale);
    CHECK(ne.status().phase==MotionPhase::Armed && n->neutrals==30);
    ne.disconnect(now+2ms);
    CHECK(ne.status().phase==MotionPhase::Stopping && n->stops==2 && !n->v.enable_sent);
    CHECK(ne.setpoint(control++,31,resumed,now+3ms)==ExecutorResult::Denied);
    std::cout << "30 neutral/re-engage cycles, stale release, real disconnect STOP: PASS\n";
    // A release while Enable is outstanding must cancel it, not leave a
    // later pending Enable after the gesture has been retired.
    auto pe=std::make_unique<TestPort>(); auto* ep=pe.get();
    MotionService es(std::move(pe)); MotionExecutor ee(es);
    CHECK(es.start(t)); ep->v.ready=true; ee.tick(t+20ms);
    ep->complete_stop(); ee.tick(t+300ms);
    CHECK(ee.arm(1,1,t+390ms,t+310ms)==ExecutorResult::Accepted);
    CHECK(ee.neutral(2,1,1,t+311ms)==ExecutorResult::Accepted);
    CHECK(es.status().phase==MotionPhase::Stopping && !ep->v.enable_requested && ep->neutrals==0);
    CHECK(ee.arm(3,2,t+390ms,t+312ms)==ExecutorResult::Denied);
    // The lower TX watchdog can win the race with the owner tick. No replay
    // and no permanent ordinary-expiry latch; fresh stop proof before readiness.
    auto pd=std::make_unique<TestPort>(); auto* dp=pd.get();
    MotionService ds(std::move(pd)); MotionExecutor de(ds);
    CHECK(ds.start(t)); dp->v.ready=true; de.tick(t+20ms);
    dp->complete_stop(); de.tick(t+300ms);
    CHECK(de.arm(1,1,t+390ms,t+310ms)==ExecutorResult::Accepted);
    dp->v.enable_sent=true; de.tick(t+320ms);
    MotionRequest dr{1,t+400ms,{0.3,0,0},{1,1,950}};
    CHECK(de.setpoint(2,1,dr,t+320ms)==ExecutorResult::Accepted);
    // Actual sender expiry may precede the owner deadline (old CAN
    // packet while the next source sample is pending). It fences the gesture.
    dp->v.transport.tx_expired=1; dp->v.enable_sent=false;
    de.tick(t+390ms);
    CHECK(ds.status().phase==MotionPhase::Stopping && ds.status().fault==MotionFault::None);
    CHECK(ds.status().input_expiries==1 && dp->closes==0 && dp->starts==1);
    dr.deadline=t+480ms;
    CHECK(de.setpoint(3,1,dr,t+391ms)==ExecutorResult::Denied);
    CHECK(de.arm(4,2,t+480ms,t+392ms)==ExecutorResult::Denied);
    dp->complete_stop(false); de.tick(t+399ms);
    CHECK(ds.status().phase==MotionPhase::Idle && ds.status().adapter.running);
    CHECK(dp->enables==1 && dp->drives==1);
    CHECK(de.setpoint(5,1,dr,t+400ms)==ExecutorResult::Denied);
    CHECK(de.arm(6,3,t+480ms,t+401ms)==ExecutorResult::Accepted);
    dp->v.enable_sent=true; de.tick(t+402ms);
    dr.sequence=2; CHECK(de.setpoint(7,3,dr,t+403ms)==ExecutorResult::Accepted);
    // An actual transport failure after a previous ordinary expiry is
    // NOT classified as expiry from a historical cumulative counter.
    dp->v.running=false; dp->v.transport.tx_failures=1;
    dp->v.feedback.esc_measured_at=t+370ms;
    dp->v.feedback.last_rejection=FeedbackRejection{FeedbackReject::Interval,t+390ms,-1,26000};
    dp->v.feedback.rejected_intervals=3;
    std::ostringstream fault_log;
    auto* previous_log=std::clog.rdbuf(fault_log.rdbuf());
    de.tick(t+410ms);
    std::clog.rdbuf(previous_log);
    CHECK(fault_log.str().find("MOTION_CONTROL_FAULT fault=1 tx_expired=1 tx_failures=1")!=std::string::npos);
    CHECK(fault_log.str().find("esc_age_ms=40")!=std::string::npos);
    CHECK(fault_log.str().find("rejected_intervals=3 last_reject=INTERVAL reject_age_ms=20 wheel=-1 interval_us=26000")!=std::string::npos);
    CHECK(ds.status().phase==MotionPhase::Fault && ds.status().fault==MotionFault::Transport);
    CHECK(dp->closes==1);
    std::cout << "Independent TX expiry: protective STOP, retained transport, new gesture only; real failure critical: PASS\n";
    // Lower expiry between service tick and command admission is also an
    // ordinary stop, not an Admission fault or a replay.
    auto race_port=std::make_unique<TestPort>(); auto* rp=race_port.get();
    MotionService race(std::move(race_port)); MotionExecutor re(race);
    CHECK(race.start(t)); rp->v.ready=true; re.tick(t+20ms);
    rp->complete_stop(); re.tick(t+300ms);
    CHECK(re.arm(1,1,t+400ms,t+310ms)==ExecutorResult::Accepted);
    rp->v.enable_sent=true; re.tick(t+320ms);
    rp->expire_on_drive=true;
    MotionRequest race_req{1,t+410ms,{0.2,0,0},{1,1,950}};
    CHECK(re.setpoint(2,1,race_req,t+330ms)==ExecutorResult::Denied);
    CHECK(race.status().phase==MotionPhase::Stopping && race.status().fault==MotionFault::None);
    CHECK(rp->closes==0 && rp->drives==0 && race.status().input_expiries==1);
    rp->complete_stop(false); re.tick(t+340ms);
    CHECK(race.status().phase==MotionPhase::Idle);
    CHECK(re.setpoint(3,1,race_req,t+341ms)==ExecutorResult::Denied);
    auto p5=std::make_unique<TestPort>(); auto* port5=p5.get();
    MotionService telemetry(std::move(p5),MotionMode::TelemetryOnly);
    MotionExecutor telemetry_executor(telemetry);
    port5->start_ok=false;
    CHECK(telemetry.start(t) && telemetry.status().phase==MotionPhase::Fault && !telemetry.status().fault_rearm_ready);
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
    port5->complete_stop(); telemetry_executor.tick(t+11300ms);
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
    port5->complete_stop(); telemetry_executor.tick(t+13620ms);
    CHECK(telemetry.status().phase==MotionPhase::Idle && !telemetry.status().admitted_target);
    CHECK(telemetry_executor.arm(3,1,t+13700ms,t+13630ms)==ExecutorResult::Stale);
    CHECK(telemetry_executor.arm(4,2,t+13700ms,t+13630ms)==ExecutorResult::Denied);
    CHECK(telemetry_executor.setpoint(5,2,e,t+13630ms)==ExecutorResult::Denied);
    CHECK(port5->enables==0 && port5->drives==0);
    telemetry.close(); telemetry_executor.tick(t+20s);
    CHECK(port5->starts==5 && telemetry.status().phase==MotionPhase::Closed);
    std::cout << "Telemetry-only startup/loss retry, fresh STOP, immutable no-actuation and shutdown: PASS\n";
    std::cout << "Executor sequence/gesture fences, original Enable and setpoint deadlines, STOP and recoverable expiry: PASS\n";
    std::cout << "Motion service boot/enable, replay, permission loss, expiry, low-speed zero/continuation, stop timeout and fault reconciliation: PASS\n";
}

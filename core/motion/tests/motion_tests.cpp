#include "dji_adapter.hpp"
#include <cmath>
#include <cstdlib>
#include <iostream>
#include <limits>
#include <stdexcept>
using namespace yorik::motion;
using namespace std::chrono_literals;
#define CHECK(...) do { if (!(__VA_ARGS__)) { std::cerr << "FAIL line " << __LINE__ << ": " << #__VA_ARGS__ << '\n'; std::exit(1); } } while(false)

int main() {
    // Synthetic geometry, not a physical YORIK calibration.
    Mecanum k({0.2,0.3,0.1});
    MotionLimits l{3,5,950};
    auto f=k.inverse({0.1,0,0},l);
    CHECK(f && f->raw==CommandRpm{19,-19,-19,19});
    auto slide=k.inverse({0,0.1,0},l);
    // Physical mobility observation: former +Y wheel pattern moved the chassis right.
    // Pin both physical directions, independently of inverse/forward round-trip.
    CHECK(slide && slide->raw==CommandRpm{-19,-19,19,19});
    CHECK(k.inverse({0,-0.1,0},l)->raw==CommandRpm{19,19,-19,-19});
    auto left=k.forward({-19,19,-19,19});
    auto right=k.forward({19,-19,19,-19});
    CHECK(left && left->vy>0 && std::abs(left->vx)<1e-10 && std::abs(left->yaw)<1e-10);
    CHECK(right && right->vy<0 && std::abs(right->vx)<1e-10 && std::abs(right->yaw)<1e-10);
    auto yaw=k.inverse({0,0,0.5},l);
    CHECK(yaw && yaw->raw==CommandRpm{24,24,24,24});
    CHECK(k.inverse({-0.1,0,0},l)->raw==CommandRpm{-19,19,19,-19});
    auto diagonal=k.inverse({0.3,0.3,0},l);
    CHECK(diagonal && diagonal->raw==CommandRpm{0,-115,0,115});
    auto mixed=k.inverse({0.2,-0.13,0.4},l);
    CHECK(mixed);
    auto body=k.forward(mixed->ideal_normalized);
    CHECK(body && std::abs(body->vx-0.2)<1e-10 && std::abs(body->vy+0.13)<1e-10 && std::abs(body->yaw-0.4)<1e-10);
    auto scaled=k.inverse({2,2,0},{1,5,950});
    CHECK(scaled && scaled->limited);
    body=k.forward(scaled->ideal_normalized);
    CHECK(body && std::abs(body->vx-0.5)<1e-10 && std::abs(body->vy-0.5)<1e-10);
    auto capped=k.inverse({3,0,5},{3,5,50.9});
    CHECK(capped && capped->limited);
    for(int rpm:capped->raw) CHECK(std::abs(rpm)<=50);
    auto low=k.inverse({0.01,0,0},l);
    CHECK(low && low->below_working_minimum && low->raw==CommandRpm{});
    auto cancellation=k.inverse({0.2,0.19,0},l);
    CHECK(cancellation && cancellation->below_working_minimum &&
          cancellation->raw==CommandRpm{0,-74,0,74});
    Mecanum original(original_mecanum);
    const double vmax=950*3.14159265358979323846*original_mecanum.diameter_m/60;
    CHECK(original.inverse({vmax,0,0},{vmax,1,950})->raw==CommandRpm{950,-950,-950,950});
    CHECK(original.inverse({-vmax,0,0},{vmax,1,950})->raw==CommandRpm{-950,950,950,-950});
    // Exercise simultaneous body axes, signs and sub-minimum cancellation.
    for (double cap:{10.,15.,25.,50.,100.,250.,500.,950.})
        for (int x=-10;x<=10;++x) for (int y=-10;y<=10;++y) for (int z=-10;z<=10;++z) {
            auto w=original.inverse({vmax*x/10,vmax*y/20,z/10.},{vmax,1,cap});
            CHECK(w);
            for (int rpm:w->raw)
                CHECK(std::abs(rpm)<=cap && (rpm==0||std::abs(rpm)>=Mecanum::min_working_rpm));
        }
    // Continuous command shaping is distinct from measured speed/acceleration.
    const MotionLimits dynamic_limits{vmax,Mecanum::initial_yaw_radps,950};
    const auto full=*original.inverse({vmax,0,0},dynamic_limits);
    auto step1=Mecanum::slew({},full,0.02,950);
    CHECK(step1 && step1->raw==CommandRpm{} && step1->limited);
    CHECK(std::abs(step1->ideal_normalized[0]-6)<1e-9);
    auto step2=Mecanum::slew(step1->ideal_normalized,full,0.04,950);
    CHECK(step2 && step2->raw==CommandRpm{18,-18,-18,18});
    auto delayed=Mecanum::slew({},full,2.0,950);
    CHECK(delayed && delayed->raw==CommandRpm{30,-30,-30,30});
    auto current=WheelRpm{};
    for (int i=0;i<160;++i) {
        const auto next=Mecanum::slew(current,full,0.02,950);
        CHECK(next && std::abs(next->ideal_normalized[0]-current[0])<=6.00000001);
        current=next->ideal_normalized;
    }
    CHECK(Mecanum::slew(current,full,0.02,950)->raw==full.raw);
    const auto reverse=*original.inverse({-vmax,0,0},dynamic_limits);
    auto reversal=Mecanum::slew(current,reverse,0.02,950);
    CHECK(reversal && reversal->raw==CommandRpm{944,-944,-944,944});
    const auto combination=*original.inverse({1,0.5,0.4},dynamic_limits);
    const auto mixed_ramp=Mecanum::slew({},combination,0.02,950);
    CHECK(mixed_ramp && mixed_ramp->limited);
    for (size_t i=0;i<4;++i)
        CHECK(std::abs(mixed_ramp->ideal_normalized[i]*combination.ideal_normalized[0]-
                       mixed_ramp->ideal_normalized[0]*combination.ideal_normalized[i])<1e-9);
    CHECK(original.inverse({0,0,10},dynamic_limits)->raw==CommandRpm{20,20,20,20});
    CHECK(!Mecanum::slew({},full,-0.01,950));
    CHECK(!Mecanum::slew({},full,NAN,950));
    CHECK(!Mecanum::slew(current,full,0.02,30));
    std::cout << "Mecanum command slew, reversal, elapsed cap and nominal turn profile: PASS\n";
    CHECK(!k.inverse({0,0,0},l)->below_working_minimum);
    CHECK(!k.inverse({0,0,0},{3,5,951}));
    CHECK(!k.inverse({NAN,0,0},l));
    CHECK(!k.forward({0,0,NAN,0}));
    bool bad_geometry=false;
    try { Mecanum invalid({0,0.3,0.1}); } catch (const std::invalid_argument&) { bad_geometry=true; }
    CHECK(bad_geometry);
    std::cout << "Mecanum axes, round-trip, limits and minimum: PASS\n";

    FeedbackTracker tracker;
    DjiState s;
    s.received_at=Clock::time_point{}+1s;
    s.esc.has_data=true; s.esc.angle={32700,50,50,32700};
    s.esc.time_stamp={0xfffffff0u,0xfffffff1u,0xfffffff2u,0xfffffff3u};
    s.battery.has_data=true; s.battery.percent=69; s.battery.adc_value=11684;
    s.imu.has_data=true; s.imu.acc_z=-1;
    s.attitude.has_data=true;
    CHECK(!tracker.view(s.received_at).transport_feedback_ready);
    tracker.ingest(s);
    CHECK(!tracker.view(s.received_at).encoder_valid);
    auto step=[&](int count=0) {
        s.received_at+=20ms;
        for(size_t i=0;i<4;++i) {
            s.esc.time_stamp[i]+=12;
            s.esc.angle[i]=(int(s.esc.angle[i])+count*Mecanum::polarity[i]+32768)%32768;
        }
        tracker.ingest(s);
    };
    step(164);
    auto v=tracker.view(s.received_at);
    CHECK(v.encoder_valid && v.transport_feedback_ready && !v.stationary);
    for(double rpm:*v.encoder_rpm) CHECK(std::abs(rpm-15)<0.02);
    CHECK(v.odometry_valid && v.encoder_pose && std::abs(v.encoder_pose->x-164*3.14159265358979323846*0.1/32768)<1e-10);
    CHECK(std::abs(v.encoder_pose->y)<1e-10 && std::abs(v.encoder_pose->yaw)<1e-10);
    for(int i=0;i<14;++i) { s.esc.speed={13,-13,11,-11}; step(); }
    v=tracker.view(s.received_at);
    CHECK(v.stationary && v.stationary_since && v.esc_measured_at);
    auto measured=*v.esc_measured_at;
    CHECK(v.coherent_esc && v.coherent_esc->speed==CommandRpm{13,-13,11,-11});
    // A packet with unchanged ESC stamps cannot replace the accepted raw feedback.
    s.esc.speed={99,99,99,99}; s.received_at+=1ms; tracker.ingest(s);
    v=tracker.view(s.received_at);
    CHECK(v.coherent_esc && v.coherent_esc->speed==CommandRpm{13,-13,11,-11} && *v.esc_measured_at==measured);
    for(int i=0;i<6;++i) { s.received_at+=20ms; tracker.ingest(s); }
    v=tracker.view(s.received_at);
    CHECK(!v.esc_fresh && !v.stationary && !v.encoder_rpm && !v.coherent_esc && *v.esc_measured_at==measured);
    step(); CHECK(!tracker.view(s.received_at).encoder_valid);
    step(); CHECK(tracker.view(s.received_at).encoder_valid && !tracker.view(s.received_at).odometry_valid);
    measured=*tracker.view(s.received_at).esc_measured_at;
    s.received_at+=20ms; s.esc.time_stamp[0]+=12; tracker.ingest(s);
    v=tracker.view(s.received_at);
    CHECK(v.encoder_valid && !v.stationary && !v.odometry_valid);
    CHECK(v.esc_measured_at==measured && v.last_rejection &&
          v.last_rejection->reason==FeedbackReject::PartialStamp);
    CHECK(!tracker.view(measured+101ms).encoder_valid);
    step(); CHECK(tracker.view(s.received_at).encoder_valid);
    // Bad intervals never renew the original measurement clock or standstill.
    measured=*tracker.view(s.received_at).esc_measured_at;
    for(int i=0;i<4;++i) {
        s.received_at+=26ms;
        for(auto& stamp:s.esc.time_stamp) stamp+=12;
        tracker.ingest(s);
        v=tracker.view(s.received_at);
        CHECK(v.esc_measured_at==measured && !v.stationary && !v.odometry_valid);
        CHECK(v.encoder_valid==(i<3));
        CHECK(v.last_rejection->reason==FeedbackReject::Interval &&
              v.last_rejection->interval_us==26000);
    }
    step(); CHECK(tracker.view(s.received_at).encoder_valid);
    // A real timestamp reset is rejected even when the host interval is long.
    s.received_at+=26ms; s.esc.time_stamp[0]-=12; tracker.ingest(s);
    v=tracker.view(s.received_at);
    CHECK(!v.encoder_valid && v.last_rejection->reason==FeedbackReject::StampReset);
    step(); CHECK(tracker.view(s.received_at).encoder_valid);
    s.esc.speed={1026,-1026,-1026,1026};
    step(11312); v=tracker.view(s.received_at);
    CHECK(v.encoder_valid && !v.stationary);
    for(double rpm:*v.encoder_rpm) CHECK(rpm>1000);
    s.esc.speed={1600,-1600,-1600,1600}; step(14000); v=tracker.view(s.received_at);
    CHECK(!v.encoder_valid && v.last_rejection->reason==FeedbackReject::AmbiguousDelta);
    s.esc.speed={0,0,0,0}; step(); step(); CHECK(tracker.view(s.received_at).encoder_valid);
    s.esc.state[1]=1; step(); v=tracker.view(s.received_at);
    CHECK(!v.encoder_valid && v.last_rejection->reason==FeedbackReject::EscState &&
          v.last_rejection->wheel==1 && v.last_rejection->detail==1);
    s.esc.state[1]=0; step(); step(); CHECK(tracker.view(s.received_at).encoder_valid);
    s.battery.percent=101; step();
    CHECK(!tracker.view(s.received_at).transport_feedback_ready);
    CHECK(!tracker.view(s.received_at+4s).battery_fresh);
    // A tolerated timing gap must immediately retire the standstill window.
    FeedbackTracker transient;
    DjiState still=s; still.battery.percent=69; still.esc.state={0,0,0,0};
    still.received_at=Clock::time_point{}+10s;
    transient.ingest(still);
    for(int i=0;i<14;++i) {
        still.received_at+=20ms;
        for(auto& stamp:still.esc.time_stamp) stamp+=12;
        transient.ingest(still);
    }
    v=transient.view(still.received_at);
    CHECK(v.stationary && v.odometry_valid && v.esc_measured_at);
    measured=*v.esc_measured_at;
    still.received_at+=26ms;
    for(auto& stamp:still.esc.time_stamp) stamp+=12;
    transient.ingest(still);
    v=transient.view(still.received_at);
    CHECK(v.encoder_valid && v.transport_feedback_ready && !v.stationary &&
          !v.stationary_since && !v.odometry_valid && v.esc_measured_at==measured);
    still.received_at+=20ms; still.esc.has_data=false;
    transient.ingest(still);
    v=transient.view(still.received_at);
    CHECK(v.encoder_valid && !v.stationary && v.esc_measured_at==measured &&
          v.last_rejection->reason==FeedbackReject::MissingEsc);
    CHECK(!transient.view(measured+101ms).transport_feedback_ready);
    still.esc.has_data=true; still.received_at+=20ms;
    for(auto& stamp:still.esc.time_stamp) stamp+=12;
    transient.ingest(still);
    for(int i=0;i<14;++i) {
        still.received_at+=20ms;
        for(auto& stamp:still.esc.time_stamp) stamp+=12;
        transient.ingest(still);
    }
    v=transient.view(still.received_at);
    CHECK(v.stationary && v.stationary_since && *v.stationary_since>measured &&
          !v.odometry_valid && v.esc_measured_at==still.received_at);
    for (int axis:{-1,1,0}) {
        const bool yaw_motion=axis==0;
        FeedbackTracker tr;
        DjiState q=s; q.battery.percent=69; q.esc.state={0,0,0,0};
        q.esc.angle={16000,16000,16000,16000}; q.received_at=Clock::time_point{}+1s;
        tr.ingest(q);
        q.received_at+=20ms;
        auto raw=yaw_motion?CommandRpm{164,164,164,164}:
            CommandRpm{int16_t(-164*axis),int16_t(-164*axis),int16_t(164*axis),int16_t(164*axis)};
        for(size_t i=0;i<4;++i) { q.esc.angle[i]+=raw[i]; q.esc.time_stamp[i]+=12; }
        tr.ingest(q); auto result=tr.view(q.received_at);
        const double distance=164*3.14159265358979323846*0.1/32768;
        CHECK(result.odometry_valid && result.encoder_pose);
        CHECK(std::abs(result.encoder_pose->x)<1e-10);
        if (yaw_motion) {
            CHECK(std::abs(result.encoder_pose->yaw-distance/0.2)<1e-10);
            CHECK(std::abs(result.encoder_pose->y)<1e-10);
        } else {
            CHECK(std::abs(result.encoder_pose->y-axis*distance)<1e-10);
            CHECK(std::abs(result.encoder_pose->yaw)<1e-10);
        }
    }
    // A replacement connection can measure velocity immediately after a new
    // baseline, but cannot recreate the prior local origin across a gap.
    FeedbackTracker recovered(false);
    DjiState q=s; q.battery.percent=69; q.received_at=Clock::time_point{}+10s;
    CHECK(!recovered.view(q.received_at).battery_fresh);
    recovered.ingest(q);
    q.received_at+=20ms;
    for (auto& stamp:q.esc.time_stamp) stamp+=12;
    recovered.ingest(q);
    CHECK(recovered.view(q.received_at).transport_feedback_ready);
    CHECK(recovered.view(q.received_at).encoder_valid && !recovered.view(q.received_at).odometry_valid);
    std::cout << "Feedback wrap, stale/partial/implausible data, standstill and encoder odometry: PASS\n";

    DjiAdapter adapter;
    CHECK(!adapter.view().ready && !adapter.view().enable_requested);
    CHECK(!adapter.requestEnable());
    CHECK(!adapter.commandWheels({15,-15,-15,15},Clock::now()+50ms));
    CHECK(!adapter.requestStop() && !adapter.view().standstill_after_stop);
    CHECK(!adapter.requestDisable());
    std::cout << "Offline adapter admission: PASS\n";
}

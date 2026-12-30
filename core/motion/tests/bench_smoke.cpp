// Isolated, owner-attended raised-wheel test. Not an operational command entry point.
#include "motion_service.hpp"
#include <chrono>
#include <cmath>
#include <csignal>
#include <iostream>
#include <thread>
#include <string>

using namespace yorik::motion;
using namespace std::chrono_literals;
namespace {
volatile std::sig_atomic_t interrupted=0;
void on_signal(int) { interrupted=1; }
const char* phase_name(MotionPhase p) {
    switch(p) {
        case MotionPhase::Offline:return "OFFLINE";
        case MotionPhase::WaitingFeedback:return "WAIT_FEEDBACK";
        case MotionPhase::Stopping:return "STOPPING";
        case MotionPhase::Idle:return "IDLE";
        case MotionPhase::Enabling:return "ENABLING";
        case MotionPhase::Armed:return "ARMED";
        case MotionPhase::Fault:return "FAULT";
        case MotionPhase::Closed:return "CLOSED";
    }
    return "?";
}
const char* fault_name(MotionFault f) {
    switch(f) {
        case MotionFault::None:return "NONE";
        case MotionFault::Transport:return "TRANSPORT";
        case MotionFault::Feedback:return "FEEDBACK";
        case MotionFault::Deadline:return "DEADLINE";
        case MotionFault::Admission:return "ADMISSION";
        case MotionFault::StopTimeout:return "STOP_TIMEOUT";
    }
    return "?";
}
void report(const MotionStatus& s) {
    const auto& f=s.adapter.feedback;
    std::cout << "phase=" << phase_name(s.phase) << " fault=" << fault_name(s.fault)
              << " ready=" << s.adapter.ready << " esc=" << f.esc_fresh
              << " battery=" << f.battery_fresh << " odom=" << f.odometry_valid
              << " stop_observed=" << s.adapter.standstill_after_stop
              << " tx_expired=" << s.adapter.transport.tx_expired << std::endl;
}
bool wait_phase(MotionService& s,MotionPhase want,bool permitted,Clock::duration timeout) {
    auto until=Clock::now()+timeout;
    while (!interrupted && Clock::now()<until) {
        s.tick(Clock::now(),permitted);
        auto v=s.status();
        if (v.phase==want) return true;
        if (v.phase==MotionPhase::Fault) return false;
        std::this_thread::sleep_for(10ms);
    }
    return false;
}
bool arm(MotionService& s) {
    return s.arm(Clock::now(),true) && wait_phase(s,MotionPhase::Armed,true,100ms);
}
constexpr MotionLimits bench_limits{0.25,0.65,30};
constexpr double wheel20=20*3.14159265358979323846*0.1/60;
bool drive(MotionService& s,Twist target,Clock::duration duration,uint64_t& seq) {
    if (!arm(s)) return false;
    auto end=Clock::now()+duration;
    while (!interrupted && Clock::now()<end) {
        auto now=Clock::now();
        if (!s.submit({++seq,now+80ms,target,bench_limits},now,true)) return false;
        std::this_thread::sleep_for(20ms);
    }
    return !interrupted;
}
// Bench qualification explicitly observes encoder standstill; ordinary manual
// admission no longer waits for it. Never report STOP=OBSERVED from IDLE alone.
bool wait_observed_stop(MotionService& s,Clock::duration timeout) {
    const auto until=Clock::now()+timeout;
    while (!interrupted && Clock::now()<until) {
        s.tick(Clock::now(),false);
        const auto v=s.status();
        if (v.phase==MotionPhase::Idle && v.adapter.standstill_after_stop) return true;
        if (v.phase==MotionPhase::Fault) return false;
        std::this_thread::sleep_for(10ms);
    }
    return false;
}
bool stop(MotionService& s) {
    s.stop(Clock::now());
    return wait_observed_stop(s,2200ms);
}
bool axis(MotionService& s,const char* name,Twist target,int index,uint64_t& seq) {
    auto start=s.status().adapter.feedback;
    if (!start.odometry_valid || !start.encoder_pose) {
        std::cout << name << " ODOMETRY UNAVAILABLE" << std::endl; return false;
    }
    std::cout << "=== " << name << " ===" << std::endl;
    if (!drive(s,target,800ms,seq) || !stop(s)) return false;
    auto end=s.status().adapter.feedback;
    if (!end.odometry_valid || !end.encoder_pose) {
        std::cout << name << " ODOMETRY DISCONTINUITY" << std::endl; return false;
    }
    const auto a=*start.encoder_pose,b=*end.encoder_pose;
    const auto dx=b.x-a.x,dy=b.y-a.y;
    const auto x=std::cos(a.yaw)*dx+std::sin(a.yaw)*dy;
    const auto y=-std::sin(a.yaw)*dx+std::cos(a.yaw)*dy;
    const auto yaw=std::remainder(b.yaw-a.yaw,2*3.14159265358979323846);
    // Direction/cross-axis smoke thresholds, not loaded accuracy or traction.
    bool ok=index==0 ? x>0.025 && x<0.18 && std::abs(y)<0.035 && std::abs(yaw)<0.15 :
            index==1 ? y>0.025 && y<0.18 && std::abs(x)<0.035 && std::abs(yaw)<0.15 :
                       yaw>0.12 && yaw<0.9 && std::abs(x)<0.035 && std::abs(y)<0.035;
    std::cout << name << " x=" << x << " y=" << y << " yaw=" << yaw
              << " STOP=OBSERVED " << (ok?"PASS":"FAIL") << std::endl;
    return ok;
}
}
int main() {
    std::signal(SIGINT,on_signal); std::signal(SIGTERM,on_signal);
    std::cout << "All wheels raised, chassis secured, no other CAN0 controller, hands clear? Type GO: " << std::flush;
    std::string answer;
    if (!(std::cin>>answer) || answer!="GO" || interrupted) return 1;
    MotionService s;
    uint64_t seq=0;
    bool ok=s.start(Clock::now()) && wait_observed_stop(s,7500ms);
    report(s.status());
    if (ok) ok=axis(s,"DRIVE",{wheel20,0,0},0,seq);
    if (ok) ok=axis(s,"SLIDE LEFT",{0,wheel20,0},1,seq);
    if (ok) ok=axis(s,"TURN CCW",{0,0,wheel20/0.2},2,seq);
    if (ok) {
        std::cout << "=== COMMAND EXPIRY ===" << std::endl;
        ok=drive(s,{wheel20,0,0},400ms,seq);
        if (ok) {
            // No new motion command, owner ticks continue. Either owner watchdog
            // or lower-layer deadline may win. No permission withdrawal/replay.
            ok=false;
            auto deadline=Clock::now()+500ms;
            auto v=s.status();
            while (!interrupted && Clock::now()<deadline) {
                s.tick(Clock::now(),true);
                v=s.status();
                const bool fenced=!v.admitted_target &&
                    v.adapter.running && v.fault==MotionFault::None &&
                    (v.phase==MotionPhase::Stopping || v.phase==MotionPhase::Idle) &&
                    !v.adapter.enable_requested && !v.adapter.enable_sent;
                if (fenced) { ok=true; break; }
                std::this_thread::sleep_for(20ms);
            }
            std::cout << "EXPIRY FENCE=" << (ok?"PASS":"FAIL") << std::endl;
            // Do not arm/test a nonzero replay on hardware. Observe available
            // encoder standstill after the watchdog, with RX retained.
            auto until=Clock::now()+1200ms;
            while (!interrupted && Clock::now()<until) {
                s.tick(Clock::now(),true);
                std::this_thread::sleep_for(20ms);
            }
            v=s.status();
            std::cout << "POST EXPIRY STOP="
                      << (v.adapter.standstill_after_stop?"OBSERVED":
                          (v.adapter.feedback.esc_fresh && !v.adapter.feedback.stationary?"NOT_STATIONARY":"UNCONFIRMED"))
                      << std::endl;
            if (!v.adapter.running || v.phase!=MotionPhase::Idle ||
                !v.adapter.stop_dispatched() || !v.adapter.feedback.esc_fresh ||
                !v.adapter.feedback.stationary) ok=false;
        }
    }
    if (!ok || interrupted) {
        s.stop(Clock::now());
        // Best effort, leave time for STOP to dispatch if transport permits.
        std::this_thread::sleep_for(350ms);
    }
    report(s.status()); s.close();
    std::cout << "BENCH SOFTWARE RESULT: " << (ok && !interrupted?"PASS":"FAIL/ABORT")
              << " (owner physical observation required)" << std::endl;
    return ok && !interrupted?0:2;
}


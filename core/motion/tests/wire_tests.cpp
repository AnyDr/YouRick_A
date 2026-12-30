#include "motion_ipc.hpp"
#include <iostream>
#include <cstdlib>

using namespace yorik::motion;
namespace ycl=yorik::ycl;
using namespace std::chrono_literals;
#define CHECK(...) do { if (!(__VA_ARGS__)) { std::cerr << "FAIL line " << __LINE__ << ": " << #__VA_ARGS__ << '\n'; std::exit(1); } } while(false)

class TestPort final : public MotionPort {
public:
    AdapterView v;
    unsigned arms=0,commands=0,stops=0,neutrals=0;
    Clock::time_point deadline{};
    bool start() override {v.running=true;return true;}
    void close() override {v.running=false;}
    AdapterView view() const override {return v;}
    bool requestStop() override {++stops;v.enable_requested=v.enable_sent=false;v.standstill_after_stop=false;v.stop_admitted=true;v.stop_requested_at=Clock::now();v.stop_sent_at.reset();return true;}
    void complete_stop(bool physical=false) {v.stop_sent_at=v.stop_requested_at;v.standstill_after_stop=physical;}
    bool requestNeutral() override {++neutrals;v.standstill_after_stop=false;return true;}
    bool requestEnable(Clock::time_point d) override {++arms;deadline=d;v.enable_requested=true;v.stop_admitted=false;v.stop_sent_at.reset();return true;}
    bool requestDisable() override {return true;}
    bool commandWheels(const CommandRpm&,Clock::time_point d) override {++commands;deadline=d;return true;}
};
int main() {
    const std::string sch="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
    const std::string target="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";
    const std::string old="cccccccc-cccc-4ccc-8ccc-cccccccccccc";
    auto port=std::make_unique<TestPort>(); auto* p=port.get();
    MotionService service(std::move(port)); MotionExecutor executor(service);
    MotionWire wire(executor,sch,target);
    MotionWire telemetry(executor,sch,target,EndpointMode::TelemetryOnly);
    CHECK(service.start(Clock::now()));
    p->v.ready=true; executor.tick(Clock::now());
    p->complete_stop(); executor.tick(Clock::now());
    auto req=[&](const std::string& source,const std::string& generation) {
        v1::Request r; *r.mutable_header()=ycl::make_request_header(source,20,generation);
        return r;
    };
    auto r=req(old,target); r.mutable_status();
    CHECK(wire.respond(r).header().result()==ycl::v1::STALE_GENERATION);
    r=req(sch,old); r.mutable_status();
    CHECK(wire.respond(r).header().result()==ycl::v1::STALE_GENERATION);
    r=req(sch,target); r.mutable_status();
    auto response=wire.respond(r);
    CHECK(response.header().result()==ycl::v1::OK && response.status().phase()==v1::IDLE && p->arms==0);
    CHECK(!response.status().fault_rearm_ready());
    CHECK(!telemetry.respond(r).status().fault_rearm_ready());
    r=req(sch,target);
    r.mutable_arm()->set_control_sequence(1); r.mutable_arm()->set_gesture_sequence(1);
    // Source expiry deliberately exceeds delivery timeout. It must not be
    // shortened to the RPC envelope nor extended beyond original source time.
    const auto arm_before=Clock::now();
    r.mutable_arm()->set_source_deadline_ns(ycl::monotonic_ns()+80000000ULL);
    CHECK(telemetry.respond(r).disposition()==v1::DENIED && p->arms==0);
    CHECK(wire.respond(r).disposition()==v1::ADMITTED);
    CHECK(p->deadline>arm_before+50ms && p->deadline<arm_before+100ms);
    CHECK(wire.respond(r).disposition()==v1::STALE);
    p->v.enable_sent=true; executor.tick(Clock::now());
    r=req(sch,target);
    auto* s=r.mutable_setpoint(); s->set_control_sequence(2); s->set_gesture_sequence(1);
    s->set_dispatch_sequence(1); s->set_source_deadline_ns(ycl::monotonic_ns()+80000000ULL);
    s->set_vx_mps(0.1); s->set_max_translation_mps(0.25); s->set_max_yaw_radps(0.65); s->set_max_wheel_rpm(30);
    CHECK(telemetry.respond(r).disposition()==v1::DENIED && p->commands==0);
    auto sent=wire.respond(r);
    CHECK(sent.disposition()==v1::ADMITTED && p->commands==1);
    auto original=p->deadline;
    CHECK(wire.respond(r).disposition()==v1::STALE && p->deadline==original && p->commands==1);
    r=req(sch,target);
    auto* n=r.mutable_neutral(); n->set_control_sequence(3);
    n->set_gesture_sequence(1); n->set_dispatch_sequence(2);
    CHECK(telemetry.respond(r).disposition()==v1::DENIED && p->neutrals==0);
    CHECK(wire.respond(r).disposition()==v1::ADMITTED && p->neutrals==1 && p->arms==1);
    CHECK(wire.respond(r).disposition()==v1::STALE && p->neutrals==1);
    CHECK(wire.respond(req(old,target)).header().result()==ycl::v1::STALE_GENERATION);
    r=req(sch,target); s=r.mutable_setpoint(); s->set_control_sequence(4);
    s->set_gesture_sequence(2); s->set_dispatch_sequence(3);
    s->set_source_deadline_ns(ycl::monotonic_ns()+80000000ULL);
    s->set_vx_mps(0.1); s->set_max_translation_mps(0.25); s->set_max_yaw_radps(0.65); s->set_max_wheel_rpm(30);
    CHECK(wire.respond(r).disposition()==v1::ADMITTED && p->arms==1 && p->commands==2);
    r=req(sch,target); n=r.mutable_neutral(); n->set_control_sequence(5);
    n->set_gesture_sequence(1); n->set_dispatch_sequence(4);
    CHECK(wire.respond(r).disposition()==v1::STALE && p->neutrals==1);
    r=req(sch,target); r.mutable_stop()->set_control_sequence(6);
    response=wire.respond(r);
    CHECK(response.disposition()==v1::ADMITTED && !response.status().stop_observed());
    CHECK(p->stops>=2);
    p->v.ready=false; executor.tick(Clock::now());
    CHECK(executor.status().phase==MotionPhase::Fault);
    r=req(sch,target);
    r.mutable_reset_fault()->set_control_sequence(7);
    r.mutable_reset_fault()->set_source_deadline_ns(ycl::monotonic_ns()+80000000ULL);
    CHECK(telemetry.respond(r).disposition()==v1::DENIED);
    CHECK(wire.respond(r).disposition()==v1::DENIED);
    p->v.ready=true; p->complete_stop();
    executor.tick(Clock::now());
    r=req(old,target); r.mutable_reset_fault()->set_control_sequence(8);
    r.mutable_reset_fault()->set_source_deadline_ns(ycl::monotonic_ns()+80000000ULL);
    CHECK(wire.respond(r).header().result()==ycl::v1::STALE_GENERATION);
    r=req(sch,target); r.mutable_reset_fault()->set_control_sequence(8);
    r.mutable_reset_fault()->set_source_deadline_ns(ycl::monotonic_ns()+80000000ULL);
    response=wire.respond(r);
    CHECK(response.disposition()==v1::ADMITTED && response.status().phase()==v1::IDLE &&
          response.status().fault()==v1::NO_FAULT && !response.status().enable_requested() &&
          !response.status().stop_observed() && response.status().stop_sent_monotonic_ns()!=0);
    CHECK(wire.respond(r).disposition()==v1::STALE && p->arms==1 && p->commands==2);
    std::cout << "Motion wire pinned epochs, source deadline vs envelope, replay, STOP evidence separation PASS\n";
}

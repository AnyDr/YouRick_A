#include "motion_ingress.hpp"
#include "ownership.hpp"
#include <iostream>
#include <cstdlib>
using namespace yorik::sch;
using namespace std::chrono_literals;
#define CHECK(...) do { if (!(__VA_ARGS__)) {std::cerr<<"FAIL line "<<__LINE__<<": "<<#__VA_ARGS__<<'\n';std::exit(1);} } while(false)
Ns tick(){return yorik::logger::observed_now();}
struct FixtureState {
    std::mutex mutex;
    BridgePhase phase=BridgePhase::Idle;
    bool confirm=true,fresh=true;
    Ns stopped=tick();
    unsigned arm=0,drive=0,stop=0,neutral=0,status=0,reset=0;
    bool enabled=false, fail_drive=false, native_fault=false, recovered=false;
};
class Port final:public MotionBridgePort {
    FixtureState& s_;
public:
    explicit Port(FixtureState& s):s_(s){}
    BridgeReply exchange(const BridgeCall& c,int timeout) override {
        CHECK(timeout==20);
        std::lock_guard<std::mutex> l(s_.mutex);
        if(c.kind==BridgeKind::Status) ++s_.status;
        if(c.kind==BridgeKind::Arm){
            CHECK(!s_.native_fault);
            ++s_.arm;s_.enabled=true;s_.phase=BridgePhase::Armed;
        }
        if(c.kind==BridgeKind::ResetFault){
            CHECK(s_.native_fault && s_.recovered && s_.confirm && !s_.enabled);
            CHECK(c.reset_deadline>tick());
            ++s_.reset; s_.native_fault=false; s_.phase=BridgePhase::Idle;
        }
        if(c.kind==BridgeKind::Setpoint){
            CHECK(s_.enabled);
            if(s_.fail_drive) {
                s_.fail_drive=false; s_.native_fault=true; s_.enabled=false;
                s_.phase=BridgePhase::Fault; s_.stopped=tick();
                return {false,{"target",s_.phase,false,true,false,false,false,false,0,0,0}};
            }
            ++s_.drive;s_.phase=BridgePhase::Armed;
        }
        if(c.kind==BridgeKind::Neutral){CHECK(s_.enabled);++s_.neutral;s_.phase=BridgePhase::Idle;}
        if(c.kind==BridgeKind::Stop){++s_.stop;s_.enabled=false;s_.phase=s_.native_fault?BridgePhase::Fault:BridgePhase::Idle;s_.stopped=tick();}
        const bool idle=s_.phase==BridgePhase::Idle;
        const bool observed=(idle || (s_.native_fault && s_.recovered)) && !s_.enabled && s_.confirm;
        return {true,{"target",s_.phase,!s_.native_fault,true,!s_.native_fault||s_.recovered,s_.enabled,s_.fresh,observed,
            s_.fresh?tick():tick()-200000000ULL,observed?s_.stopped:0,observed?s_.stopped:0,
            false,s_.native_fault && s_.recovered && observed,observed?s_.stopped:0}};

    }
};
int main(){
    FixtureState s;
    MotionOwner owner("sch","target",[&]{return std::make_unique<Port>(s);});
    Authority a{};a.role=Role::Inspector;a.context={"session","lease","epoch"};a.expires=tick()+10000000000ULL;
    MotionPolicy policy;policy.manual=true;policy.inhibited=false;policy.limits={0.25,0.65,30};
    auto wait=[&](auto predicate){
        auto end=std::chrono::steady_clock::now()+1s;
        while(!predicate()){
            CHECK(std::chrono::steady_clock::now()<end);
            owner.advance(a,policy,tick());std::this_thread::sleep_for(1ms);
        }
    };
    wait([&]{return owner.settled(tick());});
    CHECK(owner.configuration_idle(tick()));
    auto gesture=[&](unsigned seq){auto t=tick();return MotionGesture{"sch",a.context,seq,t,t+95000000ULL};};
    auto intent=[&](unsigned g,unsigned seq,double drive){auto t=tick();return MotionIntent{a.context,g,seq,t,t+95000000ULL,drive,0,0};};
    // Current SSM has no scoped evidence: positive readiness does not grant motion.
    CHECK(!owner.begin(gesture(1),a,policy,tick()));
    policy.evidence_until=tick()+10000000000ULL; // synthetic TEST only
    auto g=gesture(1);CHECK(!owner.begin(g,a,policy,tick()));
    g=gesture(2);CHECK(owner.begin(g,a,policy,tick()));
    auto i=intent(2,1,1);CHECK(owner.offer(i,a,policy,tick()));
    wait([&]{std::lock_guard<std::mutex> l(s.mutex);return s.drive==1;});
    CHECK(!owner.settled(tick()));
    CHECK(!owner.configuration_idle(tick()));
    CHECK(!owner.telemetry_only_power_admissible(tick())); // contradictory active evidence
    {std::lock_guard<std::mutex> l(s.mutex);s.confirm=false;}
    auto old=a;a={}; // ownership loss
    owner.advance(a,policy,tick());
    wait([&]{std::lock_guard<std::mutex> l(s.mutex);return s.stop==1;});
    CHECK(!owner.settled(tick()));
    CHECK(owner.configuration_idle(tick())); // unresolved STOP does not block configuration
    a=old;
    g=gesture(3);CHECK(!owner.begin(g,a,policy,tick())); // old STOP unresolved
    {std::lock_guard<std::mutex> l(s.mutex);s.confirm=true;}
    wait([&]{return owner.settled(tick());});
    g=gesture(3);CHECK(!owner.begin(g,a,policy,tick())); // denied gesture cannot reopen
    g=gesture(4);CHECK(owner.begin(g,a,policy,tick()));
    i=intent(4,1,1);CHECK(owner.offer(i,a,policy,tick()));
    wait([&]{std::lock_guard<std::mutex> l(s.mutex);return s.drive==2;});
    policy.evidence_until=0;
    owner.advance(a,policy,tick()); // evidence loss
    wait([&]{return owner.settled(tick());});
    CHECK(!owner.offer(intent(4,2,1),a,policy,tick()));
    // Protective STOP even when no active gesture.
    owner.protect(tick());
    wait([&]{std::lock_guard<std::mutex> l(s.mutex);return s.stop==3;});
    wait([&]{return owner.settled(tick());});
    {std::lock_guard<std::mutex> l(s.mutex);s.fresh=false;}
    wait([&]{return !owner.settled(tick());});
    CHECK(!owner.snapshot(tick()).settled);
    CHECK(owner.configuration_idle(tick())); // unavailable telemetry does not grant motion
    CHECK(owner.telemetry_only_power_admissible(tick())); // unavailable feedback alone is not actuation
    {std::lock_guard<std::mutex> l(s.mutex);s.fresh=true;}
    wait([&]{return owner.settled(tick());});
    owner.close(tick());
    // Typed ingress with actual Ownership and a separate fake port. No
    // service/launcher override or real device in this fixture.
    FixtureState ingress_state;
    MotionOwner ingress("sch","target",[&]{return std::make_unique<Port>(ingress_state);});
    unsigned id=0;
    Ownership ownership([&]{return std::to_string(++id);});
    SessionRef ref{"session","credential","state","control"};
    OwnershipEvent event{};
    event.ref=ref; event.role=Role::Inspector;
    auto apply=[&](OwnershipAction action){
        event.action=action; ++event.sequence; event.observed=tick();
        event.generation=ownership.view(event.observed).generation;
        return ownership.apply(event,event.observed);
    };
    event.expires=tick()+10000000000ULL;
    CHECK(apply(OwnershipAction::Register)=="OK");
    CHECK(apply(OwnershipAction::Bind)=="OK");
    CHECK(apply(OwnershipAction::Synchronize)=="OK");
    const auto grant=ownership.authority(tick());
    CHECK(ownership.matches_motion_source(ref,grant.context,tick()));
    MotionPolicy test_policy;
    test_policy.manual=true; test_policy.inhibited=false; test_policy.limits={0.25,0.65,30};
    auto await_ingress=[&](auto predicate){
        const auto end=std::chrono::steady_clock::now()+500ms;
        while(!predicate()){
            CHECK(std::chrono::steady_clock::now()<end);
            ingress.advance(ownership.authority(tick()),test_policy,tick());
            std::this_thread::sleep_for(1ms);
        }
    };
    await_ingress([&]{return ingress.settled(tick());});
    auto send=[&](const MotionInput& input,const SessionRef& source){
        const auto t=tick();
        const auto current=ownership.authority(t);
        return std::string(admit_motion_input(ingress,input,current,test_policy,
            ownership.matches_motion_source(source,input.context,t),t));
    };
    auto first_axes=[&]{
        const auto t=tick();
        return MotionInput{grant.context,t,1,t,t+95000000ULL,0.5,-0.5,0.25};
    };
    auto sample=[&](std::uint64_t g,std::uint64_t seq,double drive,double slide,double turn){
        const auto t=tick();
        return MotionInput{grant.context,g,seq,t,t+95000000ULL,drive,slide,turn};
    };
    auto first=first_axes();
    CHECK(send(first,ref)=="MOTION_DENIED"); // no scoped evidence
    test_policy.evidence_until=tick()+1000000000ULL; // TEST fact, not production
    CHECK(send(first,ref)=="MOTION_DENIED"); // denied first AXES consumed
    auto g2=first_axes();
    auto old_source=ref; old_source.control_stream="retired";
    CHECK(send(g2,old_source)=="MOTION_CONTEXT_FENCE");
    old_source=ref; old_source.credential="retired";
    CHECK(send(g2,old_source)=="MOTION_CONTEXT_FENCE");
    auto wrong=g2; wrong.context.epoch="old-generation";
    CHECK(send(wrong,ref)=="MOTION_CONTEXT_FENCE");
    auto expired=g2; expired.deadline=expired.issued;
    CHECK(send(expired,ref)=="MOTION_TIME_FENCE");
    auto future=g2; future.issued+=100000000ULL; future.gesture=future.issued;
    future.deadline=future.issued+95000000ULL;
    CHECK(send(future,ref)=="MOTION_TIME_FENCE");
    auto oversized=g2; oversized.deadline=oversized.issued+MotionLane::ttl+1;
    CHECK(send(oversized,ref)=="MOTION_TIME_FENCE");
    auto zero=g2;zero.drive=zero.slide=zero.turn=0;
    CHECK(send(zero,ref)=="INVALID_MOTION_AXES");
    CHECK(send(g2,ref)=="ADMITTED");
    CHECK(send(g2,ref)=="MOTION_DENIED"); // sequence replay
    await_ingress([&]{std::lock_guard<std::mutex> l(ingress_state.mutex);return ingress_state.drive==1;});
    auto release=sample(g2.gesture,2,0,0,0);release.release=true;
    CHECK(send(release,ref)=="ADMITTED");
    CHECK(send(sample(g2.gesture,3,1,0,0),ref)=="MOTION_DENIED");
    await_ingress([&]{std::lock_guard<std::mutex> l(ingress_state.mutex);return ingress_state.neutral==1;});
    auto g3=first_axes();g3.drive=g3.turn=0;g3.slide=0.5;
    CHECK(send(g3,ref)=="ADMITTED");
    CHECK(apply(OwnershipAction::Lost)=="OK");
    CHECK(!ownership.matches_motion_source(ref,grant.context,tick()));
    ingress.advance(ownership.authority(tick()),test_policy,tick());
    CHECK(send(sample(g3.gesture,2,1,0,0),ref)=="MOTION_CONTEXT_FENCE");
    await_ingress([&]{return ingress.settled(tick());});
    ingress.close(tick());
    // New contract: first nonzero AXES, separate scoped RELEASE. A lost
    // release-before-AXES ordering is retired, not a delayed movement.
    FixtureState repeat_state;
    MotionOwner repeat("sch","target",[&]{return std::make_unique<Port>(repeat_state);});
    MotionPolicy repeat_policy=policy;
    repeat_policy.evidence_until=tick()+10000000000ULL;
    auto repeat_authority=old;
    unsigned fact_reads=0;
    auto read_repeat_facts=[&] {
        ++fact_reads;
        return std::pair{repeat_authority,repeat_policy};
    };
    auto repeat_wait=[&](auto predicate) {
        auto end=std::chrono::steady_clock::now()+500ms;
        while(!predicate()) {
            CHECK(std::chrono::steady_clock::now()<end);
            repeat.advance_background(tick(),read_repeat_facts);
            std::this_thread::sleep_for(1ms);
        }
    };
    repeat_wait([&]{return repeat.settled(tick());});
    auto send_new=[&](std::uint64_t g,std::uint64_t sequence,bool release,bool current=true) {
        const auto t=tick();
        MotionInput request{old.context,g,sequence,t,t+95000000ULL,
            release?0.0:0.5,release?0.0:-0.5,release?0.0:0.25,release};
        return std::string(admit_motion_input(repeat,request,old,repeat_policy,current,t));
    };
    // Fully idle ticks must retain status refresh without reading authority.
    unsigned initial_status;
    {std::lock_guard<std::mutex> l(repeat_state.mutex);initial_status=repeat_state.status;}
    repeat_wait([&]{std::lock_guard<std::mutex> l(repeat_state.mutex);return repeat_state.status>initial_status;});
    for (unsigned n=0;n<1000;++n) repeat.advance_background(tick(),read_repeat_facts);
    CHECK(fact_reads==0);
    {
        std::lock_guard<std::mutex> l(repeat_state.mutex);
        CHECK(repeat_state.arm==0 && repeat_state.drive==0 && repeat_state.stop==0);
    }
    // Idle background optimisation cannot bypass fresh admission policy.
    repeat_policy.inhibited=true;
    CHECK(send_new(tick(),1,false)=="MOTION_DENIED");
    repeat_policy.inhibited=false;
    auto canceled=tick();
    CHECK(send_new(canceled,2,true)=="ADMITTED");
    CHECK(send_new(canceled,1,false)=="MOTION_DENIED");
    std::uint64_t previous=0;
    for (unsigned n=1;n<=30;++n) {
        auto g=tick();
        CHECK(send_new(g,1,false)=="ADMITTED");
        if(previous) CHECK(send_new(previous,99,true)=="ADMITTED");
        CHECK(send_new(g,2,true,false)=="MOTION_CONTEXT_FENCE");
        repeat_wait([&]{std::lock_guard<std::mutex> l(repeat_state.mutex);return repeat_state.drive==n;});
        auto before=fact_reads;
        repeat.advance_background(tick(),read_repeat_facts);
        CHECK(fact_reads==before+1);
        CHECK(send_new(g,2,true)=="ADMITTED");
        CHECK(send_new(g,3,false)=="MOTION_DENIED");
        repeat_wait([&]{std::lock_guard<std::mutex> l(repeat_state.mutex);return repeat_state.neutral==n;});
        CHECK(!repeat.settled(tick())); // zero admission is not disabled standstill
        before=fact_reads;
        repeat.advance_background(tick(),read_repeat_facts);
        CHECK(fact_reads==before+1); // retained Neutral still requires fresh policy
        previous=g;
    }
    {
        std::lock_guard<std::mutex> l(repeat_state.mutex);
        CHECK(repeat_state.arm==1 && repeat_state.drive==30 && repeat_state.stop==0);
    }
    // Authority loss even after neutral must disarm the retained enabled path.
    {std::lock_guard<std::mutex> l(repeat_state.mutex);repeat_state.confirm=false;}
    repeat_authority={};
    auto before=fact_reads;
    repeat.advance_background(tick(),read_repeat_facts);
    CHECK(fact_reads==before+1);
    repeat_wait([&]{std::lock_guard<std::mutex> l(repeat_state.mutex);return repeat_state.stop>=1;});
    CHECK(!repeat.settled(tick()));
    for (unsigned n=0;n<1000;++n) repeat.advance_background(tick(),read_repeat_facts);
    CHECK(fact_reads==before+1); // unresolved STOP does not need permission to finish
    {std::lock_guard<std::mutex> l(repeat_state.mutex);repeat_state.confirm=true;}
    repeat_wait([&]{return repeat.settled(tick());});
    CHECK(fact_reads==before+1);
    {std::lock_guard<std::mutex> l(repeat_state.mutex);CHECK(repeat_state.stop>=1 && !repeat_state.enabled);}
    repeat_authority=old;
    auto next=tick();
    CHECK(send_new(next,1,false)=="ADMITTED");
    repeat_wait([&]{std::lock_guard<std::mutex> l(repeat_state.mutex);return repeat_state.drive==31;});
    // A changed maintenance/policy fence must still stop active motion.
    before=fact_reads;
    repeat_policy.inhibited=true;
    repeat.advance_background(tick(),read_repeat_facts);
    CHECK(fact_reads==before+1);
    repeat_wait([&]{return repeat.settled(tick());});
    repeat_policy.inhibited=false;
    CHECK(send_new(next,2,false)=="MOTION_DENIED"); // no replay on fence clearance
    repeat.close(tick());
    std::cout<<"SCH background: idle status and unresolved STOP without authority reads; active/retained policy fences PASS\n";
    // Actual fault remains visible until an authorised explicit reset; native
    // stopped recovery can clear the STOP fence without claiming maintenance-ready.
    FixtureState fault_state;
    MotionOwner recovery("sch","target",[&]{return std::make_unique<Port>(fault_state);});
    MotionPolicy rp=policy; rp.evidence_until=tick()+10000000000ULL;
    const auto ra=old;
    auto recovery_wait=[&](auto predicate) {
        auto end=std::chrono::steady_clock::now()+1s;
        while(!predicate()) {
            CHECK(std::chrono::steady_clock::now()<end);
            recovery.advance(ra,rp,tick());std::this_thread::sleep_for(1ms);
        }
    };
    auto try_axes=[&](std::uint64_t g,const Authority& auth=Authority{}) {
        auto t=tick();
        return recovery.axes({ra.context,g,1,t,t+95000000ULL,0.5,0,0},
                             auth.role==Role::None?ra:auth,rp,t);
    };
    recovery_wait([&]{return recovery.settled(tick());});
    {std::lock_guard<std::mutex> l(fault_state.mutex);fault_state.fail_drive=true;fault_state.confirm=false;}
    auto before_fault=tick(); CHECK(try_axes(before_fault));
    recovery_wait([&]{auto v=recovery.snapshot(tick()).bridge;return v.fault && v.stop_required;});
    auto denied=tick(); CHECK(!try_axes(denied));
    CHECK(recovery.configuration_idle(tick())); // configuration has no motion permit
    {std::lock_guard<std::mutex> l(fault_state.mutex);fault_state.recovered=true;fault_state.confirm=true;fault_state.fresh=false;}
    recovery.advance(ra,rp,tick());
    std::this_thread::sleep_for(60ms);
    recovery.advance(ra,rp,tick());
    // Current command receipt permits explicit reset despite stale encoder data.
    recovery_wait([&]{return recovery.snapshot(tick()).bridge.rearm_available;});
    CHECK(!try_axes(tick())); // still fault latched until deliberate reset
    auto rt=tick();
    recovery.advance(ra,rp,tick()); // reconcile lane STOP fence, no automatic Arm
    CHECK(!recovery.settled(tick()));
    CHECK(recovery.snapshot(tick()).bridge.fault);
    {std::lock_guard<std::mutex> l(fault_state.mutex);CHECK(fault_state.arm==1 && fault_state.drive==0);}
    CHECK(!try_axes(denied)); // denied before recovery
    auto observer=ra;observer.role=Role::Observer;
    CHECK(!try_axes(tick(),observer));
    rt=tick(); CHECK(!recovery.reset_fault(ra.context,observer,rp,rt+95000000ULL,rt));
    rp.evidence_until=0; CHECK(!try_axes(tick())); // missing SSM still denies
    rt=tick(); CHECK(!recovery.reset_fault(ra.context,ra,rp,rt+95000000ULL,rt));
    rp.evidence_until=tick()+10000000000ULL;
    CHECK(!try_axes(tick())); // genuine fault cannot be cleared by a gesture
    rt=tick(); CHECK(!recovery.reset_fault(ra.context,ra,rp,rt,rt));
    rt=tick(); CHECK(recovery.reset_fault(ra.context,ra,rp,rt+95000000ULL,rt));
    recovery_wait([&]{return !recovery.snapshot(tick()).bridge.fault;});
    CHECK(!recovery.settled(tick())); // stale encoder diagnostic does not certify physical stop
    {std::lock_guard<std::mutex> l(fault_state.mutex);
        CHECK(fault_state.reset==1 && fault_state.arm==1 && fault_state.drive==0 && !fault_state.enabled);}
    CHECK(!recovery.axes({ra.context,rt-1,1,rt-1,rt+95000000ULL,0.5,0,0},ra,rp,tick()));
    const auto reset_fence=recovery.snapshot(tick()).bridge.reset_fence;
    CHECK(reset_fence>=rt);
    CHECK(!recovery.axes({ra.context,reset_fence,1,reset_fence,reset_fence+95000000ULL,0.5,0,0},ra,rp,tick()));
    CHECK(try_axes(tick()));
    recovery_wait([&]{std::lock_guard<std::mutex> l(fault_state.mutex);return fault_state.arm==2 && fault_state.drive==1;});
    CHECK(!recovery.snapshot(tick()).bridge.fault);
    recovery.protect(tick()); recovery_wait([&]{return !recovery.snapshot(tick()).bridge.stop_required;});
    CHECK(!recovery.settled(tick()));
    {std::lock_guard<std::mutex> l(fault_state.mutex);fault_state.fresh=true;}
    recovery_wait([&]{return recovery.settled(tick());});
    recovery.close(tick());
    std::cout<<"SCH genuine fault: explicit authorised reset, fresh stopped proof, separate new gesture, no automatic Enable PASS\n";
    std::cout<<"SCH atomic first AXES / scoped RELEASE: 30 cycles, one Arm, no STOP between gestures; old release and release-before-AXES fenced PASS\n";
    std::cout<<"SCH Motion typed ingress: real Ownership + fake port, context, expiry, replay, release/loss PASS\n";
    std::cout<<"SCH MotionOwner: deny-only current evidence, dispatch, ownership/SSM loss, fresh maintenance guard, no replay, idle protection PASS\n";
}

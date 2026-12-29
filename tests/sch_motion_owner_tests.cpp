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
    unsigned arm=0,drive=0,stop=0;
};
class Port final:public MotionBridgePort {
    FixtureState& s_;
public:
    explicit Port(FixtureState& s):s_(s){}
    BridgeReply exchange(const BridgeCall& c,int timeout) override {
        CHECK(timeout==20);
        std::lock_guard<std::mutex> l(s_.mutex);
        if(c.kind==BridgeKind::Arm){++s_.arm;s_.phase=BridgePhase::Armed;}
        if(c.kind==BridgeKind::Setpoint)++s_.drive;
        if(c.kind==BridgeKind::Stop){++s_.stop;s_.phase=BridgePhase::Idle;s_.stopped=tick();}
        const bool idle=s_.phase==BridgePhase::Idle;
        return {true,{"target",s_.phase,true,true,true,!idle,s_.fresh,idle&&s_.confirm,
            s_.fresh?tick():tick()-200000000ULL,idle?s_.stopped:0,idle?s_.stopped:0}};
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
        return std::string(admit_motion_input(ingress,"sch",input,current,test_policy,
            ownership.matches_motion_source(source,input.context,t),t));
    };
    auto begin=[&]{
        const auto t=tick();
        return MotionInput{grant.context,t,0,t,t+95000000ULL,true};
    };
    auto sample=[&](std::uint64_t g,std::uint64_t seq,double drive,double slide,double turn){
        const auto t=tick();
        return MotionInput{grant.context,g,seq,t,t+95000000ULL,false,drive,slide,turn};
    };
    auto first=begin();
    CHECK(send(first,ref)=="MOTION_DENIED"); // no scoped evidence
    test_policy.evidence_until=tick()+1000000000ULL; // TEST fact, not production
    CHECK(send(first,ref)=="MOTION_DENIED"); // denied BEGIN consumed
    auto g2=begin();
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
    CHECK(send(g2,ref)=="ADMITTED");
    auto axes=sample(g2.gesture,1,0.5,-0.5,0.25);
    CHECK(send(axes,ref)=="ADMITTED");
    CHECK(send(axes,ref)=="MOTION_DENIED"); // sequence replay
    await_ingress([&]{std::lock_guard<std::mutex> l(ingress_state.mutex);return ingress_state.drive==1;});
    auto release=sample(g2.gesture,2,0,0,0);
    CHECK(send(release,ref)=="ADMITTED");
    CHECK(send(sample(g2.gesture,3,1,0,0),ref)=="MOTION_DENIED");
    await_ingress([&]{return ingress.settled(tick());});
    auto g3=begin(); CHECK(send(g3,ref)=="ADMITTED");
    CHECK(send(sample(g3.gesture,1,0,0.5,0),ref)=="ADMITTED");
    CHECK(apply(OwnershipAction::Lost)=="OK");
    CHECK(!ownership.matches_motion_source(ref,grant.context,tick()));
    ingress.advance(ownership.authority(tick()),test_policy,tick());
    CHECK(send(sample(g3.gesture,2,1,0,0),ref)=="MOTION_CONTEXT_FENCE");
    await_ingress([&]{return ingress.settled(tick());});
    ingress.close(tick());
    std::cout<<"SCH Motion typed ingress: real Ownership + fake port, context, expiry, replay, release/loss PASS\n";
    std::cout<<"SCH MotionOwner: deny-only current evidence, dispatch, ownership/SSM loss, fresh maintenance guard, no replay, idle protection PASS\n";
}

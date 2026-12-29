#include "motion_owner.hpp"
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
    {std::lock_guard<std::mutex> l(s.mutex);s.confirm=false;}
    auto old=a;a={}; // ownership loss
    owner.advance(a,policy,tick());
    wait([&]{std::lock_guard<std::mutex> l(s.mutex);return s.stop==1;});
    CHECK(!owner.settled(tick()));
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
    {std::lock_guard<std::mutex> l(s.mutex);s.fresh=true;}
    wait([&]{return owner.settled(tick());});
    owner.close(tick());
    std::cout<<"SCH MotionOwner: deny-only current evidence, dispatch, ownership/SSM loss, fresh maintenance guard, no replay, idle protection PASS\n";
}

#include "motion_lane.hpp"
#include "ownership.hpp"
#include <iostream>
#include <cstdlib>
using namespace yorik::sch;
#define CHECK(...) do { if (!(__VA_ARGS__)) { std::cerr << "FAIL line " << __LINE__ << ": " << #__VA_ARGS__ << '\n'; std::exit(1); } } while(false)
int main() {
    constexpr Ns ms=1000000,t=100000000000ULL;
    unsigned id=0; Ownership owner([&]{return "id-"+std::to_string(++id);});
    SessionRef ref{"ins","cred","state","control"};
    uint64_t owner_seq=0;
    auto event=[&](OwnershipAction action,Ns now) {
        auto view=owner.view(now);
        OwnershipEvent e{}; e.action=action; e.sequence=++owner_seq; e.observed=now;
        e.ref=ref; e.generation=view.generation; e.lease=view.lease;
        e.role=Role::Inspector; e.expires=now+session_duration;
        CHECK(owner.apply(e,now)=="OK");
    };
    event(OwnershipAction::Register,t); event(OwnershipAction::Bind,t);
    event(OwnershipAction::Synchronize,t);
    auto a=owner.authority(t); CHECK(a.role==Role::Inspector);
    MotionLane lane("sch-1");
    MotionConditions c; c.instance="motion-1"; c.manual=true; c.ready=true;
    c.standstill=true; c.inhibited=false; c.limits={0.25,0.65,30};
    MotionGesture g{"sch-1",a.context,1,t,t+80*ms};
    // Current deny-only SSM cannot create a motion permit.
    CHECK(!lane.begin(g,a,c,t));
    // Synthetic scoped evidence used only for positive source tests.
    c.evidence_until=t+500*ms;
    auto observer=a; observer.role=Role::Observer;
    CHECK(!lane.begin(g,observer,c,t));
    auto wrong=g; wrong.sch_generation="retired";
    CHECK(!lane.begin(wrong,a,c,t));
    CHECK(!lane.begin(g,a,c,t)); // denied BEGIN cannot become an arm after recovery
    g.sequence=2; CHECK(lane.begin(g,a,c,t));
    MotionIntent i{a.context,2,1,t+10*ms,t+70*ms,1,0,0};
    CHECK(lane.offer(i,a,c,t+10*ms));
    i.sequence=2; i.issued=t+20*ms; i.deadline=t+90*ms; i.drive=0; i.slide=1;
    CHECK(lane.offer(i,a,c,t+20*ms));
    CHECK(!lane.take(a,c,t+21*ms));
    auto arm=lane.take_arm(a,c,t+21*ms);
    CHECK(arm && arm->gesture==2 && arm->deadline==t+80*ms);
    CHECK(!lane.take_arm(a,c,t+21*ms));
    auto d=lane.take(a,c,t+21*ms);
    CHECK(d && d->sequence==2 && d->gesture==2 && d->deadline==t+90*ms && d->target.vy==0.125);
    CHECK(!lane.take(a,c,t+22*ms));
    CHECK(!lane.offer(i,a,c,t+23*ms));
    c.evidence_until=t+50*ms;
    lane.advance(a,c,t+50*ms); CHECK(!lane.active() && lane.stop_required());
    CHECK(!lane.confirm_stop("motion-1",true,t,t+49*ms,t+55*ms)); // measurement predates local fence
    CHECK(!lane.confirm_stop("old",true,t+50*ms,t+55*ms,t+55*ms));
    CHECK(!lane.confirm_stop("motion-1",false,t+50*ms,t+55*ms,t+55*ms));
    CHECK(lane.confirm_stop("motion-1",true,t+50*ms,t+55*ms,t+55*ms));
    c.evidence_until=t+500*ms;
    CHECK(!lane.begin(g,a,c,t+55*ms)); // old gesture even though it has time left
    g.sequence=3; g.issued=t+52*ms; g.deadline=t+130*ms;
    CHECK(lane.begin(g,a,c,t+55*ms));
    i.gesture=3; i.sequence=1; i.issued=t+60*ms; i.deadline=t+140*ms;
    CHECK(lane.offer(i,a,c,t+60*ms));
    event(OwnershipAction::Lost,t+61*ms);
    auto lost=owner.authority(t+61*ms);
    CHECK(!lane.take(lost,c,t+61*ms) && lane.stop_required() && !lane.active());
    CHECK(!lane.begin(g,a,c,t+62*ms)); // unresolved physical stop fence
    CHECK(lane.confirm_stop("motion-1",true,t+61*ms,t+65*ms,t+65*ms));
    CHECK(!lane.begin(g,lost,c,t+66*ms));
    // Deadline clipping and latest slot independent of any physical hardware.
    MotionLane other("sch-2"); g.sch_generation="sch-2"; g.sequence=3;
    g.issued=t+70*ms; g.deadline=t+150*ms;
    c.evidence_until=t+120*ms;
    CHECK(other.begin(g,a,c,t+70*ms)); // synthetic isolated authority snapshot
    i.gesture=3; i.sequence=1; i.issued=t+80*ms; i.deadline=t+160*ms;
    CHECK(other.offer(i,a,c,t+80*ms));
    arm=other.take_arm(a,c,t+81*ms);
    CHECK(arm && arm->deadline==t+120*ms);
    d=other.take(a,c,t+81*ms);
    CHECK(d && d->deadline==t+120*ms);
    CHECK(d->input_sequence==1 && d->issued==t+80*ms &&
          d->input_deadline==t+160*ms && d->admitted_at==t+80*ms);
    other.advance(a,c,t+120*ms); CHECK(other.stop_required());
    MotionLane protection("sch-3"); g.sch_generation="sch-3"; g.sequence=4;
    g.issued=t+130*ms; g.deadline=t+210*ms; c.evidence_until=t+500*ms;
    protection.revoke(t+135*ms);
    CHECK(!protection.begin(g,a,c,t+140*ms)); // delayed pre-protection BEGIN
    g.sequence=5; g.issued=t+141*ms; g.deadline=t+220*ms;
    c.inhibited=true; CHECK(!protection.begin(g,a,c,t+141*ms));
    c.inhibited=false; CHECK(!protection.begin(g,a,c,t+141*ms));
    g.sequence=6; CHECK(protection.begin(g,a,c,t+141*ms));
    i.gesture=6; i.sequence=1; i.issued=t+150*ms; i.deadline=t+230*ms;
    CHECK(protection.offer(i,a,c,t+150*ms));
    i.sequence=2; i.drive=i.slide=i.turn=0;
    CHECK(protection.offer(i,a,c,t+151*ms));
    CHECK(!protection.take(a,c,t+152*ms) && protection.stop_required());
    std::cout << "SCH motion lane: live Ownership loss, deny-only fence, latest-value, no replay, expiry, post-STOP evidence PASS\n";
}

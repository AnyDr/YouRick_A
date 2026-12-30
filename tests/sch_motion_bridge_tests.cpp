#include "motion_bridge.hpp"
#include <iostream>
#include <cstdlib>
#include <sstream>
using namespace yorik::sch;
using namespace std::chrono_literals;
#define CHECK(...) do { if (!(__VA_ARGS__)) { std::cerr << "FAIL line " << __LINE__ << ": " << #__VA_ARGS__ << '\n'; std::exit(1); } } while(false)
Ns tick() { return yorik::logger::observed_now(); }
template<class F> void await(F f) {
    auto end=std::chrono::steady_clock::now()+1s;
    while (!f()) {
        CHECK(std::chrono::steady_clock::now()<end);
        std::this_thread::sleep_for(1ms);
    }
}
struct Fake {
    std::mutex mutex;
    std::vector<BridgeCall> calls;
    bool hold=false, release=false, fail=false, confirm=true, enabled=false;
    bool expire_on_setpoint=false, earlier_stop=false, lose_drive_receipt=false, genuine_fault=false;
    bool persistent_fault=false, deny_reset=false, lose_reset_reply=false;
    BridgePhase phase=BridgePhase::Idle;
    Ns stop_stamp=tick();
};
class Port final:public MotionBridgePort {
    Fake& f_;
public:
    explicit Port(Fake& f):f_(f) {}
    BridgeReply exchange(const BridgeCall& c,int timeout) override {
        CHECK(timeout==20);
        std::unique_lock<std::mutex> l(f_.mutex);
        f_.calls.push_back(c);
        if (f_.fail) throw std::runtime_error("transport lost");
        if (c.kind==BridgeKind::ResetFault) {
            CHECK(f_.persistent_fault && !f_.enabled);
            CHECK(c.reset_deadline>tick());
            if (f_.deny_reset)
                return {false,{"motion",BridgePhase::Fault,false,true,true,false,true,true,
                    tick(),f_.stop_stamp,f_.stop_stamp,false,true,f_.stop_stamp}};
            f_.persistent_fault=false; f_.phase=BridgePhase::Idle;
            if (f_.lose_reset_reply) {
                f_.lose_reset_reply=false;
                throw std::runtime_error("executed reset; lost receipt");
            }
        }
        if (c.kind==BridgeKind::Arm) {f_.phase=BridgePhase::Enabling;f_.enabled=true;}
        if (c.kind==BridgeKind::Status && f_.phase==BridgePhase::Enabling) f_.phase=BridgePhase::Armed;
        if (c.kind==BridgeKind::Setpoint && f_.hold) {
            l.unlock();
            auto until=std::chrono::steady_clock::now()+20ms;
            while (std::chrono::steady_clock::now()<until) {
                {std::lock_guard<std::mutex> g(f_.mutex); if (f_.release) break;}
                std::this_thread::sleep_for(1ms);
            }
            l.lock();
        }
        if (c.kind==BridgeKind::Setpoint) {
            f_.phase=BridgePhase::Armed;
            if (f_.lose_drive_receipt) {
                f_.lose_drive_receipt=false;
                throw std::runtime_error("executed setpoint; lost receipt");
            }
            if (f_.genuine_fault) {
                f_.genuine_fault=false; f_.phase=BridgePhase::Fault; f_.enabled=false;
                return {false,{"motion",f_.phase,false,true,false,false,false,false,0,0,0}};
            }
        }
        if (c.kind==BridgeKind::Setpoint && f_.expire_on_setpoint) {
            f_.expire_on_setpoint=false; f_.earlier_stop=true;
            f_.phase=BridgePhase::Stopping; f_.enabled=false; f_.stop_stamp=tick();
            return {false,{"motion",f_.phase,true,true,true,false,true,false,tick(),0,f_.stop_stamp}};
        }
        if (c.kind==BridgeKind::Neutral) f_.phase=BridgePhase::Idle;
        if (c.kind==BridgeKind::Stop) {
            f_.phase=f_.persistent_fault?BridgePhase::Fault:BridgePhase::Idle; f_.enabled=false;
            if (!f_.earlier_stop) f_.stop_stamp=tick();
        }
        bool idle=f_.phase==BridgePhase::Idle;
        const bool observed=(idle || f_.persistent_fault) && !f_.enabled && f_.confirm;
        return {true,{"motion",f_.phase,!f_.persistent_fault,true,true,f_.enabled && f_.phase!=BridgePhase::Enabling,
            true,observed,tick(),observed?f_.stop_stamp:0,observed?f_.stop_stamp:0,
            false,f_.persistent_fault&&observed,observed?f_.stop_stamp:0}};
    }
};
MotionDispatch command(unsigned n,unsigned g) {
    return {"motion",n,g,tick()+95000000ULL,{0.1,0,0},{0.2,0.5,30}};
}
int main() {
    Fake f;
    MotionBridge b("motion",[&]{return std::make_unique<Port>(f);});
    await([&]{return b.view().evidence.stop_observed;});
    CHECK(b.post_arm({"motion",1,tick()+95000000ULL}));
    CHECK(b.post_setpoint(command(1,1)));
    CHECK(b.post_setpoint(command(2,1)));
    await([&]{std::lock_guard<std::mutex> l(f.mutex); return !f.calls.empty() &&
        f.calls.back().kind==BridgeKind::Setpoint && f.calls.back().setpoint.sequence==2;});
    {std::lock_guard<std::mutex> l(f.mutex); f.hold=true; f.confirm=false;}
    CHECK(b.post_setpoint(command(3,1)));
    await([&]{std::lock_guard<std::mutex> l(f.mutex); return f.calls.back().kind==BridgeKind::Setpoint && f.calls.back().setpoint.sequence==3;});
    CHECK(b.post_setpoint(command(4,1)));
    CHECK(b.post_setpoint(command(5,1)));
    b.post_stop();
    CHECK(b.view().stop_required && !b.view().active);
    CHECK(!b.post_setpoint(command(6,1)));
    {std::lock_guard<std::mutex> l(f.mutex); f.release=true;}
    await([&]{std::lock_guard<std::mutex> l(f.mutex);
        for(auto& c:f.calls) if(c.kind==BridgeKind::Stop) return true;
        return false;});
    CHECK(b.view().stop_required);
    CHECK(!b.post_arm({"motion",2,tick()+95000000ULL}));
    {std::lock_guard<std::mutex> l(f.mutex); f.confirm=true;}
    await([&]{return !b.view().stop_required;});
    {std::lock_guard<std::mutex> l(f.mutex);
     std::uint64_t prev=0; for(auto& c:f.calls) {
        if(c.kind!=BridgeKind::Status) {CHECK(c.control_sequence>prev);prev=c.control_sequence;}
        if(c.kind==BridgeKind::Setpoint) CHECK(c.setpoint.sequence==2 || c.setpoint.sequence==3);
     }}
    CHECK(!b.post_arm({"motion",1,tick()+95000000ULL}));
    CHECK(b.post_arm({"motion",2,tick()+45000000ULL}));
    await([&]{return !b.view().active;}); // source expiry, no replay
    await([&]{return !b.view().stop_required;});
    CHECK(!b.post_arm({"motion",2,tick()+95000000ULL}));
    {std::lock_guard<std::mutex> l(f.mutex); f.fail=true;}
    b.request_status();
    await([&]{return b.view().fault;});
    CHECK(b.view().stop_required);
    CHECK(!b.post_arm({"motion",3,tick()+95000000ULL}));
    b.close();
    // Replacement reaches the target before the old expiry, but its
    // admitted receipt crosses that old deadline. The new deadline remains
    // binding and expiry must still stop the gesture.
    std::ostringstream timing;
    auto* previous_log=std::clog.rdbuf(timing.rdbuf());
    Fake delayed;
    MotionBridge replacement("motion",[&]{return std::make_unique<Port>(delayed);});
    await([&]{return replacement.view().evidence.stop_observed;});
    CHECK(replacement.post_arm({"motion",1,tick()+95000000ULL}));
    await([&]{return replacement.view().evidence.phase==BridgePhase::Armed;});
    auto first=command(1,1); first.deadline=tick()+40000000ULL;
    CHECK(replacement.post_setpoint(first));
    await([&]{std::lock_guard<std::mutex> l(delayed.mutex);
        for(auto& c:delayed.calls) if(c.kind==BridgeKind::Setpoint) return true;
        return false;});
    while(tick()+15000000ULL<first.deadline) std::this_thread::sleep_for(1ms);
    {std::lock_guard<std::mutex> l(delayed.mutex); delayed.hold=true;}
    auto second=command(2,1);
    second.input_sequence=99; second.issued=second.deadline-MotionLane::ttl;
    second.input_deadline=second.deadline; second.admitted_at=tick();
    CHECK(replacement.post_setpoint(second));
    await([&]{std::lock_guard<std::mutex> l(delayed.mutex);
        for(auto& c:delayed.calls) if(c.kind==BridgeKind::Setpoint && c.setpoint.sequence==2) return true;
        return false;});
    await([&]{return replacement.view().evidence.measured>first.deadline;});
    CHECK(replacement.view().active && !replacement.view().fault);
    await([&]{return !replacement.view().active;});
    CHECK(tick()>=second.deadline);
    await([&]{return !replacement.view().stop_required;});
    replacement.close();
    std::clog.rdbuf(previous_log);
    const auto report=timing.str();
    CHECK(report.find("reason=CONFIRMED_DEADLINE")!=std::string::npos);
    CHECK(report.find("selected_sample=99")!=std::string::npos);
    CHECK(report.find("selected_deadline_ns="+std::to_string(second.deadline))!=std::string::npos);
    CHECK(report.find("MOTION_SCH_BRIDGE_END",report.find("MOTION_SCH_BRIDGE_END")+1)==std::string::npos);
    // Release during an in-flight Setpoint, then cancel an unopened next
    // gesture. Preserve the first neutral barrier before the third gesture.
    Fake rapid;
    MotionBridge quick("motion",[&]{return std::make_unique<Port>(rapid);});
    await([&]{return quick.view().evidence.stop_observed;});
    CHECK(quick.post_arm({"motion",1,tick()+95000000ULL,true}));
    CHECK(quick.post_setpoint(command(1,1)));
    await([&]{return quick.view().evidence.phase==BridgePhase::Armed;});
    {std::lock_guard<std::mutex> l(rapid.mutex);rapid.hold=true;}
    CHECK(quick.post_setpoint(command(2,1)));
    await([&]{std::lock_guard<std::mutex> l(rapid.mutex);
        return rapid.calls.back().kind==BridgeKind::Setpoint && rapid.calls.back().setpoint.sequence==2;});
    CHECK(quick.post_setpoint(command(3,1)));
    CHECK(quick.post_neutral({"motion",4,1}));
    CHECK(quick.post_arm({"motion",2,tick()+95000000ULL,true}));
    CHECK(quick.post_setpoint(command(5,2)));
    CHECK(quick.post_neutral({"motion",6,2}));
    CHECK(quick.post_arm({"motion",3,tick()+95000000ULL,true}));
    CHECK(quick.post_setpoint(command(7,3)));
    CHECK(!quick.post_neutral({"motion",8,1})); // stale release not the current gesture
    {std::lock_guard<std::mutex> l(rapid.mutex);rapid.release=true;}
    await([&]{std::lock_guard<std::mutex> l(rapid.mutex);
        for(auto& c:rapid.calls) if(c.kind==BridgeKind::Setpoint && c.setpoint.sequence==7) return true;
        return false;});
    {
        std::lock_guard<std::mutex> l(rapid.mutex);
        bool zero=false; unsigned arms=0;
        for(auto& c:rapid.calls) {
            if(c.kind==BridgeKind::Arm) ++arms;
            if(c.kind==BridgeKind::Neutral) {CHECK(c.neutral.gesture==1);zero=true;}
            if(c.kind==BridgeKind::Setpoint) {
                CHECK(c.setpoint.sequence!=3 && c.setpoint.sequence!=5);
                if(c.setpoint.sequence==7) CHECK(zero);
            }
        }
        CHECK(arms==1 && zero);
    }
    quick.post_stop();
    await([&]{return !quick.view().stop_required;});
    {std::lock_guard<std::mutex> l(rapid.mutex);rapid.fail=true;}
    quick.request_status();
    await([&]{return quick.view().fault && quick.view().stop_required;});
    CHECK(!quick.post_arm({"motion",4,tick()+95000000ULL,true}));
    {std::lock_guard<std::mutex> l(rapid.mutex);rapid.fail=false;}
    await([&]{return !quick.view().fault && !quick.view().stop_required;});
    {std::lock_guard<std::mutex> l(rapid.mutex);
     for(const auto& c:rapid.calls) if(c.kind==BridgeKind::Setpoint) CHECK(c.setpoint.sequence<=7);}
    CHECK(!quick.post_arm({"motion",3,tick()+95000000ULL,true}));
    quick.close();
    // Native watchdog may start STOP before receipt of SCH's STOP.
    // The existing fresh observed stop must not require a second physical stop.
    Fake expired;
    MotionBridge natural("motion",[&]{return std::make_unique<Port>(expired);});
    await([&]{return natural.view().evidence.stop_observed;});
    CHECK(natural.post_arm({"motion",1,tick()+95000000ULL,true}));
    {std::lock_guard<std::mutex> l(expired.mutex);expired.expire_on_setpoint=true;}
    CHECK(natural.post_setpoint(command(1,1)));
    await([&]{return !natural.view().active && !natural.view().stop_required;});
    CHECK(!natural.view().fault);
    CHECK(natural.post_arm({"motion",2,tick()+95000000ULL,true}));
    natural.post_stop();natural.close();
    Fake ambiguous;
    MotionBridge lost_receipt("motion",[&]{return std::make_unique<Port>(ambiguous);});
    await([&]{return lost_receipt.view().evidence.stop_observed;});
    {std::lock_guard<std::mutex> l(ambiguous.mutex);ambiguous.lose_drive_receipt=true;}
    CHECK(lost_receipt.post_arm({"motion",1,tick()+95000000ULL,true}));
    CHECK(lost_receipt.post_setpoint(command(1,1)));
    await([&]{return lost_receipt.view().fault;});
    await([&]{return !lost_receipt.view().fault && !lost_receipt.view().stop_required;});
    {std::lock_guard<std::mutex> l(ambiguous.mutex);unsigned drives=0,stops=0;
      for(const auto& c:ambiguous.calls) {
        drives+=c.kind==BridgeKind::Setpoint;
        stops+=c.kind==BridgeKind::Stop;
      }
      CHECK(drives==1 && stops==1);
    }
    CHECK(!lost_receipt.post_arm({"motion",1,tick()+95000000ULL,true}));
    CHECK(lost_receipt.post_arm({"motion",2,tick()+95000000ULL,true}));
    {std::lock_guard<std::mutex> l(ambiguous.mutex);ambiguous.genuine_fault=true;}
    CHECK(lost_receipt.post_setpoint(command(2,2)));
    await([&]{return lost_receipt.view().fault;});
    await([&]{return !lost_receipt.view().stop_required;});
    CHECK(lost_receipt.view().fault); // genuine fault is not an IPC rebind
    CHECK(!lost_receipt.post_arm({"motion",3,tick()+95000000ULL,true}));
    lost_receipt.close();
    // Explicit recovery uses the same worker. A delivered denial retains
    // FAULT, and an ambiguous reset is never retried. Only fresh healthy
    // disabled STOP evidence on the pinned target reconciles a lost reply.
    Fake reset;
    reset.persistent_fault=true; reset.phase=BridgePhase::Fault; reset.deny_reset=true;
    MotionBridge reset_bridge("motion",[&]{return std::make_unique<Port>(reset);});
    await([&]{return reset_bridge.view().rearm_available;});
    CHECK(!reset_bridge.post_arm({"motion",1,tick()+95000000ULL}));
    CHECK(!reset_bridge.post_reset_fault(tick()));
    CHECK(reset_bridge.post_reset_fault(tick()+95000000ULL));
    await([&]{std::lock_guard<std::mutex> l(reset.mutex);
        return !reset.calls.empty() && reset.calls.back().kind==BridgeKind::ResetFault;});
    await([&]{return !reset_bridge.view().reset_pending;});
    CHECK(reset_bridge.view().fault);
    {std::lock_guard<std::mutex> l(reset.mutex);reset.deny_reset=false;reset.lose_reset_reply=true;}
    reset_bridge.request_status();
    await([&]{return reset_bridge.view().rearm_available;});
    CHECK(reset_bridge.post_reset_fault(tick()+95000000ULL));
    await([&]{return reset_bridge.view().stop_required;});
    CHECK(!reset_bridge.post_arm({"motion",2,tick()+95000000ULL}));
    await([&]{const auto v=reset_bridge.view();return !v.fault && !v.stop_required && !v.reset_pending;});
    {std::lock_guard<std::mutex> l(reset.mutex);
        unsigned resets=0;
        for(const auto& call:reset.calls){
            CHECK(call.kind!=BridgeKind::Arm && call.kind!=BridgeKind::Setpoint);
            if(call.kind==BridgeKind::ResetFault) ++resets;
        }
        CHECK(resets==2 && !reset.enabled);
    }
    reset_bridge.close();
    std::cout<<"SCH Reset Fault denial and lost receipt: no retry, no Enable, observed disabled recovery PASS\n";
    std::cout<<"SCH bridge lost admitted receipt: no replay, fresh STOP, actual fault remains distinct PASS\n";
    std::cout<<"SCH bridge: in-flight Neutral priority, canceled gesture coalescence, bounded rebind, natural expiry without fault PASS\n";
    std::cout << "SCH motion bridge: latest slot, ordered arm, retained STOP, evidence fence, expiry, no actuation replay PASS\n";
}

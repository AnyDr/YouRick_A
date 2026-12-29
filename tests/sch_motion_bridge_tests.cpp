#include "motion_bridge.hpp"
#include <iostream>
#include <cstdlib>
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
    bool hold=false, release=false, fail=false, confirm=true;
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
        if (c.kind==BridgeKind::Arm) f_.phase=BridgePhase::Enabling;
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
        if (c.kind==BridgeKind::Stop) {f_.phase=BridgePhase::Idle; f_.stop_stamp=tick();}
        bool idle=f_.phase==BridgePhase::Idle;
        return {true,{"motion",f_.phase,true,true,true,!idle && f_.phase==BridgePhase::Armed,
            true,idle && f_.confirm,tick(),idle?f_.stop_stamp:0,idle?f_.stop_stamp:0}};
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
    std::cout << "SCH motion bridge: latest slot, ordered arm, retained STOP, evidence fence, expiry, no retry PASS\n";
}

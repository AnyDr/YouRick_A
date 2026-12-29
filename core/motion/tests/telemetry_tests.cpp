#include "telemetry.hpp"
#include <cmath>
#include <iostream>
#include <cstdlib>
using namespace yorik::motion;
using namespace std::chrono_literals;
#define CHECK(...) do { if (!(__VA_ARGS__)) {std::cerr<<"FAIL line "<<__LINE__<<": "<<#__VA_ARGS__<<'\n';std::exit(1);} } while(false)
struct Capture {
    std::mutex mutex;
    std::vector<std::pair<TelemetryGroup,MotionTelemetry>> seen;
    std::atomic<bool> fail{false};
};
class TestPort final:public TelemetryPort {
    Capture& capture_;
public:
    explicit TestPort(Capture& c):capture_(c){}
    void publish(TelemetryGroup g,const MotionTelemetry& t) override {
        if(capture_.fail) throw std::runtime_error("test fault");
        std::lock_guard<std::mutex> l(capture_.mutex);
        capture_.seen.emplace_back(g,t);
    }
};
template<class F> void await(F f){
    const auto end=Clock::now()+2s;
    while(!f()){CHECK(Clock::now()<end);std::this_thread::sleep_for(1ms);}
}
int main(){
    const auto t=Clock::now();
    MotionStatus status;status.adapter.running=true;
    auto& f=status.adapter.feedback;
    f.battery_fresh=true;f.battery_measured_at=t-40ms;
    f.latest.battery.has_data=true;f.latest.battery.percent=69;f.latest.battery.adc_value=11684;
    f.esc_fresh=f.encoder_valid=true;f.esc_measured_at=t-10ms;
    f.encoder_rpm=WheelRpm{15,15,15,15};
    auto p=project_telemetry(status,t);
    CHECK(p.battery && p.battery->value==69 && p.battery->measured==t-40ms);
    CHECK(p.velocity && std::abs(p.velocity->value.vx-0.0785398163)<1e-8 &&
          std::abs(p.velocity->value.vy)<1e-9 && std::abs(p.velocity->value.yaw)<1e-9);
    CHECK(p.velocity->measured==t-10ms);
    auto stale=current_telemetry(p,t+100ms);
    CHECK(stale.battery && !stale.velocity);
    CHECK(!current_telemetry(p,t+3s).battery);
    auto model=Mecanum(original_mecanum);
    const auto target=model.inverse({0,0.10,0},{0.25,1.0,100});
    CHECK(target);f.encoder_rpm=target->ideal_normalized;
    p=project_telemetry(status,t);
    CHECK(p.velocity && std::abs(p.velocity->value.vy-0.10)<1e-8 &&
          std::abs(p.velocity->value.vx)<1e-8);
    const auto spin=model.inverse({0,0,0.8},{0.25,1.0,100});
    CHECK(spin);f.encoder_rpm=spin->ideal_normalized;
    p=project_telemetry(status,t);
    CHECK(p.velocity && std::abs(p.velocity->value.yaw-0.8*180/3.14159265358979323846)<1e-8);
    f.latest.battery.percent=101;
    p=project_telemetry(status,t);CHECK(!p.battery && p.velocity);
    f.latest.battery.percent=0;p=project_telemetry(status,t);CHECK(p.battery && p.battery->value==0);
    f.esc_measured_at=t+1ms;p=project_telemetry(status,t);CHECK(!p.velocity && p.battery);
    status.adapter.running=false;p=project_telemetry(status,t);CHECK(!p.battery && !p.velocity);
    Capture capture;TelemetryPump pump([&]{return std::make_unique<TestPort>(capture);});
    const auto now=Clock::now();
    pump.offer({TimedMeasurement<double>{69,now},TimedMeasurement<Twist>{{0.1,0,0},now}});
    await([&]{std::lock_guard<std::mutex> l(capture.mutex);return capture.seen.size()>=2;});
    {
        std::lock_guard<std::mutex> l(capture.mutex);
        CHECK(capture.seen[0].first==TelemetryGroup::Battery && capture.seen[0].second.battery->measured==now);
        CHECK(capture.seen[1].first==TelemetryGroup::Velocity && capture.seen[1].second.velocity->measured==now);
    }
    await([&]{std::lock_guard<std::mutex> l(capture.mutex);return capture.seen.size()>=3;});
    {
        std::lock_guard<std::mutex> l(capture.mutex);
        CHECK(capture.seen[2].first==TelemetryGroup::Velocity && !capture.seen[2].second.velocity);
    }
    // Latest slot, no queue or replay across a publication failure.
    capture.fail=true;
    for(int j=0;j<1000;++j) pump.offer({});
    await([&]{return pump.failed();});pump.close();
    std::cout<<"Motion telemetry: independent SoC, encoder Drive/Slide/Yaw, raw timestamps, no fabricated zero, stale/future rejection PASS\n";
}

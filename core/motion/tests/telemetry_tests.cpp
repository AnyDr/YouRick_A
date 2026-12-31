#include "telemetry.hpp"
#include "ipc/telemetry_samples.hpp"
#include <set>
#include <string_view>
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
    f.latest.battery.current=-254;f.latest.battery.temperature=229;
    f.esc_fresh=f.encoder_valid=true;f.esc_measured_at=t-10ms;
    f.encoder_rpm=WheelRpm{15,15,15,15};
    f.coherent_esc=robomaster_can_controller::DataEsc{};
    f.coherent_esc->has_data=true; f.coherent_esc->speed={15,-14,-13,16};
    f.coherent_esc->angle={2,3,4,5};
    f.odometry_valid=true; f.encoder_pose=EncoderPose{0.1,0.2,0.3};
    f.imu_fresh=f.attitude_fresh=true;
    f.imu_measured_at=t-15ms;f.attitude_measured_at=t-20ms;
    f.latest.imu.has_data=true; f.latest.imu.acc_z=-1; f.latest.imu.gyro_y=0.5;
    f.latest.attitude.has_data=true; f.latest.attitude.roll=2; f.latest.attitude.pitch=-3;
    auto p=project_telemetry(status,t);
    CHECK(p.battery && p.battery->value.soc_percent==69 && p.battery->measured==t-40ms);
    CHECK(std::abs(p.battery->value.voltage_v-11.684)<1e-10);
    CHECK(std::abs(p.battery->value.current_a+0.254)<1e-10);
    CHECK(std::abs(p.battery->value.temperature_c-22.9)<1e-10);
    CHECK(std::abs(p.battery->value.signed_power_w-(11.684*-0.254))<1e-10);
    CHECK(p.wheels && p.wheels->measured==t-10ms && p.wheels->value.encoder_rpm==WheelRpm{15,15,15,15});
    CHECK(p.wheels->value.raw.speed==CommandRpm{15,-14,-13,16});
    CHECK(p.encoder_pose && p.encoder_pose->value.y==0.2);
    CHECK(p.imu && p.imu->measured==t-15ms && std::abs(p.imu->value.acceleration_mps2[2]+9.80665)<1e-8);
    CHECK(std::abs(p.imu->value.angular_velocity_degps[1]-0.5*180/3.14159265358979323846)<1e-10);
    CHECK(p.attitude && p.attitude->measured==t-20ms && p.attitude->value.pitch_deg==-3);
    CHECK(p.velocity && std::abs(p.velocity->value.vx-0.0785398163)<1e-8 &&
          std::abs(p.velocity->value.vy)<1e-9 && std::abs(p.velocity->value.yaw)<1e-9);
    CHECK(p.velocity->measured==t-10ms);
    using namespace yorik::sdh;
    using namespace yorik::motion::telemetry;
    auto b=battery_samples(p),v=velocity_samples(p),i=imu_samples(p),d=diagnostic_samples(p);
    CHECK(b.size()==5 && v.size()==9 && i.size()==9 && d.size()==1);
    for (const auto& group:groups) {
        const auto samples=group_samples(group.kind,p);
        CHECK(samples.size()==group.count);
        for (std::size_t n=0;n<samples.size();++n)
            CHECK(std::string_view(samples[n].id)==group.fields[n].id);
    }
    std::set<std::string> ids;
    for (const auto* group:{&b,&v,&i,&d})
        for (const auto& item:*group)
            CHECK(ids.insert(item.id).second && !item.value.absent() && item.provenance && item.measured!=Clock::time_point{});
    CHECK(std::get<double>(b[2].value.data)==-0.254 && b[4].provenance==Provenance::Calculated);
    CHECK(b[4].measured==t-40ms && v[3].measured==t-10ms);
    const auto& raw=std::get<Value::Object>(v[7].value.data);
    CHECK(std::get<std::int64_t>(std::get<Value::Object>(raw.at("FL").data).at("rpm_raw").data)==-14);
    CHECK(std::get<double>(v[4].value.data)==15);
    CHECK(std::get<double>(std::get<Value::Object>(v[8].value.data).at("yaw_rad").data)==0.3);
    CHECK(i[0].measured==t-15ms && i[6].measured==t-20ms);
    auto absent=current_telemetry(p,t+3s);
    for (const auto& group:{battery_samples(absent),velocity_samples(absent),imu_samples(absent),diagnostic_samples(absent)})
        for (const auto& item:group)
            CHECK(item.value.absent() && !item.provenance && item.measured==Clock::time_point{});
    MotionStatus offline;
    offline.phase=MotionPhase::Fault;offline.fault=MotionFault::Transport;
    offline.adapter.transport.tx_failures=2;
    offline.adapter.transport.tx_packets=max_safe_integer+1;
    auto unavailable=project_telemetry(offline,t);
    CHECK(!unavailable.battery && !unavailable.wheels && unavailable.observation);
    auto diagnostics=diagnostic_samples(unavailable);
    const auto& info=std::get<Value::Object>(diagnostics[0].value.data);
    CHECK(std::get<std::string>(info.at("fault").data)=="TRANSPORT");
    CHECK(!std::get<bool>(info.at("running").data));
    const auto& counts=std::get<Value::Object>(info.at("transport").data);
    CHECK(std::get<std::int64_t>(counts.at("tx_failures").data)==2 && !counts.count("tx_packets"));
    auto stale=current_telemetry(p,t+100ms);
    CHECK(stale.battery && !stale.velocity && !stale.wheels && !stale.encoder_pose && !stale.imu && !stale.attitude);
    CHECK(!current_telemetry(p,t+3s).battery);
    f.latest.battery.temperature=-50;f.latest.battery.current=0;
    p=project_telemetry(status,t); CHECK(p.battery && p.battery->value.temperature_c==-5 && p.battery->value.signed_power_w==0);
    f.odometry_valid=false; f.latest.imu.gyro_x=NAN; f.attitude_measured_at=t+1ms;
    p=project_telemetry(status,t);CHECK(p.wheels && !p.encoder_pose && !p.imu && !p.attitude && p.battery);
    auto model=Mecanum(original_mecanum);
    // Independent encoder wheel vectors (not generated by inverse).
    const double rpm=0.10*60/(3.14159265358979323846*original_mecanum.diameter_m);
    for (double direction:{-1.,1.}) {
        f.encoder_rpm=WheelRpm{-direction*rpm,direction*rpm,-direction*rpm,direction*rpm};
        p=project_telemetry(status,t);
        CHECK(p.velocity && std::abs(p.velocity->value.vy-direction*0.10)<1e-8 &&
              std::abs(p.velocity->value.vx)<1e-8 && std::abs(p.velocity->value.yaw)<1e-8);
    }
    const auto spin=model.inverse({0,0,0.8},{0.25,1.0,100});
    CHECK(spin);f.encoder_rpm=spin->ideal_normalized;
    p=project_telemetry(status,t);
    CHECK(p.velocity && std::abs(p.velocity->value.yaw-0.8*180/3.14159265358979323846)<1e-8);
    f.latest.battery.percent=101;
    p=project_telemetry(status,t);CHECK(!p.battery && p.velocity);
    f.latest.battery.percent=0;p=project_telemetry(status,t);CHECK(p.battery && p.battery->value.soc_percent==0);
    f.esc_measured_at=t+1ms;p=project_telemetry(status,t);CHECK(!p.velocity && p.battery);
    status.adapter.running=false;p=project_telemetry(status,t);CHECK(!p.battery && !p.velocity);
    Capture capture;TelemetryPump pump([&]{return std::make_unique<TestPort>(capture);});
    const auto now=Clock::now();
    MotionTelemetry offered;
    offered.battery=TimedMeasurement<BatteryMeasurement>{{69,11.684,-0.254,22.9,11.684*-0.254},now};
    offered.velocity=TimedMeasurement<Twist>{{0.1,0,0},now};
    pump.offer(offered);
    await([&]{std::lock_guard<std::mutex> l(capture.mutex);return capture.seen.size()>=4;});
    {
        std::lock_guard<std::mutex> l(capture.mutex);
        CHECK(capture.seen[0].first==TelemetryGroup::Battery && capture.seen[0].second.battery->measured==now);
        CHECK(capture.seen[1].first==TelemetryGroup::Velocity && capture.seen[1].second.velocity->measured==now);
        CHECK(capture.seen[2].first==TelemetryGroup::Imu && capture.seen[3].first==TelemetryGroup::Diagnostics);
    }
    await([&]{std::lock_guard<std::mutex> l(capture.mutex);return capture.seen.size()>=5;});
    {
        std::lock_guard<std::mutex> l(capture.mutex);
        CHECK(capture.seen[4].first==TelemetryGroup::Velocity && !capture.seen[4].second.velocity);
    }
    // Latest slot, no queue or replay across a publication failure.
    capture.fail=true;
    for(int j=0;j<1000;++j) pump.offer({});
    await([&]{return pump.failed();});pump.close();
    std::cout<<"Motion telemetry: battery units/sign, coherent wheels, encoder Drive/Slide/Yaw, independent IMU/attitude, raw timestamps, no fabricated zero, stale/future rejection PASS\n";
}

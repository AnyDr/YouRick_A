#include "sch_motion_port.hpp"
#include "../../sch/motion_owner.hpp"
#include <atomic>
#include <charconv>
#include <csignal>
#include <string_view>
#include <thread>
#include <cstdlib>
#include <iostream>
#include <sys/stat.h>
#include <unistd.h>

namespace motion=yorik::motion;
namespace sch=yorik::sch;
namespace ycl=yorik::ycl;
using namespace std::chrono_literals;
#define CHECK(...) do { if (!(__VA_ARGS__)) throw std::runtime_error("FAIL line "+std::to_string(__LINE__)+": "+#__VA_ARGS__); } while(false)

struct Counters {
    std::atomic<unsigned> arm{0},drive{0},stop{0},neutral{0};
    std::atomic<bool> feedback_lost{false};
};
// TEST port only: no DjiAdapter, CAN or actual hardware. Owner thread alone
// changes simulated feedback; only counters are observed by the test thread.
class Port final:public motion::MotionPort {
    Counters& counts_;
    bool running_=false,enabled_=false;
    std::optional<motion::Clock::time_point> stopped_;
public:
    explicit Port(Counters& c):counts_(c){}
    bool start() override {running_=true;return true;}
    void close() override {running_=false;}
    motion::AdapterView view() const override {
        motion::AdapterView v;
        v.running=running_; v.ready=running_ && !counts_.feedback_lost;
        v.enable_sent=v.enable_requested=enabled_;
        v.stop_admitted=v.standstill_after_stop=stopped_.has_value() && !enabled_;
        v.stop_requested_at=stopped_; v.stop_sent_at=stopped_;
        v.feedback.esc_fresh=v.ready;
        v.feedback.esc_measured_at=motion::Clock::now();
        v.feedback.stationary_since=stopped_;
        return v;
    }
    bool requestStop() override {++counts_.stop;enabled_=false;stopped_=motion::Clock::now();return true;}
    bool requestNeutral() override {if (!enabled_) return false; ++counts_.neutral; return true;}
    bool requestEnable(motion::Clock::time_point) override {++counts_.arm;enabled_=true;stopped_.reset();return true;}
    bool requestDisable() override {enabled_=false;return true;}
    bool commandWheels(const motion::CommandRpm&,motion::Clock::time_point) override {++counts_.drive;return true;}
};
namespace {
volatile std::sig_atomic_t serving=1;
void stop_server(int) { serving=0; }

int telemetry_server(char** argv) {
    // Separate-UID TEST endpoint. This port cannot use a CAN device.
    try {
        const std::string_view value(argv[3]);
        gid_t gid=0;
        const auto parsed=std::from_chars(value.data(),value.data()+value.size(),gid);
        CHECK(gid && parsed.ec==std::errc{} && parsed.ptr==value.data()+value.size());
        CHECK(getuid() && getgid() && gid!=getgid());
        CHECK(std::signal(SIGTERM,stop_server)!=SIG_ERR);
        Counters counts;
        motion::MotionService service(std::make_unique<Port>(counts));
        motion::MotionExecutor executor(service);
        motion::MotionEndpoint endpoint(executor,std::filesystem::path(argv[2])/"cmd.sock",
            {getuid(),gid},argv[4],argv[5],motion::EndpointMode::TelemetryOnly);
        CHECK(service.start(motion::Clock::now()));
        std::cout<<"MOTION_TEST_ENDPOINT_READY\n"<<std::flush;
        while(serving) endpoint.step();
        endpoint.close();service.close();
        CHECK(counts.arm==0 && counts.drive==0 && counts.neutral==0);
        std::cout<<"MOTION_TEST_NO_ACTUATION PASS\n"<<std::flush;
        return 0;
    } catch (const std::exception& e) {std::cerr<<e.what()<<'\n';return 1;}
}
}
int main(int argc,char** argv){
    if(argc==6 && std::string_view(argv[1])=="--telemetry-server") return telemetry_server(argv);
    // Shared YCL requires a root-owned, non-writable ancestor chain. The
    // supervisor supplies an isolated, precreated mode 2750 leaf under /run.
    // Standalone CTest cannot provision this; run the explicit qualification.
    if (argc!=2 || !getuid() || !getgid()) {
        std::cerr<<"Requires nonroot TEST principal and supervisor-provided leaf\n";return 77;
    }
    const std::filesystem::path leaf(argv[1]),socket=leaf/"cmd.sock";
    int result=1;
    try {
        const ycl::SharedAccess access{getuid(),getgid()};
        const auto sch_id=ycl::uuid4(),target=ycl::uuid4();
        Counters counts;
        std::atomic<bool> running{true},ready{false},failed{false};
        std::thread endpoint([&]{
            try {
                motion::MotionService service(std::make_unique<Port>(counts));
                motion::MotionExecutor executor(service);
                CHECK(service.start(motion::Clock::now()));
                executor.tick(motion::Clock::now());executor.tick(motion::Clock::now());
                motion::MotionEndpoint server(executor,socket,access,sch_id,target);
                ready=true;
                while(running)server.step();
                server.close();service.close();
            } catch(const std::exception& e){std::cerr<<e.what()<<'\n';failed=true;}
        });
        try {
            auto wait=[&](auto predicate,auto step){
                const auto end=motion::Clock::now()+2s;
                while(!predicate()){
                    CHECK(!failed && motion::Clock::now()<end);
                    step();std::this_thread::sleep_for(1ms);
                }
            };
            wait([&]{return ready.load();},[]{});
            sch::MotionOwner owner(sch_id,target,motion::make_sch_motion_port(socket,access,sch_id,target));
            sch::Authority a{};
            a.role=sch::Role::Inspector;a.context={"session","lease","epoch"};a.expires=ycl::monotonic_ns()+10000000000ULL;
            sch::MotionPolicy p;p.manual=true;p.inhibited=false;p.limits={0.25,0.65,30};
            auto step=[&]{owner.advance(a,p,ycl::monotonic_ns());};
            wait([&]{return owner.settled(ycl::monotonic_ns());},step);
            auto t=ycl::monotonic_ns();
            CHECK(!owner.begin({sch_id,a.context,1,t,t+95000000ULL},a,p,t));
            CHECK(counts.arm==0 && counts.drive==0 && counts.neutral==0);
            p.evidence_until=ycl::monotonic_ns()+10000000000ULL; // synthetic TEST only
            t=ycl::monotonic_ns();
            CHECK(owner.begin({sch_id,a.context,2,t,t+95000000ULL},a,p,t));
            t=ycl::monotonic_ns();
            CHECK(owner.offer({a.context,2,1,t,t+95000000ULL,0.5,0,0},a,p,t));
            wait([&]{return counts.drive==1;},step);
            CHECK(counts.arm==1);
            CHECK(owner.release(a.context,2,2,a,p,ycl::monotonic_ns()));
            wait([&]{return counts.neutral==1;},step);
            for(unsigned n=2;n<=30;++n) {
                t=ycl::monotonic_ns(); const auto gesture=t;
                CHECK(owner.axes({a.context,gesture,1,t,t+95000000ULL,0.5,0,0},a,p,t));
                wait([&]{return counts.drive==n;},step);
                CHECK(owner.release(a.context,gesture,2,a,p,ycl::monotonic_ns()));
                CHECK(!owner.axes({a.context,gesture,3,t,t+95000000ULL,0.5,0,0},a,p,ycl::monotonic_ns()));
                wait([&]{return counts.neutral==n;},step);
            }
            CHECK(counts.arm==1 && counts.drive==30 && counts.stop==1);
            // Genuine FEEDBACK fault while enabled Neutral. Normal telemetry
            // recovery alone may not re-arm; Reset Fault then a new gesture is required.
            counts.feedback_lost=true;
            wait([&]{return owner.snapshot(ycl::monotonic_ns()).bridge.fault;},step);
            t=ycl::monotonic_ns(); const auto denied=t;
            CHECK(!owner.axes({a.context,denied,1,t,t+95000000ULL,0.5,0,0},a,p,t));
            counts.feedback_lost=false;
            wait([&]{return owner.snapshot(ycl::monotonic_ns()).bridge.rearm_available;},step);
            step();
            CHECK(owner.snapshot(ycl::monotonic_ns()).bridge.fault);
            CHECK(!owner.settled(ycl::monotonic_ns()) && counts.arm==1 && counts.drive==30);
            t=ycl::monotonic_ns();
            CHECK(!owner.axes({a.context,denied,2,t,t+95000000ULL,0.5,0,0},a,p,t));
            p.evidence_until=0;
            CHECK(!owner.axes({a.context,t,1,t,t+95000000ULL,0.5,0,0},a,p,t));
            p.evidence_until=ycl::monotonic_ns()+10000000000ULL;
            t=ycl::monotonic_ns();
            CHECK(!owner.axes({a.context,t,1,t,t+95000000ULL,0.5,0,0},a,p,t));
            t=ycl::monotonic_ns();
            CHECK(owner.reset_fault(a.context,a,p,t+95000000ULL,t));
            wait([&]{return owner.settled(ycl::monotonic_ns());},step);
            CHECK(counts.arm==1 && counts.drive==30);
            t=ycl::monotonic_ns(); const auto rearm=t;
            CHECK(owner.axes({a.context,rearm,1,t,t+95000000ULL,0.5,0,0},a,p,t));
            wait([&]{return counts.drive==31;},step);
            CHECK(counts.arm==2);
            CHECK(owner.release(a.context,rearm,2,a,p,ycl::monotonic_ns()));
            wait([&]{return counts.neutral==31;},step);
            a={};step(); // loss while enabled Neutral must disarm
            wait([&]{return owner.settled(ycl::monotonic_ns());},step);
            CHECK(counts.stop>=3 && counts.drive==31);
            owner.close(ycl::monotonic_ns());
            result=0;
        } catch(const std::exception& e){std::cerr<<e.what()<<'\n';}
        running=false;endpoint.join();
        if(failed)result=1;
    } catch(const std::exception& e){std::cerr<<e.what()<<'\n';}
    if(!result)std::cout<<"Motion real YCL bridge/executor isolated TEST exchange PASS (same principal, no CAN)\n";
    return result;
}

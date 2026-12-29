#include "sch_motion_port.hpp"
#include "../../sch/motion_owner.hpp"
#include <atomic>
#include <cstdlib>
#include <iostream>
#include <sys/stat.h>
#include <unistd.h>

namespace motion=yorik::motion;
namespace sch=yorik::sch;
namespace ycl=yorik::ycl;
using namespace std::chrono_literals;
#define CHECK(...) do { if (!(__VA_ARGS__)) throw std::runtime_error("FAIL line "+std::to_string(__LINE__)+": "+#__VA_ARGS__); } while(false)

struct Counters {std::atomic<unsigned> arm{0},drive{0},stop{0};};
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
        v.running=v.ready=running_;
        v.enable_sent=v.enable_requested=enabled_;
        v.stop_admitted=v.standstill_after_stop=stopped_.has_value() && !enabled_;
        v.stop_requested_at=stopped_;
        v.feedback.esc_fresh=running_;
        v.feedback.esc_measured_at=motion::Clock::now();
        v.feedback.stationary_since=stopped_;
        return v;
    }
    bool requestStop() override {++counts_.stop;enabled_=false;stopped_=motion::Clock::now();return true;}
    bool requestEnable(motion::Clock::time_point) override {++counts_.arm;enabled_=true;stopped_.reset();return true;}
    bool requestDisable() override {enabled_=false;return true;}
    bool commandWheels(const motion::CommandRpm&,motion::Clock::time_point) override {++counts_.drive;return true;}
};
int main(){
    // Same nonroot test principal/group; not a separate-UID privilege test.
    if (!getuid() || !getgid()) {std::cerr<<"Requires nonroot TEST principal\n";return 77;}
    char name[]="/tmp/yorik-motion-wire.XXXXXX";
    if (!mkdtemp(name)) return 1;
    const std::filesystem::path root(name), leaf=root/"motion", socket=leaf/"cmd.sock";
    int result=1;
    try {
        std::filesystem::create_directory(leaf);
        CHECK(::chmod(leaf.c_str(),02750)==0);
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
            CHECK(counts.arm==0 && counts.drive==0);
            p.evidence_until=ycl::monotonic_ns()+10000000000ULL; // synthetic TEST only
            t=ycl::monotonic_ns();
            CHECK(owner.begin({sch_id,a.context,2,t,t+95000000ULL},a,p,t));
            t=ycl::monotonic_ns();
            CHECK(owner.offer({a.context,2,1,t,t+95000000ULL,0.5,0,0},a,p,t));
            wait([&]{return counts.drive==1;},step);
            CHECK(counts.arm==1);
            a={};step();
            wait([&]{return owner.settled(ycl::monotonic_ns());},step);
            CHECK(counts.stop>=2 && counts.drive==1);
            owner.close(ycl::monotonic_ns());
            result=0;
        } catch(const std::exception& e){std::cerr<<e.what()<<'\n';}
        running=false;endpoint.join();
        if(failed)result=1;
    } catch(const std::exception& e){std::cerr<<e.what()<<'\n';}
    std::error_code ec;std::filesystem::remove_all(root,ec);
    if(!result && !ec)std::cout<<"Motion real YCL bridge/executor isolated TEST exchange PASS (same principal, no CAN)\n";
    return ec?1:result;
}

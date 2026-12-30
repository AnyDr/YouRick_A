#include "../core/sch/service.hpp"  // Disambiguate from SDH service.hpp in probe include paths.

#include <charconv>
#include <csignal>
#include <iostream>
#include <string_view>
#include <unistd.h>
#include <vector>

namespace {
volatile std::sig_atomic_t running = 1;
void stop(int) { running = 0; }
#ifdef YORIK_SCH_ISOLATED_MOTION_PROBE
struct MotionLog {
    std::vector<yorik::motion::Twist> targets;
    unsigned arms=0,stops=0,neutrals=0;
};
class FakeMotionPort final:public yorik::sch::MotionBridgePort {
    MotionLog& log_;
    const std::string instance_;
    bool enabled_=false, active_=false;
    yorik::sch::Ns stopped_=yorik::ycl::monotonic_ns();
public:
    FakeMotionPort(MotionLog& log,std::string instance):log_(log),instance_(std::move(instance)) {}
    yorik::sch::BridgeReply exchange(const yorik::sch::BridgeCall& call,int timeout) override {
        using namespace yorik::sch;
        if (timeout!=20) throw std::logic_error("fake port timeout contract");
        if (call.kind==BridgeKind::Arm) { ++log_.arms; enabled_=true; active_=true; }
        if (call.kind==BridgeKind::Setpoint) {
            if (!enabled_ || log_.targets.size()>=256) throw std::logic_error("fake port setpoint fence");
            log_.targets.push_back(call.setpoint.target); active_=true;
        }
        if (call.kind==BridgeKind::Neutral) { ++log_.neutrals; active_=false; }
        if (call.kind==BridgeKind::Stop) { ++log_.stops; enabled_=false; active_=false; stopped_=yorik::ycl::monotonic_ns(); }
        return {true,{instance_,active_?BridgePhase::Armed:BridgePhase::Idle,
            true,true,true,enabled_,true,!enabled_,yorik::ycl::monotonic_ns(),
            enabled_?0:stopped_,enabled_?0:stopped_,false,false,enabled_?0:stopped_}};
    }
};
#endif
}
int main(int argc, char** argv) {
    using namespace yorik;
    const bool supervised = argc == 12 && std::string_view(argv[1]) == "--isolated-supervised";
    if (!supervised && (argc != 9 || std::string_view(argv[1]) != "--isolated-ownership")) {
        std::cerr << "Usage: sch_ownership_probe --isolated-ownership PRIVATE_ROOT SHARED_CMD WEB_GID "
                     "WEB_INSTANCE PROTECTION_INSTANCE EXEC_INSTANCE PROTECT_EXEC_INSTANCE\n"
                     "or --isolated-supervised with the same arguments followed by "
                     "LIFECYCLE_PATH ADMIN_GID ADMIN_INSTANCE\n";
        return 2;
    }
    try {
        std::filesystem::path root(argv[2]), cmd(argv[3]);
        gid_t gid{};
        const std::string_view number(argv[4]);
        const auto parsed = std::from_chars(number.data(), number.data() + number.size(), gid);
        if (getuid() == 0 || getuid() != geteuid() || root.filename() != "sch-private" ||
            cmd.filename() != "cmd.sock" || parsed.ec != std::errc{} ||
            parsed.ptr != number.data() + number.size() || !gid)
            throw std::invalid_argument("isolated nonroot ownership fixture required");
        std::signal(SIGTERM, stop); std::signal(SIGINT, stop);
        std::optional<sch::AdapterSupervisor> admin;
        if (supervised) {
            gid_t admin_gid{};
            const std::string_view admin_number(argv[10]);
            const auto p = std::from_chars(admin_number.data(), admin_number.data() + admin_number.size(), admin_gid);
            if (!admin_gid || p.ec != std::errc{} || p.ptr != admin_number.data() + admin_number.size() ||
                std::filesystem::path(argv[9]).filename() != "lifecycle.sock")
                throw std::invalid_argument("invalid supervisor fixture");
            admin = sch::AdapterSupervisor{argv[9], {geteuid(), admin_gid}, argv[11]};
        }
        // The real supervised lifecycle must keep its source sink across
        // every Ownership reconstruction. No LIVE transport is opened here.
        logger::Outbox sink;
#ifdef YORIK_SCH_ISOLATED_MOTION_PROBE
        // Fence the actual socket paths before constructing any router.
        const auto base=root.parent_path();
        if (!supervised || getuid()<59000 || getuid()>=60000 ||
            base.parent_path()!="/run" || base.filename().string().rfind("yr-sch-",0)!=0 ||
            std::filesystem::canonical(base)!=base ||
            cmd!=base/"web"/"cmd.sock" || admin->lifecycle_path!=base/"admin"/"lifecycle.sock" ||
            std::filesystem::canonical(root)!=root ||
            std::filesystem::canonical(cmd.parent_path())!=cmd.parent_path() ||
            std::filesystem::canonical(admin->lifecycle_path.parent_path())!=admin->lifecycle_path.parent_path())
            throw std::invalid_argument("supervised disposable Motion qualification required");
        MotionLog log;
        const auto target=ycl::uuid4();
        std::optional<sch::MotionBindingConfig> motion=sch::MotionBindingConfig{
            ycl::uuid4(),target,[&]{return std::make_unique<FakeMotionPort>(log,target);}};
#else
        std::optional<sch::MotionBindingConfig> motion=std::nullopt;
#endif
        sch::Service service(root, {argv[5], argv[6], argv[7], argv[8]}, {}, 0,
            sch::NativeOwnershipConfig{cmd, {geteuid(), gid}, admin},
            std::nullopt, std::nullopt, std::nullopt, std::nullopt, supervised ? &sink : nullptr,std::move(motion));
        std::cout << "SCH_OWNERSHIP_READY TEST\n" << std::flush;
        while (running) service.step();
        service.close();
#ifdef YORIK_SCH_ISOLATED_MOTION_PROBE
        std::cout << "MOTION_FAKE_COUNTS " << log.arms << ' ' << log.stops << ' ' << log.neutrals << '\n';
        for (const auto& t:log.targets)
            std::cout << "MOTION_FAKE_TARGET " << t.vx << ' ' << t.vy << ' ' << t.yaw << '\n';
#endif
        if (supervised) {
            for (bool critical : {false, true}) {
                const auto counts = sink.counts(critical);
                if (counts.invalid || counts.dropped)
                    throw std::runtime_error("Ownership regression fixture lost an event");
                logger::Event event;
                while (sink.take(critical, event))
                    std::cout << "SCH_OWNERSHIP_EVENT " << event.code.view() << ' ' << event.reason.view() << '\n';
            }
        }
        std::cout << "SCH_OWNERSHIP_CLEAN_STOP\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "SCH_OWNERSHIP_FAILED: " << e.what() << '\n';
        return 1;
    }
}

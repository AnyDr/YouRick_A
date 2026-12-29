#include "service.hpp"
#include "../../logger/cpp/client.hpp"
#ifdef YORIK_SCH_WITH_MOTION_IPC
#include "sch_motion_port.hpp"
#endif

#include <charconv>
#include <csignal>
#include <iostream>
#include <string_view>
#include <stdexcept>
#include <utility>
#include <unistd.h>

namespace {
volatile std::sig_atomic_t running = 1;
void stop(int) { running = 0; }

gid_t group(const char* argument) {
    const std::string_view value(argument);
    gid_t gid{};
    const auto parsed = std::from_chars(value.data(), value.data()+value.size(), gid);
    if (!gid || parsed.ec != std::errc{} || parsed.ptr != value.data()+value.size())
        throw std::invalid_argument("Invalid capability group");
    return gid;
}
}

int main(int argc, char** argv) {
    using namespace yorik;
    try {
        const bool control_motion=argc==14 && std::string_view(argv[1])=="--operational-camera-power-motion-control";
        const bool with_motion=control_motion || (argc==14 && std::string_view(argv[1])=="--operational-camera-power-motion");
#ifndef YORIK_SCH_WITH_MOTION_IPC
        if (with_motion) throw std::invalid_argument("Motion IPC not built");
#endif
        const bool power=with_motion || (argc==9 && std::string_view(argv[1])=="--operational-camera-power");
        const bool camera=power || (argc==9 && std::string_view(argv[1])=="--operational-camera");
        const bool operational=camera || (argc==8 && std::string_view(argv[1])=="--operational-logic");
        if ((!operational && ((argc != 6 && argc != 7) || std::string_view(argv[1]) != "--logical-only")) ||
            getuid() == 0 || getuid() != geteuid() || getgid() != getegid())
            throw std::invalid_argument("Usage: yorik_sch --logical-only RUN_ROOT WEB_GID ADMIN_GID ADMIN_INSTANCE [SSM_GID] or --operational-logic RUN_ROOT WEB_GID ADMIN_GID ADMIN_INSTANCE SSM_GID LOGIC_GID or --operational-camera or --operational-camera-power RUN_ROOT WEB_GID ADMIN_GID ADMIN_INSTANCE SSM_GID LOGIC_GID VISION_GID [--operational-camera-power-motion or --operational-camera-power-motion-control instead of mode, append MOTION_SOCKET MOTION_UID MOTION_GID SCH_INSTANCE MOTION_INSTANCE] (nonroot)");
        const std::filesystem::path root(argv[2]);
        const auto web = group(argv[3]), admin = group(argv[4]);
        if (web == admin || web == getgid() || admin == getgid())
            throw std::invalid_argument("Distinct SCH capabilities required");
        std::optional<sch::SafetyIngress> safety;
        if (argc >= 7) {
            auto gid=group(argv[6]);
            if (gid == web || gid == admin || gid == getgid())
                throw std::invalid_argument("Distinct SSM group required");
            safety = sch::SafetyIngress{root/"safety/restrictions.sock",{geteuid(),gid}};
        }
        std::optional<sch::LogicIngress> logic;
        if (operational) {
            const auto gid=group(argv[7]);
            if (gid==getgid() || gid==web || gid==admin || gid==safety->access.group)
                throw std::invalid_argument("Distinct Robot Logic group required");
            logic=sch::LogicIngress{root/"logic/exec.sock",{geteuid(),gid}};
        }
        std::optional<sch::CaptureIngress> capture;
        if (camera) {
            const auto gid=group(argv[8]);
            if (gid==getgid() || gid==web || gid==admin || gid==safety->access.group || gid==logic->access.group)
                throw std::invalid_argument("Distinct Vision group required");
            capture=sch::CaptureIngress{root/"vision/exec.sock",{geteuid(),gid}};
        }
        std::optional<sch::MotionBindingConfig> motion_binding;
#ifdef YORIK_SCH_WITH_MOTION_IPC
        if (with_motion) {
            const auto uid=group(argv[10]), gid=group(argv[11]);
            if (uid==geteuid() || gid==getgid() || gid==web || gid==admin ||
                gid==safety->access.group || gid==logic->access.group || gid==capture->access.group)
                throw std::invalid_argument("Distinct Motion capability required");
            motion_binding=sch::MotionBindingConfig{argv[12], argv[13],
                motion::make_sch_motion_port(argv[9], {uid,gid}, argv[12], argv[13]), !control_motion};
        }
#endif
        std::signal(SIGTERM, stop);
        std::signal(SIGINT, stop);
        auto events=operational?logger::make_live_client(logger::Source::Sch):nullptr;
        sch::Service service(root/"private",
            {ycl::uuid4(), ycl::uuid4(), ycl::uuid4(), ycl::uuid4()}, {}, 0,
            sch::NativeOwnershipConfig{root/"web/cmd.sock", {geteuid(), web},
                sch::AdapterSupervisor{root/"admin/lifecycle.sock", {geteuid(), admin}, argv[5]}}, safety,logic,capture,
                    power?std::optional<std::filesystem::path>(root/"private/power.fence"):std::nullopt,events.get(),std::move(motion_binding));
        std::cout << "SCH_LOGICAL_READY " << (operational?"LIVE":"TEST") << "\n" << std::flush;
        while (running) service.step();
        service.close();
        std::cout << "SCH_LOGICAL_CLEAN_STOP\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "SCH_LOGICAL_FAILED: " << e.what() << '\n';
        return 1;
    }
}

#include "service.hpp"

#include <charconv>
#include <csignal>
#include <iostream>
#include <string_view>
#include <unistd.h>

namespace {
volatile std::sig_atomic_t running = 1;
void stop(int) { running = 0; }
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
        sch::Service service(root, {argv[5], argv[6], argv[7], argv[8]}, {}, 0,
            sch::NativeOwnershipConfig{cmd, {geteuid(), gid}, admin},
            std::nullopt, std::nullopt, std::nullopt, std::nullopt, supervised ? &sink : nullptr);
        std::cout << "SCH_OWNERSHIP_READY TEST\n" << std::flush;
        while (running) service.step();
        service.close();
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

#include "service.hpp"

#include <csignal>
#include <iostream>

namespace {
volatile std::sig_atomic_t running = 1;
void stop(int) { running = 0; }
}
int main(int argc, char** argv) {
    using namespace yorik::sdh;
    if (argc != 6 || std::string(argv[1]) != "--isolated-bench" ||
        (std::string(argv[5]) != "LIVE-HARNESS" && std::string(argv[5]) != "TEST" && std::string(argv[5]) != "LOGIC-TEST")) {
        std::cerr << "Usage: sdh_ipc_probe --isolated-bench PRIVATE_ROOT PRODUCER_UUID OTHER_UUID LIVE-HARNESS|TEST|LOGIC-TEST\n";
        return 2;
    }
    try {
        std::signal(SIGTERM, stop);
        std::signal(SIGINT, stop);
        // Synthetic test observations only, in a disposable private directory.
        // Never install this launcher as an operational producer or service.
        const bool logic = std::string(argv[5]) == "LOGIC-TEST";
        const bool test = logic || std::string(argv[5]) == "TEST";
        const auto mode = test ? Mode::Test : Mode::Live;
        const auto source = test ? Source::Test : Source::Live;
        std::vector<Binding> bindings{
            {"system.computing", "bench-computing", argv[3], source,
             {"system.uptime", "system.identity.model", "system.cpu.cores"}},
            {"network.management", "bench-network", argv[4], source, {"network.profile"}}
        };
        if (logic) bindings = {{"robot.logic","robot.logic",argv[3],source,{"robot.program.status"}},
                              {"system.safety","system.safety.monitor",argv[4],source,{"system.safety.status"}}};
        Service service(argv[2],mode,bindings);
        std::cout << "SDH_IPC_READY\n" << std::flush;
        while (running) service.step();
        service.close();
        const auto& d = service.diagnostics();
        std::cout << "SDH_IPC_CLEAN_STOP accepted=" << d.accepted << " rejected=" << d.rejected
                  << " uncorrelatable=" << d.uncorrelatable << " skipped=" << d.skipped_sequences
                  << " reply_unavailable=" << d.reply_unavailable
                  << " publications=" << d.publications << '\n';
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "SDH_IPC_FAILED: " << e.what() << '\n';
        return 1;
    }
}

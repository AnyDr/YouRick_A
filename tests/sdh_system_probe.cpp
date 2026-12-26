#include "monitor.hpp"
#include "service.hpp"

#include <csignal>
#include <iostream>

namespace {
volatile std::sig_atomic_t running = 1;
void stop(int) { running = 0; }
}
int main(int argc, char** argv) {
    using namespace yorik;
    if (argc != 7 || std::string(argv[1]) != "--isolated-bench") {
        std::cerr << "Usage: sdh_system_probe --isolated-bench PRIVATE_ROOT COMPUTING_UUID STORAGE_UUID NETWORK_UUID PROFILE_UUID\n";
        return 2;
    }
    try {
        if (std::signal(SIGTERM,stop) == SIG_ERR || std::signal(SIGINT,stop) == SIG_ERR)
            throw ycl::Error("SIGNAL_SETUP_FAILED");
        const sdh::Registry registry;
        auto groups = system_monitor::groups(registry);
        sdh::Service service(argv[2],sdh::Mode::Live,system_monitor::bindings(groups,{argv[3],argv[4],argv[5],argv[6]}));
        std::cout << "SDH_SYSTEM_READY\n" << std::flush;
        while (running) service.step();
        service.close();
        const auto& d = service.diagnostics();
        std::cout << "SDH_SYSTEM_CLEAN_STOP accepted=" << d.accepted << " rejected=" << d.rejected
                  << " uncorrelatable=" << d.uncorrelatable << " skipped=" << d.skipped_sequences
                  << " reply_unavailable=" << d.reply_unavailable << " publications=" << d.publications << '\n';
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "SDH_SYSTEM_FAILED: " << e.what() << '\n';
        return 1;
    }
}

#include "service.hpp"

#include <charconv>
#include <csignal>
#include <iostream>
#include <string_view>

namespace {
volatile std::sig_atomic_t running = 1;
void stop(int) { running = 0; }
std::uint32_t number(std::string_view text, std::uint32_t max) {
    std::uint32_t value{};
    auto r = std::from_chars(text.data(), text.data() + text.size(), value);
    if (r.ec != std::errc{} || r.ptr != text.data() + text.size() || value == 0 || value > max)
        throw std::invalid_argument("invalid TEST timing");
    return value;
}
}

int main(int argc, char** argv) {
    using namespace yorik;
    if (argc != 12 || (std::string_view(argv[1]) != "--isolated-bench" && std::string_view(argv[1]) != "--isolated-logic" && std::string_view(argv[1]) != "--isolated-mixed")) {
        std::cerr << "Usage: sch_ipc_probe --isolated-bench|--isolated-logic|--isolated-mixed PRIVATE_ROOT OPERATOR_UUID PROTECTION_UUID "
                     "EXEC_UUID PROTECT_EXEC_UUID SESSION_UUID LEASE_UUID EPOCH_UUID LEASE_MS RESULT_MS\n";
        return 2;
    }
    try {
        const std::filesystem::path root(argv[2]);
        if (root.filename().string().rfind("sch-ipc-", 0) != 0)
            throw std::invalid_argument("disposable sch-ipc-* root required");
        std::signal(SIGTERM, stop);
        std::signal(SIGINT, stop);
        sch::Context ctx{argv[7], argv[8], argv[9]};
        if (!ycl::valid_id(ctx.session) || !ycl::valid_id(ctx.lease) || !ycl::valid_id(ctx.epoch))
            throw std::invalid_argument("invalid TEST context");
        const auto lease_ms = number(argv[10], 60000);
        const auto result_ms = number(argv[11], 5000);
        // No physical capability/provider, no session authority, no systemd:
        // only a fixed expiring TEST context and one qualified fake profile.
        const bool logic_only=std::string_view(argv[1])=="--isolated-logic";
        const bool logic=logic_only || std::string_view(argv[1])=="--isolated-mixed";
        const sch::Authority fixture{ctx, sch::Role::Inspector,
            ycl::monotonic_ns() + lease_ms * 1000000ULL, true, !logic_only, {"CAM01", "TEST_PROFILE", 1}, !logic_only, logic};
        sch::Service service(root, {argv[3], argv[4], argv[5], argv[6]},
                             [fixture] { return fixture; }, result_ms);
        std::cout << "SCH_IPC_READY TEST\n" << std::flush;
        while (running) service.step();
        service.close();
        std::cout << "SCH_IPC_CLEAN_STOP\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "SCH_IPC_FAILED: " << e.what() << '\n';
        return 1;
    }
}

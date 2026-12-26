#include "observe.hpp"
#include <iostream>

int main(int argc, char** argv) {
    using namespace yorik;
    if (argc != 3 || std::string(argv[1]) != "--isolated-bench") {
        std::cerr << "Usage: yorik_ssm_probe --isolated-bench PRIVATE_ROOT\n";
        return 2;
    }
    try {
        const sdh::Registry registry;
        ycl::LocalDealer reader(std::filesystem::path(argv[2])/"snapshot.sock");
        constexpr int timeout_ms = 1000;
        const auto observation = ssm::read_assessment(registry,reader,timeout_ms);
        const auto& result=observation.result;
        std::cout << "SSM_OBSERVATION " << ssm::name(result.coverage)
                  << " generation=" << observation.generation << " current=" << result.current << " expected=" << result.expected
                  << " unknown_measurement_age=" << result.unknown_measurement_age
                  << " physical_execution_allowed=false\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "SSM_OBSERVATION UNKNOWN physical_execution_allowed=false: " << e.what() << '\n';
        return 1;
    }
}

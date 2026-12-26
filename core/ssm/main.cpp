#include "assessment.hpp"
#include "protocol.hpp"
#include "sdh_state_v1.pb.h"
#include <iostream>

int main(int argc, char** argv) {
    using namespace yorik;
    namespace wire = sdh::v1;
    if (argc != 3 || std::string(argv[1]) != "--isolated-bench") {
        std::cerr << "Usage: yorik_ssm_probe --isolated-bench PRIVATE_ROOT\n";
        return 2;
    }
    try {
        const sdh::Registry registry;
        ycl::LocalDealer reader(std::filesystem::path(argv[2])/"snapshot.sock");
        constexpr int timeout_ms = 1000;
        wire::Request request;
        *request.mutable_header() = ycl::make_request_header(ycl::uuid4(), timeout_ms);
        request.mutable_snapshot()->set_registry_revision(registry.revision());
        std::string bytes;
        if (!request.SerializeToString(&bytes)) throw ycl::Error("REQUEST_ENCODING");
        wire::Reply reply;
        if (!reply.ParseFromString(reader.exchange(bytes,timeout_ms)) || !reply.has_header())
            throw ycl::Error("INVALID_SNAPSHOT_REPLY");
        ycl::validate_reply_header(reply.header(),request.header());
        if (ycl::monotonic_ns() > request.header().deadline_monotonic_ns() ||
            reply.header().result() != ycl::v1::OK || !reply.has_snapshot())
            throw ycl::Error("SNAPSHOT_UNCONFIRMED");
        const auto& snapshot = reply.snapshot();
        if (snapshot.schema_version() != 1 || snapshot.generation() != reply.header().worker_generation() ||
            !ycl::valid_id(snapshot.generation())) throw ycl::Error("SNAPSHOT_IDENTITY");
        std::vector<ssm::Evidence> evidence;
        for (const auto& r : snapshot.records()) {
            ssm::Evidence e;
            e.id = r.id(); e.producer = r.producer();
            e.valid_live_observation = r.validity() == wire::VALID && r.source() == wire::LIVE &&
                (r.provenance() == wire::MEASURED || r.provenance() == wire::CALCULATED ||
                 r.provenance() == wire::REPORTED) && r.has_value() &&
                r.value().kind_case() != wire::Value::KIND_NOT_SET &&
                r.value().kind_case() != wire::Value::kNullValue &&
                ycl::valid_id(r.producer_generation()) && r.has_producer_sequence() &&
                r.producer_sequence() > 0 && r.has_received_utc_ns();
            if (r.has_received_age_ms()) e.received_age_ms = r.received_age_ms();
            if (r.has_age_ms()) e.measurement_age_ms = r.age_ms();
            evidence.push_back(std::move(e));
        }
        auto result = ssm::assess(registry,snapshot.store_mode()==wire::LIVE,
            snapshot.registry_revision(),snapshot.publication_monotonic_ns(),
            ycl::monotonic_ns(),evidence);
        std::cout << "SSM_OBSERVATION " << ssm::name(result.coverage)
                  << " generation=" << snapshot.generation() << " current=" << result.current << " expected=" << result.expected
                  << " unknown_measurement_age=" << result.unknown_measurement_age
                  << " physical_execution_allowed=false\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "SSM_OBSERVATION UNKNOWN physical_execution_allowed=false: " << e.what() << '\n';
        return 1;
    }
}

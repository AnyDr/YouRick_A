#include "monitor.hpp"
#include "network_profile.hpp"
#include "local_identity.hpp"
#include "protocol.hpp"
#include "wire_value.hpp"

#include <algorithm>
#include <chrono>
#include <csignal>
#include <iostream>
#include <set>
#include <thread>
#include <unistd.h>

namespace {
namespace sm = yorik::system_monitor;
namespace sdh = yorik::sdh;
namespace ycl = yorik::ycl;
namespace wire = yorik::sdh::v1;

volatile std::sig_atomic_t running = 1;
void stop(int) { running = 0; }

constexpr int rpc_timeout_ms = 500; // provisional isolated local bound
constexpr std::uint64_t acquisition_limit_ns = 500000000;
constexpr std::uint64_t ns_per_ms = 1000000;

wire::Validity validity(sdh::Validity state) {
    switch (state) {
    case sdh::Validity::Valid: return wire::VALID;
    case sdh::Validity::Unknown: return wire::UNKNOWN;
    case sdh::Validity::Invalid: return wire::INVALID;
    case sdh::Validity::Unavailable: return wire::UNAVAILABLE;
    default: throw sdh::Error("INVALID_MONITOR_VALIDITY");
    }
}
wire::Provenance provenance(sdh::Provenance state) {
    switch (state) {
    case sdh::Provenance::Measured: return wire::MEASURED;
    case sdh::Provenance::Calculated: return wire::CALCULATED;
    case sdh::Provenance::Reported: return wire::REPORTED;
    default: throw sdh::Error("INVALID_MONITOR_PROVENANCE");
    }
}

std::uint64_t publish(ycl::LocalDealer& transport, const std::string& source,
                      const std::string& expected, std::uint64_t revision, std::uint64_t sequence,
                      const std::vector<sdh::Sample>& samples, std::uint64_t last_version) {
    wire::Request request;
    *request.mutable_header() = ycl::make_request_header(source, rpc_timeout_ms, expected);
    auto* batch = request.mutable_publication();
    batch->set_registry_revision(revision);
    batch->set_sequence(sequence);
    for (const auto& observation : samples) {
        auto* sample = batch->add_samples();
        sample->set_id(observation.id);
        sample->set_validity(validity(observation.validity));
        const bool valid = observation.validity == sdh::Validity::Valid;
        const bool has_value = !observation.value.absent();
        if (!observation.provenance || observation.measurement_utc_ns ||
            observation.measurement_age_at_receipt_ms || valid != has_value)
            throw sdh::Error("INVALID_MONITOR_OBSERVATION");
        sample->set_provenance(provenance(*observation.provenance));
        if (!observation.value.absent()) sdh::encode_wire_value(observation.value, sample->mutable_value());
    }
    std::string bytes;
    if (request.ByteSizeLong() > ycl::max_message_bytes || !request.SerializeToString(&bytes))
        throw ycl::Error("SERIALIZE_FAILED");
    wire::Reply reply;
    if (!reply.ParseFromString(transport.exchange(bytes, rpc_timeout_ms)) || !reply.has_header())
        throw ycl::Error("INVALID_REPLY");
    ycl::validate_reply_header(reply.header(),request.header());
    if (reply.header().result() != ycl::v1::OK)
        throw ycl::Error("PUBLICATION_REJECTED:" + ycl::v1::ResultCode_Name(reply.header().result()) +
                         ":" + reply.error_code());
    if (!reply.has_receipt() || !reply.error_code().empty() ||
        reply.receipt().version() <= last_version || reply.receipt().skipped_sequences() != 0)
        throw ycl::Error("INVALID_PUBLICATION_RECEIPT");
    return reply.receipt().version();
}
} // namespace

int main(int argc, char** argv) {
    const bool private_bench = argc == 8 && std::string(argv[1]) == "--isolated-bench";
    const bool shared = argc == 10 && std::string(argv[1]) == "--local";
    if (!private_bench && !shared) {
        std::cerr << "Usage: yorik_system_monitor --isolated-bench PRIVATE_ROOT SDH_UUID COMPUTING_UUID STORAGE_UUID NETWORK_UUID PROFILE_UUID\n"
                  << "       yorik_system_monitor --local ROOT SDH_UID SYSTEM_GID SDH_UUID COMPUTING_UUID STORAGE_UUID NETWORK_UUID PROFILE_UUID\n";
        return 2;
    }
    try {
        const int offset = shared ? 2 : 0;
        const std::string expected = argv[3 + offset];
        const sm::Generations identities{argv[4 + offset],argv[5 + offset],argv[6 + offset],argv[7 + offset]};
        std::optional<ycl::SharedAccess> access;
        if (shared) {
            access = ycl::SharedAccess{sdh::local_identity(argv[3]), sdh::local_identity(argv[4])};
            if (::getuid() == 0 || ::getuid() == access->owner) throw ycl::Error("INVALID_PRODUCER_UID");
        }
        std::set<std::string> unique{expected};
        if (!ycl::valid_id(expected)) throw ycl::Error("INVALID_SDH_GENERATION");
        for (const auto& id : identities)
            if (!ycl::valid_id(id) || !unique.insert(id).second) throw ycl::Error("INVALID_PRODUCER_GENERATION");
        if (std::signal(SIGINT,stop) == SIG_ERR || std::signal(SIGTERM,stop) == SIG_ERR)
            throw ycl::Error("SIGNAL_SETUP_FAILED");
        const sdh::Registry registry;
        const auto specs = sm::groups(registry);
        sm::Monitor monitor(registry);
        ycl::LocalDealer transport(std::filesystem::path(argv[2]) /
                                   (shared ? "system/receiver.sock" : "receiver.sock"), access);
        std::array<std::uint64_t,std::tuple_size<sm::Groups>::value> due{}, sequences{}, maximum_collect_ns{}, maximum_rpc_ns{};
        due.fill(ycl::monotonic_ns()); // first acquisition immediately; no await on subscribers
        std::uint64_t last_version = 0;
        bool ready = false;
        while (running) {
            for (std::size_t i = 0; i < specs.size() && running; ++i) {
                const auto started = ycl::monotonic_ns();
                if (started < due[i]) continue;
                auto observations = specs[i].kind == sm::Group::Profile
                    ? std::vector<sdh::Sample>{sm::read_network_profile()} : monitor.collect(specs[i].kind);
                const auto collected = ycl::monotonic_ns();
                maximum_collect_ns[i] = std::max(maximum_collect_ns[i],collected-started);
                // A slow /proc/sysfs call can block the independent process;
                // do not send a late batch with a fresh receiver timestamp.
                if (collected-started > acquisition_limit_ns) throw sdh::Error("ACQUISITION_OVERRUN");
                if (!running) break;
                if (sequences[i] >= sdh::max_safe_integer) throw sdh::Error("SEQUENCE_LIMIT");
                last_version = publish(transport,identities[i],expected,registry.revision(),
                                       sequences[i]+1,observations,last_version);
                const auto finished = ycl::monotonic_ns();
                maximum_rpc_ns[i] = std::max(maximum_rpc_ns[i],finished-collected);
                ++sequences[i];
                due[i] = sm::next_due(due[i],finished,specs[i].interval_ms*ns_per_ms);
            }
            if (!ready && std::all_of(sequences.begin(),sequences.end(),[](auto n){return n != 0;})) {
                std::cout << "SYSTEM_MONITOR_FIRST_BATCHES_ACCEPTED\n" << std::flush;
                ready = true; // not hardware readiness
            }
            if (!running) break;
            const auto deadline = *std::min_element(due.begin(),due.end());
            const auto now = ycl::monotonic_ns();
            if (deadline > now)
                std::this_thread::sleep_for(std::chrono::nanoseconds(std::min<std::uint64_t>(deadline-now,50000000)));
        }
        transport.close();
        std::cout << "SYSTEM_MONITOR_CLEAN_STOP";
        for (std::size_t i = 0; i < specs.size(); ++i)
            std::cout << " " << specs[i].producer << "=" << sequences[i]
                      << " collect_max_us=" << maximum_collect_ns[i]/1000
                      << " rpc_max_us=" << maximum_rpc_ns[i]/1000;
        std::cout << '\n';
        return 0;
    } catch (const std::exception& e) {
        // Uncertain exchange or lost generation: stop, no replay/reconnect
        // or fabricated producer registration. SDH freshness remains independent.
        std::cerr << "SYSTEM_MONITOR_FAILED: " << e.what() << '\n';
        return 1;
    }
}

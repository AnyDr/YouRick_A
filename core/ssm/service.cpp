#include "observe.hpp"
#include "local_identity.hpp"
#include "wire_value.hpp"
#include "sch_command_v1.pb.h"
#include <chrono>
#include <csignal>
#include <iostream>
#include <thread>
#include <unistd.h>

namespace {
using namespace yorik;
namespace sw=sdh::v1;
namespace cw=sch::v1;
volatile std::sig_atomic_t running=1;
void stop(int) { running=0; }
constexpr int timeout=200;

template<class Request,class Reply>
Reply exchange(ycl::LocalDealer& dealer,const Request& request) {
    std::string bytes;
    if (!request.SerializeToString(&bytes) || bytes.size()>ycl::max_message_bytes)
        throw ycl::Error("SSM_REQUEST_ENCODING");
    Reply reply;
    if (!reply.ParseFromString(dealer.exchange(bytes,timeout)) || !reply.has_header())
        throw ycl::Error("SSM_INVALID_REPLY");
    ycl::validate_reply_header(reply.header(),request.header());
    if (reply.header().result()!=ycl::v1::OK || ycl::monotonic_ns()>=request.header().deadline_monotonic_ns())
        throw ycl::Error("SSM_REPLY_UNCONFIRMED");
    return reply;
}

bool restrict_sch(const std::filesystem::path& path, ycl::SharedAccess access,
                  const std::string& instance, std::uint64_t sequence, std::uint64_t observed,
                  cw::SafetyRestriction::Cause cause) {
    try {
        ycl::LocalDealer dealer(path,access);
        cw::Request health;
        *health.mutable_header()=ycl::make_request_header(instance,timeout);
        health.mutable_health();
        auto identity=exchange<cw::Request,cw::Reply>(dealer,health);
        if (!identity.has_health()) throw ycl::Error("SCH_HEALTH_UNCONFIRMED");
        cw::Request request;
        *request.mutable_header()=ycl::make_request_header(instance,timeout,identity.header().worker_generation());
        auto* r=request.mutable_safety_restriction();
        r->set_sequence(sequence); r->set_observed_monotonic_ns(observed); r->set_cause(cause);
        auto reply=exchange<cw::Request,cw::Reply>(dealer,request);
        return reply.has_safety_receipt() && reply.safety_receipt().sequence()==sequence;
    } catch (const std::exception&) {
        return false; // no retry of an uncertain exchange; next observation is new
    }
}

void publish(const std::filesystem::path& path,ycl::SharedAccess access,const std::string& epoch,
             const std::string& generation,const sdh::Registry& registry,std::uint64_t seq,
             std::uint64_t observed,const ssm::Assessment& assessment,cw::SafetyRestriction::Cause cause,
             bool sch_ack) {
    ycl::LocalDealer dealer(path,access);
    sw::Request request;
    *request.mutable_header()=ycl::make_request_header(epoch,timeout,generation);
    auto* p=request.mutable_publication();
    p->set_registry_revision(registry.revision()); p->set_sequence(seq);
    auto* record=p->add_samples();
    record->set_id("system.safety.status"); record->set_validity(sw::VALID);
    record->set_provenance(sw::CALCULATED);
    record->set_measurement_monotonic_ns(observed);
    sdh::Value::Object status{
        {"health",sdh::Value{std::string("UNKNOWN")}},
        {"coverage",sdh::Value{std::string(ssm::name(assessment.coverage))}},
        {"reason",sdh::Value{cw::SafetyRestriction_Cause_Name(cause)}},
        {"current",sdh::Value{static_cast<std::int64_t>(assessment.current)}},
        {"expected",sdh::Value{static_cast<std::int64_t>(assessment.expected)}},
        {"unknown_measurement_age",sdh::Value{static_cast<std::int64_t>(assessment.unknown_measurement_age)}},
        {"physical_execution_allowed",sdh::Value{false}},
        {"sch_ack",sdh::Value{sch_ack}}
    };
    sdh::encode_wire_value(sdh::Value{status},record->mutable_value());
    auto reply=exchange<sw::Request,sw::Reply>(dealer,request);
    if (!reply.has_receipt() || reply.receipt().skipped_sequences()!=0)
        throw ycl::Error("SSM_PUBLICATION_UNCONFIRMED");
}
}
int main(int argc,char** argv) {
    using namespace yorik;
    try {
        if (argc!=12 || std::string(argv[1])!="--local" || getuid()==0 ||
            getuid()!=geteuid() || getgid()!=getegid())
            throw ycl::Error("Usage: yorik_ssm --local SDH_ROOT SDH_UID READ_GID WRITER_GID SDH_GENERATION SDH_EPOCH SCH_SOCKET SCH_UID SCH_GID SCH_INSTANCE");
        const std::filesystem::path root(argv[2]),sch_socket(argv[8]);
        const auto sdh_uid=sdh::local_identity(argv[3]), read_gid=sdh::local_identity(argv[4]),
            write_gid=sdh::local_identity(argv[5]), sch_uid=sdh::local_identity(argv[9]),
            sch_gid=sdh::local_identity(argv[10]);
        const std::string generation=argv[6],epoch=argv[7],instance=argv[11];
        if (sdh_uid==getuid() || sch_uid==getuid() || sdh_uid==sch_uid ||
            read_gid==write_gid || read_gid==sch_gid || write_gid==sch_gid || getgid()!=write_gid ||
            !ycl::valid_id(generation) || !ycl::valid_id(epoch) || !ycl::valid_id(instance) || epoch==instance)
            throw ycl::Error("SSM_CAPABILITY_CONFIG");
        std::signal(SIGTERM,stop); std::signal(SIGINT,stop);
        const sdh::Registry registry;
        const auto& definition=registry.at("system.safety.status");
        if (definition.owner!="system.safety" || !definition.update_interval_ms ||
            !definition.freshness_limit_ms || *definition.update_interval_ms!=1000 ||
            *definition.freshness_limit_ms!=3000) throw sdh::Error("SSM_REGISTRY_MISMATCH");
        std::uint64_t seq=0;
        bool first=true, last_ack=false;
        while (running) {
            const auto start=std::chrono::steady_clock::now();
            auto assessment=ssm::assess(registry,false,registry.revision(),0,0,{});
            auto cause=cw::SafetyRestriction::SDH_UNAVAILABLE;
            try {
                ycl::LocalDealer reader(root/"read/snapshot.sock",ycl::SharedAccess{sdh_uid,read_gid});
                auto observation=ssm::read_assessment(registry,reader,timeout,generation);
                if (observation.generation!=generation) throw ycl::Error("SSM_SDH_GENERATION");
                assessment=observation.result;
                cause=assessment.coverage==ssm::Coverage::Current
                    ? cw::SafetyRestriction::HARDWARE_UNQUALIFIED : cw::SafetyRestriction::OBSERVATIONS_INCOMPLETE;
            } catch (const std::exception&) {}
            if (!running) break;
            const auto observed=ycl::monotonic_ns();
            if (seq>=sdh::max_safe_integer) throw ycl::Error("SSM_SEQUENCE_LIMIT");
            ++seq;
            bool ack=restrict_sch(sch_socket,{sch_uid,sch_gid},instance,seq,observed,cause);
            // Failed SDH publication is not retried with the old epoch. A
            // supervisor must obtain a fresh grant before restarting.
            publish(root/"safety/receiver.sock",{sdh_uid,write_gid},epoch,generation,registry,seq,
                    observed,assessment,cause,ack);
            if (first || last_ack!=ack) {
                std::cout << "SSM_STATE_PUBLISHED sch_ack=" << ack << " authority=false\n" << std::flush;
                first=false;last_ack=ack;
            }
            while (running && std::chrono::steady_clock::now()<start+std::chrono::seconds(1))
                std::this_thread::sleep_for(std::chrono::milliseconds(25));
        }
        std::cout << "SSM_CLEAN_STOP\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "SSM_FAILED: " << e.what() << '\n';
        return 1;
    }
}

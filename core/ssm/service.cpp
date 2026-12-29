#include "observe.hpp"
#include "logger_events.hpp"
#include "../../logger/cpp/client.hpp"
#include "local_identity.hpp"
#include "wire_value.hpp"
#include "sch_command_v1.pb.h"
#include <chrono>
#include <csignal>
#include <iostream>
#include <algorithm>
#include <utility>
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
                  const std::string& instance, const std::string& generation, std::uint64_t sequence, std::uint64_t observed,
                  cw::SafetyRestriction::Cause cause, const ssm::Assessment& assessment) {
    try {
        ycl::LocalDealer dealer(path,access);
        cw::Request request;
        *request.mutable_header()=ycl::make_request_header(instance,timeout,generation);
        auto* r=request.mutable_safety_restriction();
        r->set_sequence(sequence); r->set_observed_monotonic_ns(observed); r->set_cause(cause);
        if (assessment.capture_evidence_until>observed) r->set_diagnostic_capture_evidence_until_monotonic_ns(assessment.capture_evidence_until);
        if (assessment.motion_evidence_until>observed)
            r->set_motion_evidence_until_ns(assessment.motion_evidence_until);
        if (assessment.storage_settled_until>observed) {
            r->set_storage_settled_observation_ns(assessment.storage_settled_observation);
            r->set_storage_settled_until_ns(assessment.storage_settled_until);
        }
        auto reply=exchange<cw::Request,cw::Reply>(dealer,request);
        return reply.has_safety_receipt() && reply.safety_receipt().sequence()==sequence;
    } catch (const std::exception&) {
        return false; // no retry or adoption of a different SCH generation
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
static int run_service(int argc,char** argv) {
    using namespace yorik;
    try {
        if (argc!=13 || std::string(argv[1])!="--local" || getuid()==0 ||
            getuid()!=geteuid() || getgid()!=getegid())
            throw ycl::Error("Usage: yorik_ssm --local SDH_ROOT SDH_UID READ_GID WRITER_GID SDH_GENERATION SDH_EPOCH SCH_SOCKET SCH_UID SCH_GID SCH_INSTANCE SCH_GENERATION");
        const std::filesystem::path root(argv[2]),sch_socket(argv[8]);
        const auto sdh_uid=sdh::local_identity(argv[3]), read_gid=sdh::local_identity(argv[4]),
            write_gid=sdh::local_identity(argv[5]), sch_uid=sdh::local_identity(argv[9]),
            sch_gid=sdh::local_identity(argv[10]);
        const std::string generation=argv[6],epoch=argv[7],instance=argv[11],sch_generation=argv[12];
        if (sdh_uid==getuid() || sch_uid==getuid() || sdh_uid==sch_uid ||
            read_gid==write_gid || read_gid==sch_gid || write_gid==sch_gid || getgid()!=write_gid ||
            !ycl::valid_id(generation) || !ycl::valid_id(epoch) || !ycl::valid_id(instance) || !ycl::valid_id(sch_generation) || epoch==instance)
            throw ycl::Error("SSM_CAPABILITY_CONFIG");
        std::signal(SIGTERM,stop); std::signal(SIGINT,stop);
        const sdh::Registry registry;
        const auto& definition=registry.at("system.safety.status");
        if (definition.owner!="system.safety" || definition.update_policy!=sdh::UpdatePolicy::OnChange ||
            definition.update_interval_ms || !definition.freshness_limit_ms ||
            *definition.freshness_limit_ms!=3000) throw sdh::Error("SSM_REGISTRY_MISMATCH");
        // The existing protected read-only endpoint carries full snapshots.
        // Subscribe first so a change between initial RPC and wait is not lost.
        const ycl::SharedAccess read_access{sdh_uid,read_gid};
        ycl::LocalSubscriber updates(root/"read/state.sock",read_access);
        const auto sources=ssm::relevant_sources(registry);
        std::optional<ssm::Observation> last_observation;
        std::optional<ssm::Assessment> last_published;
        auto last_cause=cw::SafetyRestriction::SDH_UNAVAILABLE;
        auto events=logger::make_live_client(logger::Source::Ssm,instance);
        ssm::LoggerEvents event_log(events.get());
        std::uint64_t seq=0, last_version=0;
        auto next_heartbeat=std::chrono::steady_clock::now();
        while (running) {
            const auto start=std::chrono::steady_clock::now();
            const bool heartbeat=start>=next_heartbeat;
            if (heartbeat) next_heartbeat=start+std::chrono::seconds(1);
            auto assessment=ssm::assess(registry,false,registry.revision(),0,0,{});
            auto cause=cw::SafetyRestriction::SDH_UNAVAILABLE;
            try {
                ycl::LocalDealer reader(root/"read/snapshot.sock",read_access);
                auto observation=ssm::read_assessment(registry,reader,timeout,generation);
                if (observation.generation!=generation ||
                    observation.version<last_version)
                    throw ycl::Error("SSM_SDH_GENERATION_OR_VERSION");
                assessment=observation.result;
                cause=assessment.coverage==ssm::Coverage::Current
                    ? cw::SafetyRestriction::HARDWARE_UNQUALIFIED : cw::SafetyRestriction::OBSERVATIONS_INCOMPLETE;
                last_version=observation.version;
                last_observation=std::move(observation);
            } catch (const std::exception&) { last_observation.reset(); }
            if (!running) break;
            // Do not turn the Monitor's sample cadence into additional SSM
            // heartbeat traffic. A changed assessment is published immediately;
            // unchanged evidence is refreshed on the independent deadline.
            if (heartbeat || !last_published || cause!=last_cause ||
                !ssm::same_coverage(assessment,*last_published)) {
                const auto observed=ycl::monotonic_ns();
                if (seq>=sdh::max_safe_integer) throw ycl::Error("SSM_SEQUENCE_LIMIT");
                ++seq;
                bool ack=restrict_sch(sch_socket,{sch_uid,sch_gid},instance,sch_generation,seq,observed,cause,assessment);
                event_log.observe(cause==cw::SafetyRestriction::SDH_UNAVAILABLE?ssm::RestrictionCause::SdhUnavailable:
                    cause==cw::SafetyRestriction::OBSERVATIONS_INCOMPLETE?ssm::RestrictionCause::ObservationsIncomplete:
                    ssm::RestrictionCause::HardwareUnqualified,ack,observed);
                // Failed SDH publication is not retried with the old epoch.
                publish(root/"safety/receiver.sock",{sdh_uid,write_gid},epoch,generation,registry,seq,
                        observed,assessment,cause,ack);
                if (!last_published || !ack)
                    std::cout << "SSM_STATE_PUBLISHED sch_ack=" << ack << " authority=false\n" << std::flush;
                if (!ack) throw ycl::Error("SSM_SCH_RESTRICTION_UNCONFIRMED");
                last_published=assessment;
                last_cause=cause;
            }
            // PUB is a best-effort wake signal, never proof of observations.
            // A correlated fresh RPC is still required. Older queued versions,
            // unrelated groups and our own status do not retrigger assessment.
            while (running && std::chrono::steady_clock::now()<next_heartbeat) {
                const auto remaining=std::chrono::duration_cast<std::chrono::milliseconds>(
                    next_heartbeat-std::chrono::steady_clock::now()).count();
                auto bytes=updates.receive(static_cast<int>(std::clamp<std::int64_t>(remaining,1,100)));
                if (!bytes) continue;
                sw::Snapshot update;
                if (!update.ParseFromString(*bytes) || update.schema_version()!=1 ||
                    update.registry_revision()!=registry.revision() || update.store_mode()!=sw::LIVE ||
                    update.generation()!=generation) throw ycl::Error("SSM_INVALID_STATE_ANNOUNCEMENT");
                if (update.version()<last_version) continue;
                if (!last_observation || ssm::observation_key(update,sources)!=last_observation->key) break;
            }
        }
        std::cout << "SSM_CLEAN_STOP\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "SSM_FAILED: " << e.what() << '\n';
        return 1;
    }
}

int main(int argc,char** argv) {return run_service(argc,argv);}

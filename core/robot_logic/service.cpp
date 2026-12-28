#include "logic.hpp"
#include "../../logger/cpp/client.hpp"
#include "../../libraries/sch/request_id.hpp"
#include "local_identity.hpp"
#include "protocol.hpp"
#include "wire_value.hpp"
#include "sdh_state_v1.pb.h"
#include "sch_command_v1.pb.h"
#include <chrono>
#include <csignal>
#include <iostream>
#include <thread>
#include <unistd.h>

namespace {
using namespace yorik;
namespace sw=sdh::v1; namespace cw=sch::v1;
using Ns=std::uint64_t;
constexpr int timeout=250;
volatile std::sig_atomic_t running=1;
void stop(int) { running=0; }

template<class Request,class Reply>
Reply exchange(const std::filesystem::path& path,const Request& request,
               std::optional<ycl::SharedAccess> access=std::nullopt) {
    ycl::LocalDealer dealer(path,access);
    std::string bytes;
    if (!request.SerializeToString(&bytes)||bytes.size()>ycl::max_message_bytes) throw ycl::Error("LOGIC_ENCODING");
    Reply reply;
    if (!reply.ParseFromString(dealer.exchange(bytes,timeout))||!reply.has_header()) throw ycl::Error("LOGIC_INVALID_REPLY");
    ycl::validate_reply_header(reply.header(),request.header());
    if (reply.header().result()!=ycl::v1::OK || ycl::monotonic_ns()>=request.header().deadline_monotonic_ns())
        throw ycl::Error("LOGIC_REPLY_UNCONFIRMED");
    return reply;
}
class Worker {
public:
    Worker(std::filesystem::path sdh_root,std::filesystem::path sch_root,std::string epoch,
           std::string safety_epoch,std::string sdg,std::string executor,std::string scg,
           std::optional<std::string> fixture,logger::Sink* sink=nullptr)
      : sdh_(std::move(sdh_root)),sch_(std::move(sch_root)),epoch_(std::move(epoch)),
        safety_epoch_(std::move(safety_epoch)),sdg_(std::move(sdg)),executor_(std::move(executor)),
        scg_(std::move(scg)),logic_(std::move(fixture)) {logic_.set_logger(sink);}
    Worker(std::filesystem::path writer,std::filesystem::path executor_path,std::string epoch,
           std::string sdg,std::string executor,std::string scg,
           ycl::SharedAccess write_access,ycl::SharedAccess command_access,logger::Sink* sink=nullptr)
      : epoch_(std::move(epoch)),sdg_(std::move(sdg)),executor_(std::move(executor)),scg_(std::move(scg)),
        operational_(true),writer_path_(std::move(writer)),command_path_(std::move(executor_path)),
        write_access_(write_access),command_access_(command_access) {logic_.set_logger(sink);}
    void run() {
        if (!operational_ && !read_restriction()) throw ycl::Error("TEST_RESTRICTION_UNCONFIRMED");
        publish();
        std::cout<<"ROBOT_LOGIC_READY "<<(operational_?"LIVE":"TEST")<<"\n"<<std::flush;
        while (running) {
            // All calls use the originally supplied generations. A loss is not
            // a new authority; no automatic reconnect to a replacement hub.
            const bool restriction_fixture=operational_ || read_restriction();
            if (!restriction_fixture) {
                logic_.authority_lost("TEST_RESTRICTION_UNCONFIRMED"); publish();
                throw ycl::Error("TEST_RESTRICTION_UNCONFIRMED");
            }
            cw::ProgramGuard guard;
            try { guard=query_guard(); } catch (...) {
                logic_.authority_lost("SCH_UNAVAILABLE"); if (!operational_) publish(); throw;
            }
            bool allowed=guard.allowed()&&guard.has_context()&&
                ycl::valid_id(guard.context().session_id())&&ycl::valid_id(guard.context().lease_id())&&
                ycl::valid_id(guard.context().epoch())&&ycl::monotonic_ns()<guard.expires_monotonic_ns();
            if (!allowed || (owner_ && !same_context(*owner_,guard.context()))) {
                logic_.authority_lost(operational_?"AUTHORITY_LOST":"TEST_AUTHORITY_LOST"); owner_.reset();
            }
            if (allowed && running) {
                cw::Request req=command(); req.mutable_claim();
                auto r=sch_call(req);
                if (!r.has_result()) throw ycl::Error("LOGIC_CLAIM_REPLY");
                if (r.result().code()=="OK") execute(r.result(),guard);
                else if (r.result().code()!="NO_WORK") throw ycl::Error("LOGIC_CLAIM_DENIED");
            }
            if (logic_.state().revision!=published_||ycl::monotonic_ns()>=next_publish_) publish();
            std::this_thread::sleep_for(std::chrono::milliseconds(50));
        }
        // TEST shutdown must not leave the last confirmed state RUN, even in a
        // disposable store. If publication fails, the process exits nonzero.
        logic_.authority_lost(operational_?"WORKER_STOPPING":"TEST_WORKER_STOPPING");
        if (!operational_) publish(); // actual grant retired by supervisor after process exit
    }
private:
    std::filesystem::path sdh_,sch_;
    std::string epoch_,safety_epoch_,sdg_,executor_,scg_;
    logic::Core logic_;
    bool operational_=false;
    std::filesystem::path writer_path_,command_path_;
    std::optional<ycl::SharedAccess> write_access_,command_access_;
    std::optional<cw::Context> owner_;
    sdh::Registry registry_;
    Ns seq_=0,published_=0,next_publish_=0;
    static bool same_context(const cw::Context& a,const cw::Context& b) {
        return a.session_id()==b.session_id()&&a.lease_id()==b.lease_id()&&a.epoch()==b.epoch();
    }
    cw::Request command() const { cw::Request r; *r.mutable_header()=ycl::make_request_header(executor_,timeout,scg_);return r; }
    cw::Reply sch_call(const cw::Request& r) {
        auto reply=exchange<cw::Request,cw::Reply>(operational_?command_path_:sch_/"exec.sock",r,command_access_);
        if (reply.namespace_id()!=(operational_?"LIVE":"TEST")||!reply.error_code().empty()) throw ycl::Error("LOGIC_SCH_NAMESPACE");
        return reply;
    }
    cw::ProgramGuard query_guard() {
        auto r=command(); r.mutable_program_guard();auto reply=sch_call(r);
        if (!reply.has_program_guard()) throw ycl::Error("LOGIC_GUARD_REPLY");
        return reply.program_guard();
    }
    bool read_restriction() {
        sw::Request r; *r.mutable_header()=ycl::make_request_header(epoch_,timeout,sdg_);
        r.mutable_snapshot()->set_registry_revision(registry_.revision());
        auto reply=exchange<sw::Request,sw::Reply>(sdh_/"snapshot.sock",r);
        if (!reply.has_snapshot()||reply.snapshot().store_mode()!=sw::TEST||
            reply.snapshot().registry_revision()!=registry_.revision()||reply.snapshot().generation()!=sdg_||
            reply.snapshot().schema_version()!=1) throw ycl::Error("LOGIC_SDH_NAMESPACE");
        // Explicit fixture, not evidence that real SSM has granted permission.
        // The only allowed evidence is deny-only and stays isolated in TEST.
        for (const auto& record:reply.snapshot().records()) if (record.id()=="system.safety.status") {
            if (record.source()!=sw::TEST||record.provenance()!=sw::FIXTURE||record.validity()!=sw::VALID||
                record.producer()!="system.safety.monitor"||record.producer_generation()!=safety_epoch_||
                !record.has_value()||!record.value().has_object()) return false;
            const auto& entries=record.value().object().entries();
            for (const auto& e:entries) if (e.key()=="physical_execution_allowed")
                return e.value().has_boolean()&&!e.value().boolean();
        }
        return false;
    }
    void publish() {
        const auto& state=logic_.state();
        sw::Request r; *r.mutable_header()=ycl::make_request_header(epoch_,timeout,sdg_);
        auto* p=r.mutable_publication();p->set_registry_revision(registry_.revision());
        if(seq_>=sdh::max_safe_integer) throw ycl::Error("LOGIC_SEQUENCE_LIMIT");
        p->set_sequence(++seq_);
        auto* s=p->add_samples();s->set_id("robot.program.status");s->set_validity(sw::VALID);s->set_provenance(operational_?sw::REPORTED:sw::FIXTURE);
        if (operational_) s->set_measurement_monotonic_ns(ycl::monotonic_ns());
        // No real Mission ID, no physical standstill, no persistent receipt.
        sdh::Value::Object data{{"mode",sdh::Value{std::string(logic::name(state.mode))}},
            {"program",sdh::Value{std::string(logic::name(state.program))}},
            {"revision",sdh::Value{static_cast<std::int64_t>(state.revision)}},
            {"namespace",sdh::Value{std::string(operational_?"LIVE":"TEST")}}, {"reason",sdh::Value{state.reason}},
            {"mission_id",sdh::Value{}},{"physical_execution_allowed",sdh::Value{false}},
            {"durable",sdh::Value{false}}};
        if (operational_) data.emplace("logic_instance",sdh::Value{executor_});
        if (!operational_) data.emplace("fixture_mission_id",state.fixture_mission?sdh::Value{*state.fixture_mission}:sdh::Value{});
        sdh::encode_wire_value(sdh::Value{data},s->mutable_value());
        auto reply=exchange<sw::Request,sw::Reply>(operational_?writer_path_:sdh_/"receiver.sock",r,write_access_);
        if (!reply.has_receipt()||reply.receipt().skipped_sequences()!=0) throw ycl::Error("LOGIC_PUBLICATION_UNCONFIRMED");
        if (operational_) {
            auto heartbeat=command(); auto* pulse=heartbeat.mutable_logic_pulse();
            pulse->set_sequence(seq_); pulse->set_observed_monotonic_ns(ycl::monotonic_ns());
            pulse->set_diagnostic_manual_idle(state.mode==logic::Mode::Man && state.program==logic::Program::Idle);
            pulse->set_program_idle(state.program==logic::Program::Idle);
            auto ack=sch_call(heartbeat);
            if (!ack.has_logic_receipt() || ack.logic_receipt().sequence()!=seq_)
                throw ycl::Error("LOGIC_PULSE_UNCONFIRMED");
        }
        published_=state.revision; next_publish_=ycl::monotonic_ns()+1000000000ULL;
    }
    void execute(const cw::Result& claim,const cw::ProgramGuard& guard) {
        if (!claim.has_operation()) throw ycl::Error("LOGIC_INVALID_CLAIM");
        const auto& op=claim.operation();
        const auto identity=sch::parse_request_id(op.request_id());
        if (op.command_id()!="program.transition"||op.lane()!=cw::NORMAL||op.state()!=cw::DISPATCHED||
            op.operational_logic()!=operational_||!op.has_program()||
            op.program().expected_logic_instance()!=(operational_?executor_:"")||!identity||identity->generation!=scg_||
            identity->start_by!=op.start_by_monotonic_ns()||!ycl::valid_id(op.operation_id())||
            op.program().action()<cw::SELECT_MAN||op.program().action()>cw::PROGRAM_FINISH)
            throw ycl::Error("LOGIC_UNSUPPORTED_OPERATION");
        auto req=command(); auto* b=req.mutable_begin();b->set_request_id(op.request_id());b->set_operation_id(op.operation_id());
        auto reply=sch_call(req);
        if (!reply.has_result()) throw ycl::Error("LOGIC_BEGIN_REPLY");
        auto& begun=reply.result();
        if (begun.code()!="OK") return; // refused by SCH; no local action
        if (!begun.has_operation()||begun.operation().operation_id()!=op.operation_id()||
            begun.operation().request_id()!=op.request_id()||begun.operation().state()!=cw::EXECUTING||
            !begun.operation().has_program()||begun.operation().program().SerializeAsString()!=op.program().SerializeAsString()||
            begun.operation().operational_logic()!=operational_||begun.replay()||
            (operational_?(!begun.logical_permit_until_monotonic_ns()||begun.test_permit_until_monotonic_ns()):
             (!begun.test_permit_until_monotonic_ns()||begun.logical_permit_until_monotonic_ns()))) throw ycl::Error("LOGIC_BEGIN_FENCE");
        const bool current=running&&ycl::monotonic_ns()<(operational_?begun.logical_permit_until_monotonic_ns():begun.test_permit_until_monotonic_ns())&&
            ycl::monotonic_ns()<guard.expires_monotonic_ns();
        auto code=logic_.apply(static_cast<logic::Action>(op.program().action()-1),op.program().expected_revision(),current);
        if (logic_.state().program==logic::Program::Run) owner_=guard.context(); else owner_.reset();
        // Publication precedes result; if either exchange is uncertain the
        // process terminates, no repeat Begin or automatic command redelivery.
        publish();
        auto report=command();auto* r=report.mutable_report();*r->mutable_operation()=*b;
        r->set_outcome(operational_?(code=="OK"?cw::LOGICAL_COMPLETED:cw::LOGICAL_FAILED):
                                   (code=="OK"?cw::TEST_COMPLETED:cw::TEST_FAILED));r->set_reason(code);
        auto done=sch_call(report);
        if(!done.has_result()||done.result().code()!="OK"||!done.result().has_operation()||
           done.result().operation().operation_id()!=op.operation_id()||
           done.result().operation().logical_confirmation()!=operational_||
           done.result().operation().test_confirmation()==operational_||
           done.result().operation().state()!=(code=="OK"?cw::COMPLETED:cw::FAILED)||
           done.result().operation().reason()!=code) throw ycl::Error("LOGIC_RESULT_UNCONFIRMED");
    }
};
}
int main(int argc,char** argv) {
    try {
        if (argc==12 && std::string(argv[1])=="--local") {
            if (getuid()==0 || getuid()!=geteuid() || getgid()!=getegid()) throw ycl::Error("LOGIC_IDENTITY");
            const auto su=sdh::local_identity(argv[3]), wg=sdh::local_identity(argv[4]);
            const auto cu=sdh::local_identity(argv[8]), cg=sdh::local_identity(argv[9]);
            if (su==cu || su==getuid() || cu==getuid() || wg!=getgid() || cg==wg)
                throw ycl::Error("LOGIC_CAPABILITY_IDENTITY");
            for (int i:{5,6,10,11}) if (!ycl::valid_id(argv[i])) throw ycl::Error("LOGIC_IDENTITY");
            std::signal(SIGTERM,stop); std::signal(SIGINT,stop);
            auto events=logger::make_live_client(logger::Source::RobotLogic,argv[10]);
            Worker worker(std::filesystem::path(argv[2])/"logic/receiver.sock",argv[7],
                          argv[5],argv[6],argv[10],argv[11],{su,wg},{cu,cg},events.get());
            worker.run(); std::cout<<"ROBOT_LOGIC_CLEAN_STOP\n"; return 0;
        }
        if (argc!=10||std::string(argv[1])!="--isolated-test"||getuid()==0||getuid()!=geteuid())
            throw ycl::Error("Usage: robot_logic_probe --isolated-test SDH_ROOT SCH_ROOT SDH_EPOCH SAFETY_EPOCH SDH_GENERATION EXEC_INSTANCE SCH_GENERATION FIXTURE_MISSION_OR_DASH");
        std::filesystem::path sdh(argv[2]),sch(argv[3]);
        if (sdh.filename().string().rfind("sdh-ipc-",0)!=0||sch.filename().string().rfind("sch-ipc-",0)!=0)
            throw ycl::Error("LOGIC_DISPOSABLE_ROOT_REQUIRED");
        for(int i=4;i<=8;++i) if(!ycl::valid_id(argv[i])) throw ycl::Error("LOGIC_IDENTITY");
        std::signal(SIGTERM,stop);std::signal(SIGINT,stop);
        Worker worker(sdh,sch,argv[4],argv[5],argv[6],argv[7],argv[8],
                      std::string(argv[9])=="-"?std::nullopt:std::optional<std::string>(argv[9]));
        worker.run();std::cout<<"ROBOT_LOGIC_CLEAN_STOP\n";return 0;
    } catch (const std::exception& e) {std::cerr<<"ROBOT_LOGIC_FAILED: "<<e.what()<<'\n';return 1;}
}

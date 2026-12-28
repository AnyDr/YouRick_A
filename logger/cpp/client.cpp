#include "client.hpp"
#include "../../libraries/ycl/cpp/protocol.hpp"
#include "logger_event_v1.pb.h"
#include <openssl/sha.h>
#include <chrono>
#include <fstream>
#include <optional>
#include <stdexcept>
#include <thread>
#include <sys/stat.h>
#include <unistd.h>

namespace yorik::logger {
namespace {
namespace w=yorik::logger::v1;
using Clock=std::chrono::steady_clock;
constexpr int timeout=100;
constexpr auto retry=std::chrono::milliseconds(100);
w::Source source_wire(Source s) {
    switch(s){case Source::Sch:return w::SCH;case Source::Ssm:return w::SSM;case Source::RobotLogic:return w::ROBOT_LOGIC;}
    throw std::invalid_argument("Logger source");
}
bool private_dir(const std::filesystem::path& p) {
    struct stat s{};
    return p.is_absolute() && std::filesystem::canonical(p)==p &&
        lstat(p.c_str(),&s)==0 && S_ISDIR(s.st_mode) && s.st_uid==getuid() && (s.st_mode&07777)==0700;
}
std::string boot_id() {
    std::ifstream input("/proc/sys/kernel/random/boot_id");
    std::string id;
    if(!(input>>id)||id.size()!=36) throw std::runtime_error("Logger boot identity unavailable");
    for(std::size_t i=0;i<id.size();++i) {
        char c=id[i];
        if(i==8||i==13||i==18||i==23) { if(c!='-') throw std::runtime_error("Logger boot identity"); }
        else if(!((c>='0'&&c<='9')||(c>='a'&&c<='f'))) throw std::runtime_error("Logger boot identity");
    }
    if(id=="00000000-0000-0000-0000-000000000000") throw std::runtime_error("Logger boot identity");
    return id;
}
w::Event wire_event(const Event& e,Source source,const std::string& instance,const std::string& boot) {
    w::Event v;
    v.set_event_id(ycl::uuid4());v.set_namespace_(w::TEST);v.set_source(source_wire(source));
    v.set_producer_instance(instance);v.set_boot_id(boot);v.set_observed_monotonic_ns(e.observed);
    constexpr w::Severity severities[]={w::NORMAL,w::NOTICE,w::WARNING,w::DEGRADED,w::CRITICAL};
    constexpr w::Phase phases[]={w::OBSERVED,w::ADMITTED,w::REJECTED,w::APPLIED,w::COMPLETED,
        w::FAILED,w::UNCERTAIN,w::RAISED,w::RESOLVED};
    constexpr w::Role roles[]={w::SYSTEM,w::INSPECTOR,w::DEVELOPER,w::OBSERVER};
    v.set_severity(severities[static_cast<unsigned>(e.severity)]);
    v.set_phase(phases[static_cast<unsigned>(e.phase)]);
    v.set_role(roles[static_cast<unsigned>(e.role)]);
    v.set_code(e.code.bytes.data());
    if(!e.reason.view().empty()) v.set_reason_code(e.reason.bytes.data());
    if(!e.request.view().empty()) v.set_request_id(e.request.bytes.data());
    if(!e.operation.view().empty()) v.set_operation_id(e.operation.bytes.data());
    if(!e.condition.view().empty()) v.set_condition_id(e.condition.bytes.data());
    return v;
}
// Match the existing Python Event.body() canonical ASCII JSON exactly.
// All tokens are validated ASCII without quotes/backslashes before enqueue.
std::string quote(const std::string& s) { return "\""+s+"\""; }
std::string hash_event(const w::Event& v) {
    const auto opt=[](bool present,const std::string& s){return present?quote(s):std::string("null");};
    const std::string json="{\"boot_id\":"+quote(v.boot_id())+
      ",\"code\":"+quote(v.code())+
      ",\"condition_id\":"+opt(v.has_condition_id(),v.condition_id())+
      ",\"event_id\":"+quote(v.event_id())+
      ",\"namespace\":"+quote(w::Namespace_Name(v.namespace_()))+
      ",\"observed_monotonic_ns\":"+std::to_string(v.observed_monotonic_ns())+
      ",\"observed_utc_ns\":null"+
      ",\"operation_id\":"+opt(v.has_operation_id(),v.operation_id())+
      ",\"phase\":"+quote(w::Phase_Name(v.phase()))+
      ",\"producer_instance\":"+quote(v.producer_instance())+
      ",\"reason_code\":"+opt(v.has_reason_code(),v.reason_code())+
      ",\"request_id\":"+opt(v.has_request_id(),v.request_id())+
      ",\"role\":"+quote(w::Role_Name(v.role()))+
      ",\"severity\":"+quote(w::Severity_Name(v.severity()))+
      ",\"source\":"+quote(w::Source_Name(v.source()))+"}";
    if(json.size()>2048) throw std::runtime_error("Logger canonical cap");
    unsigned char bytes[SHA256_DIGEST_LENGTH];
    if(!SHA256(reinterpret_cast<const unsigned char*>(json.data()),json.size(),bytes)) throw std::runtime_error("Logger SHA256");
    std::string result;result.reserve(64);
    for(auto byte:bytes){result+="0123456789abcdef"[byte>>4];result+="0123456789abcdef"[byte&15];}
    return result;
}
w::LoggerReply exchange(const std::filesystem::path& path,const w::LoggerRequest& req) {
    std::string bytes;
    if(!req.SerializeToString(&bytes)||bytes.size()>ycl::max_message_bytes) throw ycl::Error("LOGGER_ENCODING");
    ycl::LocalDealer dealer(path);
    auto raw=dealer.exchange(bytes,timeout);
    w::LoggerReply reply;
    if(raw.size()>ycl::max_message_bytes||!reply.ParseFromString(raw)||!reply.has_header()) throw ycl::Error("LOGGER_REPLY");
    ycl::validate_reply_header(reply.header(),req.header());
    if(reply.header().result()!=ycl::v1::OK) throw ycl::Error("LOGGER_NACK");
    return reply;
}
struct Pending {
    Event input{};
    std::optional<w::Event> wire;
    std::string hash;
    bool active=false;
    Clock::time_point next{};
};
}
struct Client::Impl {
    const std::filesystem::path ipc;
    const Source source;
    const std::string instance,boot;
    Outbox box;
    std::atomic<bool> stop{false};
    std::thread worker;
    Impl(const std::filesystem::path& root,Source s,std::string i)
        :ipc(root/"ipc"),source(s),instance(std::move(i)),boot(boot_id()) {
        if(root.filename().string().rfind("yorik-logger-",0)!=0||!private_dir(root)||!private_dir(ipc)||
           !ycl::valid_id(instance)||getuid()!=geteuid()) throw std::invalid_argument("Logger isolated root");
        (void)source_wire(source);
        worker=std::thread([this]{run();});
    }
    void close() noexcept { stop.store(true);if(worker.joinable())worker.join(); }
    void run() noexcept {
        Pending p[2];
        std::string generation;
        while(!stop.load()){
            for(bool critical:{true,false}) {
                auto& item=p[critical];
                if(!item.active){
                    if(!box.take(critical,item.input))continue;
                    item.active=true;
                }
                if(Clock::now()<item.next||stop.load())continue;
                try {
                    if(!item.wire) item.wire=wire_event(item.input,source,instance,boot);
                    if(item.hash.empty()) item.hash=hash_event(*item.wire);
                    if(generation.empty()){
                        w::LoggerRequest req;*req.mutable_header()=ycl::make_request_header(instance,timeout);
                        req.mutable_status();
                        const auto response=exchange(ipc/"read.sock",req);
                        if(!response.has_status()||!response.status().available()) throw ycl::Error("LOGGER_UNAVAILABLE");
                        generation=response.header().worker_generation();
                    }
                    w::LoggerRequest req;*req.mutable_header()=ycl::make_request_header(instance,timeout,generation);
                    *req.mutable_append()->mutable_event()=*item.wire;
                    const auto response=exchange(ipc/(critical?"critical.sock":"normal.sock"),req);
                    if(!response.has_append()) throw ycl::Error("LOGGER_APPEND_REPLY");
                    const auto& a=response.append();
                    if(a.state()==w::COMMITTED){
                        if(!a.has_receipt()||a.receipt().event_id()!=item.wire->event_id()||
                            !a.receipt().sequence()||a.receipt().sequence()>INT64_MAX||
                            a.receipt().sha256()!=item.hash) throw ycl::Error("LOGGER_BAD_RECEIPT");
                        box.settle(critical,true);item=Pending{};
                    }else if((a.state()==w::CONFLICT||a.state()==w::CAPACITY)&&!a.has_receipt()&&!a.created()){
                        box.settle(critical,false);item=Pending{};
                    }else throw ycl::Error("LOGGER_OUTCOME_UNKNOWN");
                }catch(...){
                    // Preserve immutable ID/payload on all uncertain delivery.
                    generation.clear();box.error(critical);item.next=Clock::now()+retry;
                }
            }
            std::this_thread::sleep_for(std::chrono::milliseconds(20));
        }
        for(bool critical:{true,false}){
            if(p[critical].active)box.abandon(critical);
            Event e;while(box.take(critical,e))box.abandon(critical);
        }
    }
};
Client::Client(const std::filesystem::path& root,Source source,std::string instance)
    :impl_(std::make_unique<Impl>(root,source,std::move(instance))){}
Client::~Client(){close();}
void Client::offer(const EventView& e) noexcept { impl_->box.offer(e); }
Counts Client::counts(bool critical) const noexcept {return impl_->box.counts(critical);}
void Client::close() noexcept {impl_->close();}
} // namespace yorik::logger

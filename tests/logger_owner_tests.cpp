#include "../logger/cpp/outbox.hpp"
#include "../logger/cpp/utc.hpp"
#include "../core/sch/core.hpp"
#include "../core/sch/ownership.hpp"
#include "../core/robot_logic/logic.hpp"
#include "../core/ssm/logger_events.hpp"
#include "registry_generated.hpp"
#include <chrono>
#include <iostream>
#include <stdexcept>
#include <string>
#include <thread>
#ifdef LOGGER_NATIVE_WIRE
#include "../logger/cpp/client.hpp"
#include "../libraries/ycl/cpp/transport.hpp"
#endif
namespace {
using namespace yorik;
void check(bool yes,const char* why){if(!yes)throw std::runtime_error(why);}
// Same owner methods used in services, including real decision and replay
// semantics; sacrificial logical operations only, no device or system calls.
void sch_events(logger::Sink& sink) {
    unsigned id=0;
    sch::Core core("generation",[&]{return "operation-"+std::to_string(++id);},100);
    core.set_logger(&sink);
    const std::uint64_t now=logger::observed_now(),deadline=now+4000000000ULL;
    const sch::Context ctx{"session","lease","epoch"};
    const sch::Capture photo{"CAM01","TEST_PROFILE",1};
    const sch::Authority a{ctx,sch::Role::Inspector,deadline+1000000000ULL,true,true,photo,true};
    const auto rid="generation:"+std::to_string(deadline)+":request";
    const auto denied="generation:"+std::to_string(deadline)+":denied";
    check(core.submit(denied,sch::registry::capture_id,ctx,photo,deadline,{},now).code!="OK","denied");
    auto r=core.submit(rid,sch::registry::capture_id,ctx,photo,deadline,a,now);
    check(r.code=="OK"&&r.operation,"admitted");
    check(core.submit(rid,sch::registry::capture_id,ctx,photo,deadline,a,now).replay,"replay");
    const sch::Core::Targets targets{sch::registry::capture_target};
    auto op=core.claim(sch::Lane::Normal,"executor",a,now,targets);
    check(op.code=="OK"&&op.operation,"claim");
    check(core.begin(sch::Lane::Normal,rid,op.operation->operation_id,"executor",a,now,targets).code=="OK","begin");
    check(core.report(sch::Lane::Normal,rid,op.operation->operation_id,"executor",sch::Outcome::Completed,now,targets).code=="OK","result");
    check(core.status(sch::Lane::Normal,rid).operation->state==sch::State::Completed,"lookup");
    check(core.protect("test-stop",sch::registry::stop_id,sch::Trigger::Protective,now).code=="OK","protection");
    check(core.diagnostics().protective_latched,"latched independently");
    sch::Ownership own([&]{return "owner-"+std::to_string(++id);}, &sink);
    own.view(now);own.view(now);
    own.inhibit();own.view(now);own.view(now);
}
void logic_events(logger::Sink& sink) {
    logic::Core c;
    c.set_logger(&sink);
    check(c.apply(logic::Action::Start,1,true)=="MISSION_REQUIRED","no fabricated mission");
    check(c.apply(logic::Action::SelectAuto,1,true)=="OK","mode");
    check(c.apply(logic::Action::SelectAuto,2,true)=="OK","no duplicate change");
    check(c.apply(logic::Action::SelectMan,2,false)=="AUTHORITY_DENIED","denied");
}
void ssm_events(logger::Sink& sink) {
    ssm::LoggerEvents l(&sink);
    const auto t=logger::observed_now();
    l.observe(ssm::RestrictionCause::SdhUnavailable,true,t);
    l.observe(ssm::RestrictionCause::SdhUnavailable,true,t+1);
    l.observe(ssm::RestrictionCause::HardwareUnqualified,true,t+2);
    l.observe(ssm::RestrictionCause::HardwareUnqualified,false,t+3);
    l.observe(ssm::RestrictionCause::HardwareUnqualified,false,t+4);
}
void utc_checks() {
    constexpr std::uint64_t real=1798476000ULL*logger::ns_per_second,mono=60000000000ULL;
    check(!logger::rtc_evidence(false,real/logger::ns_per_second,real,real/logger::ns_per_second),"RTC must initialize clock");
    check(!logger::rtc_evidence(true,0,real,real/logger::ns_per_second),"reset RTC");
    check(!logger::rtc_evidence(true,real/logger::ns_per_second,real,0),"missing saved clock");
    check(logger::rtc_evidence(true,real/logger::ns_per_second,real,real/logger::ns_per_second-10),"offline RTC");
    check(!logger::qualify_offset(0,mono,real,false),"plausible date without evidence");
    const auto offset=logger::qualify_offset(0,mono,real,true);
    check(offset==real-mono,"qualified UTC offset");
    check(logger::qualify_offset(offset,mono+100,real+100,false)==offset,"holdover without network");
    check(!logger::qualify_offset(offset,mono,real+logger::ns_per_second,false),"unqualified step");
    check(logger::event_utc(offset,mono-100,mono,real,mono)==real-100,"observation instant");
    check(!logger::event_utc(offset,mono,mono,real+logger::ns_per_second,mono),"step during owner offer");
    check(!logger::event_utc(offset,mono-2*logger::ns_per_second,mono,real,mono),"stale observation");
    logger::Outbox box;logger::Event e;
    box.offer({mono,logger::Severity::Notice,logger::Phase::Observed,logger::Role::System,"TEST_UTC",{},{},{},{},real});
    check(box.take(false,e)&&e.utc==real&&e.observed==mono,"immutable outbox clock pair");
    box.offer({mono,logger::Severity::Notice,logger::Phase::Observed,logger::Role::System,"TEST_NO_UTC"});
    check(box.take(false,e)&&e.utc==0,"optional UTC stays absent");
    std::cout<<"LOGGER_UTC_CLOCK_PASS\n";
}
void pure() {
    utc_checks();
    logger::Outbox sch,ssm,logic;
    sch_events(sch);ssm_events(ssm);logic_events(logic);
    check(sch.counts(false).accepted==6&&sch.counts(true).accepted==2,"SCH exact transitions not replay");
    check(ssm.counts(false).accepted==2&&ssm.counts(true).accepted==2,"SSM semantic changes");
    check(logic.counts(false).accepted==3&&!logic.counts(true).accepted,"Logic initial/on-change");
    logger::Event e;int admissions=0,completions=0;
    while(sch.take(false,e)){
        if(e.phase==logger::Phase::Admitted){++admissions;check(e.role==logger::Role::Inspector,"pinned admission role");}
        if(e.phase==logger::Phase::Completed)++completions;
        check(e.request.view().find("lease")==std::string_view::npos,"no lease");
    }
    check(admissions==1&&completions==1,"one admission and completion");
    logger::Outbox saturated;
    const logger::EventView v{logger::observed_now(),logger::Severity::Notice,logger::Phase::Observed,logger::Role::System,"TEST"};
    for(int i=0;i<200;++i)saturated.offer(v);
    check(saturated.counts(false).accepted==128&&saturated.counts(false).dropped==72,"normal bound");
    auto c=v;c.severity=logger::Severity::Critical;
    for(int i=0;i<40;++i)saturated.offer(c);
    check(saturated.counts(true).accepted==32&&saturated.counts(true).dropped==8,"critical reserve");
    auto bad=v;bad.code="bad token"; saturated.offer(bad);
    check(saturated.counts(false).invalid==1,"invalid explicit");
    // Run actual authority/protection decisions despite fully occupied lanes.
    sch_events(saturated);
    check(saturated.counts(true).dropped==10,"protection still executes despite logger saturation");
    // SPSC wrap / concurrent ownership and exact accounting.
    logger::Outbox parallel;
    std::atomic<bool> finished{false};std::uint64_t popped=0;
    std::thread worker([&]{logger::Event x;while(!finished.load()){
        if(parallel.take(false,x))++popped;else std::this_thread::yield();
    }while(parallel.take(false,x))++popped;});
    for(int i=0;i<100000;++i)parallel.offer(v);
    finished.store(true);worker.join();
    const auto stats=parallel.counts(false);
    check(stats.accepted==popped&&stats.accepted+stats.dropped==100000,"SPSC accounting");
    std::cout<<"LOGGER_OWNER_OUTBOX_PASS\n";
}
#ifdef LOGGER_NATIVE_WIRE
void native(const std::filesystem::path& root) {
    logger::Client sch(root,logger::Source::Sch,ycl::uuid4());
    logger::Client ssm(root,logger::Source::Ssm,ycl::uuid4());
    logger::Client logic(root,logger::Source::RobotLogic,ycl::uuid4());
    sch.offer({logger::observed_now(),logger::Severity::Critical,logger::Phase::Observed,logger::Role::System,
        "TEST_UTC",{},{},{},{},1798476000000000000ULL});
    sch_events(sch);ssm_events(ssm);logic_events(logic);
    using namespace std::chrono;
    const auto deadline=steady_clock::now()+seconds(30);
    bool buffered=false;
    while(steady_clock::now()<deadline) {
        bool all=true,uncertain=false;
        for(auto* c:{&sch,&ssm,&logic}) for(bool critical:{false,true}){
            const auto v=c->counts(critical);
            check(!v.invalid&&!v.refused&&!v.dropped,"unexpected producer loss/refusal");
            all&=v.committed==v.accepted;uncertain|=v.uncertain>0;
        }
        if(uncertain&&!buffered){std::cout<<"LOGGER_NATIVE_BUFFERED\n"<<std::flush; buffered=true;}
        if(all){check(buffered,"outage not exercised");sch.close();ssm.close();logic.close();
            std::cout<<"LOGGER_NATIVE_CLIENT_PASS\n"<<std::flush;return;}
        std::this_thread::sleep_for(milliseconds(20));
    }
    throw std::runtime_error("native delivery deadline");
}
#endif
}
int main(int argc,char** argv){
    try{
#ifdef LOGGER_NATIVE_WIRE
        if(argc==2){native(argv[1]);return 0;}
#else
        (void)argv;
#endif
        if(argc!=1)throw std::runtime_error("unexpected args");
        pure();
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}

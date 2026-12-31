#include "core.hpp"
#include "safety_fence.hpp"
#include "motion_speed.hpp"
#include "power.hpp"
#include "registry_generated.hpp"
#include "../libraries/sch/request_id.hpp"

#include <iostream>
#include <stdexcept>
#include <string>

using namespace yorik::sch;
namespace {
constexpr Ns ms = 1000000;
constexpr Ns base = 10000 * ms;
const Context ctx{"session", "lease", "epoch"};
const Capture photo{"CAM01", "TEST_PROFILE", 1};
const Authority authority{ctx, Role::Inspector, base + 100000 * ms, true, true, photo, true};
constexpr Ns start_by = base + 4000 * ms;
const Core::Targets camera_targets{registry::capture_target};
const Core::Targets logic_targets{registry::program_target};
const Core::Targets all_targets{registry::normal_targets.begin(), registry::normal_targets.end()};
std::string rid(const std::string& nonce, Ns deadline = start_by, const std::string& generation = "generation") {
    return generation + ":" + std::to_string(deadline) + ":" + nonce;
}

void check(bool yes, const char* text) {
    if (!yes) throw std::runtime_error(text);
}
struct Fixture {
    unsigned counter = 0;
    Core core{"generation", [this] { return "operation-" + std::to_string(++counter); }, 100};
    Result submit(const std::string& id, const Authority& a = authority, Ns now = base,
                  Ns deadline = start_by) {
        return core.submit(rid(id, deadline), registry::capture_id, ctx, photo, deadline, a, now);
    }
    Operation claim(Ns now = base, const Authority& a = authority, Lane lane = Lane::Normal,
                    const std::string& executor = "executor", const Core::Targets& targets = all_targets) {
        auto r = core.claim(lane, executor, a, now, targets);
        check(r.code == "OK" && r.operation && r.operation->state == State::Dispatched, "claim");
        return *r.operation;
    }
    Result begin(const Operation& op, Ns now = base, const Authority& a = authority,
                 const std::string& executor = "executor") {
        return core.begin(op.lane, op.request_id, op.operation_id, executor, a, now, all_targets);
    }
    Result report(const Operation& op, Outcome outcome = Outcome::Completed, Ns now = base,
                  const std::string& executor = "executor") {
        return core.report(op.lane, op.request_id, op.operation_id, executor, outcome, now, all_targets);
    }
};
void speed_selection() {
    MotionSpeed speed;
    check(speed.revision()==1 && speed.selected_percent()==25,"boot starts at 25 percent");
    check(MotionSpeed::options==std::array<std::uint32_t,4>{25,50,75,100},"exact catalogue");
    for (auto v: {0u,15u,24u,26u,99u,101u,250u,4974u,4294967295u})
        check(std::string(speed.select(v,1,true,true))=="INVALID_MOTION_SPEED","reject arbitrary or legacy limit");
    check(std::string(speed.select(50,1,false,true))=="MOTION_CONTEXT_FENCE","wrong authority");
    check(std::string(speed.select(50,1,true,false))=="MOTION_SPEED_NOT_READY","active gesture");
    check(std::string(speed.select(50,0,true,true))=="MOTION_SPEED_REVISION_CHANGED","missing revision");
    yorik::motion::Mecanum model(yorik::motion::original_mecanum);
    const std::array<int,4> caps{237,475,712,950};
    const std::array<int,4> turn_caps{31,47,63,80};
    for (std::size_t n=0;n<MotionSpeed::options.size();++n) {
        const auto v=MotionSpeed::options[n];
        const auto previous=speed.revision();
        auto expected=previous+(speed.selected_percent()!=v);
        check(std::string(speed.select(v,previous,true,true))=="OK","catalogue accepted");
        check(speed.selected_percent()==v && speed.revision()==expected,"confirmed revision");
        if(expected!=previous)
            check(std::string(speed.select(v,previous,true,true))=="MOTION_SPEED_REVISION_CHANGED","no stale request replay");
        check(std::string(speed.select(v,expected,true,true))=="OK" && speed.revision()==expected,"unchanged selection");
        check(speed.limits(0).translation_mps==0,"unqualified yaw retains inhibit");
        const auto limits=speed.limits(MotionSpeed::turn_max_radps);
        check(limits.wheel_rpm==caps[n] &&
            std::abs(limits.yaw_radps-turn_caps[n]*MotionSpeed::rpm_to_yaw)<1e-12,
            "common wheel ceiling and profile turn ceiling");
        check(std::abs(speed.limits(0.3).yaw_radps-0.3)<1e-12,"lower yaw ceiling never raised");
        const auto pivot=model.inverse({0,0,limits.yaw_radps},limits);
        check(pivot.has_value(),"full pivot valid");
        for(auto rpm:pivot->raw) check(std::abs(rpm)==turn_caps[n],"exact profile pivot cap");
        for(double direction:{-1.0,1.0}) {
            const auto full=model.inverse({direction*limits.translation_mps,0,0},limits);
            check(full.has_value(),"full drive valid");
            for(auto rpm:full->raw) check(std::abs(rpm)==caps[n],"exact full drive ceiling");
            const auto combined=model.inverse({direction*limits.translation_mps,limits.translation_mps*0.5,limits.yaw_radps},limits);
            check(combined.has_value(),"combined drive/slide/turn valid");
            for(auto rpm:combined->raw) check(std::abs(rpm)<=caps[n] && (rpm==0||std::abs(rpm)>=15),"combined common ceiling and floor");
            const auto min=model.inverse({direction*15*MotionSpeed::pi*0.100/60.0,0,0},limits);
            check(min.has_value(),"minimum velocity valid");
            for(auto rpm:min->raw) check(std::abs(rpm)==15,"15 RPM achievable at every profile");
            const auto low=model.inverse({direction*12*MotionSpeed::pi*0.100/60.0,0,0},limits);
            check(low.has_value(),"subminimum valid");
            for(auto rpm:low->raw) check(rpm==0,"subminimum never boosted");
        }
        const auto zero=model.inverse({},limits);
        check(zero && zero->raw==yorik::motion::CommandRpm{},"neutral remains zero");
        const auto slide=model.inverse({0,limits.translation_mps*0.5,0},limits);
        check(slide && slide->raw[0]<0 && slide->raw[1]<0 && slide->raw[2]>0 && slide->raw[3]>0,"physical left wheel signs");
        const auto right=model.inverse({0,-limits.translation_mps*0.5,0},limits);
        check(right && right->raw[0]>0 && right->raw[1]>0 && right->raw[2]<0 && right->raw[3]<0,"physical right wheel signs");
    }
    check(MotionSpeed{}.selected_percent()==25,"restart restores default");
    std::cout << "MOTION_SPEED_PERCENT_SELECTION_CAS_AND_LIMITS PASS\n";
}
void safety() {
    SafetyFence fence;
    check(std::string(fence.status(base))=="SSM_UNAVAILABLE","cold SSM");
    check(!fence.receive(1,base+1,"HARDWARE_UNQUALIFIED",base),"future refused");
    check(!fence.receive(1,base,"ALLOW",base),"allow refused");
    check(fence.receive(1,base,"HARDWARE_UNQUALIFIED",base),"deny accepted");
    check(!fence.receive(1,base+1,"SDH_UNAVAILABLE",base+1),"replay refused");
    check(!fence.receive(2,base,"SDH_UNAVAILABLE",base+1),"old observation refused");
    check(std::string(fence.status(base+SafetyFence::freshness_ns))=="SSM_UNAVAILABLE","expiry");
    SafetyFence motion;
    check(!motion.motion_deadline(base),"no cold motion scope");
    check(!motion.receive(1,base,"SDH_UNAVAILABLE",base,0,0,0,base+ms),"unavailable cannot grant evidence");
    check(!motion.receive(1,base,"HARDWARE_UNQUALIFIED",base,0,0,0,base),"expired scope refused");
    check(!motion.receive(1,base,"HARDWARE_UNQUALIFIED",base,0,0,0,base+SafetyFence::freshness_ns+1),"scope too long");
    check(motion.receive(1,base,"OBSERVATIONS_INCOMPLETE",base,0,0,0,base+2*ms),"independent motion scope");
    check(motion.motion_deadline(base+ms)==base+2*ms,"original source deadline");
    check(!motion.capture_allowed(base) && !motion.storage_settled(base),"scope not transferable");
    check(std::string(motion.status(base))=="OBSERVATIONS_INCOMPLETE","global restriction remains");
    check(!motion.motion_deadline(base+2*ms),"source expiry");
    check(motion.receive(2,base+ms,"HARDWARE_UNQUALIFIED",base+ms,0,0,0,base+10*ms),"new observation");
    check(motion.receive(3,base+2*ms,"SDH_UNAVAILABLE",base+2*ms),"scope revoked");
    check(!motion.motion_deadline(base+2*ms),"revocation immediate");
    check(!SafetyFence{}.motion_deadline(base+2*ms),"new lifetime no scope");
    Fixture f;
    auto denied=authority; denied.safety_allows_capture=false;
    check(f.submit("deny",denied).code=="SSM_RESTRICTED","deny admission");
    check(f.submit("accepted").code=="OK","test authority only");
    auto op=f.claim();
    check(f.begin(op,base,denied).code!="OK","deny begin");
}
void power_fences() {
    check(power_motion_wait_complete(base,base,true),"power may proceed with evidence");
    check(!power_motion_wait_complete(base,base,false),"allow protective stop observation");
    check(!power_motion_wait_complete(base,base+2000*ms-1,false),"bounded wait before deadline");
    check(power_motion_wait_complete(base,base+2000*ms,false),"unknown motion cannot veto power forever");
    check(!power_motion_wait_complete(base,base-1,true),"invalid observation time");
    Fixture f;
    auto ready=authority; ready.power_ready=true;
    // Missing physical STOP evidence must not veto an otherwise authorised OS power request.
    ready.program_motion_settled=false;
    auto submit=[&](const Authority& a, const std::string& id="power") {
        return f.core.submit_power(rid(id),registry::power_id,ctx,PowerAction::Reboot,start_by,a,base);
    };
    check(submit(authority).code=="POWER_NOT_READY","power requires confirmed readiness");
    auto observer=ready;observer.role=Role::Observer;
    check(submit(observer).code=="AUTHORITY_DENIED","observer denied");
    check(f.submit("photo").code=="OK","queued photo");
    check(submit(ready).code=="OPERATIONS_PENDING","no interruption of queued operation");
    auto op=f.claim();check(f.begin(op).code=="OK","photo begins");
    check(submit(ready).code=="OPERATIONS_PENDING","no interruption of executing operation");
    f.report(op);
    auto request=submit(ready);
    check(request.code=="OK"&&request.operation->state==State::Preparing&&f.core.power_fenced(),"power admitted and fenced");
    check(submit(ready).replay,"no duplicate power admission");
    check(submit(ready,"second").code=="POWER_FENCED","no second operation");
    check(f.submit("new-photo").code=="POWER_FENCED","no new capture");
    f.core.power_started(base+ms);
    f.core.power_result(State::Completed,"OS_REQUEST_ACCEPTED",base+2*ms);
    check(f.core.status(Lane::Normal,rid("power")).operation->state==State::Completed,"OS acknowledgement only");
    SafetyFence fence;
    check(!fence.storage_settled(base),"no cold evidence");
    check(fence.receive(1,base,"HARDWARE_UNQUALIFIED",base,0,base-ms,base+ms),"source settled evidence");
    check(fence.storage_settled(base)&&!fence.storage_settled(base,base),"must observe after admission");
    check(!fence.storage_settled(base+ms),"storage freshness independent");
    check(!fence.receive(2,base+ms,"SDH_UNAVAILABLE",base+ms,0,base,base+2*ms),"no fabricated storage evidence");
    Fixture restored;restored.core.restore_power_fence();
    check(restored.core.submit_power(rid("new"),registry::power_id,ctx,PowerAction::Shutdown,start_by,ready,base).code=="POWER_FENCED","restart remains fenced");
    // Marker only: no process spawn and no hardware action.
    char directory[]="/tmp/yorik-power-fence-XXXXXX";
    const auto root=::mkdtemp(directory);
    check(root!=nullptr,"temporary marker directory");
    const auto marker=std::filesystem::path(root)/"power.fence";
    PowerExecutor executor(marker);
    check(!executor.fenced()&&executor.mark()&&executor.fenced()&&!executor.mark(),"exclusive boot marker");
    check(PowerExecutor(marker).fenced(),"same boot restart detects marker");
    std::filesystem::remove_all(root);
}
void request_identity_validation() {
    const auto valid=rid("valid");
    const auto identity=parse_request_id(valid);
    check(identity&&identity->generation=="generation"&&identity->start_by==start_by,"canonical identity");
    for (const auto* bad : {"generation:01:nonce", "generation:+1:nonce", "generation:-1:nonce",
                           "generation:18446744073709551616:nonce", "generation:1:nonce:sub",
                           "generation:1:", ":1:nonce", "generation::nonce", "legacy-uuid"})
        check(!parse_request_id(bad),"invalid ID syntax");
}
void validation() {
    Fixture f;
    check(f.core.submit(rid("id"), "unknown", ctx, photo, start_by, authority, base).code ==
          "INVALID_COMMAND", "unknown command");
    check(f.core.submit(rid("id"), registry::capture_id, ctx, {"CAM01", "", 0}, start_by,
                        authority, base).code == "INVALID_COMMAND", "bad parameters");
    check(f.core.submit(rid("id"), registry::capture_id, ctx, {"CAM02", "TEST_PROFILE", 1},
                        start_by, authority, base).code == "CAPABILITY_UNAVAILABLE", "unready camera");
    auto a = authority;
    a.role = Role::Observer;
    check(f.submit("id", a).code == "AUTHORITY_DENIED", "Observer");
    a = authority; a.context.epoch = "old";
    check(f.submit("id", a).code == "AUTHORITY_DENIED", "old authority");
    a = authority; a.expires = base;
    check(f.submit("id", a).code == "AUTHORITY_DENIED", "expired lease");
    a = authority; a.manual = false;
    check(f.submit("id", a).code == "MODE_DENIED", "auto mode");
    check(f.submit("id", authority, base, base).code == "INVALID_START_DEADLINE", "expired deadline");
    check(f.submit("id", authority, base, base + 5001 * ms).code == "INVALID_START_DEADLINE",
          "excess deadline");
    check(f.core.diagnostics().retained == 0, "denial mutated ledger");
    check(f.submit("id").operation->state == State::Queued, "valid admission");
}
void lifecycle() {
    Fixture f;
    const auto a = f.submit("one");
    check(a.code == "OK" && a.operation && !a.replay && a.permit_until == 0, "admitted not begun");
    const auto duplicate = f.submit("one");
    check(duplicate.replay && duplicate.operation->operation_id == a.operation->operation_id,
          "idempotent admission");
    check(f.core.submit(rid("one"), registry::capture_id, ctx, photo, start_by + ms, authority, base).code == "REQUEST_CONFLICT", "conflict");
    check(f.submit("two").code == "OK", "queue 2");
    check(f.core.claim(Lane::Protective, "stop-exec", Authority{}, base, all_targets).code == "NO_WORK",
          "idle protective polling cannot revoke normal authority");
    const auto op = f.claim();
    check(op.request_id == rid("one"), "FIFO");
    check(f.core.claim(Lane::Normal, "executor", authority, base, all_targets).code == "NO_WORK", "single active");
    check(f.report(op).code == "RESULT_WITHOUT_BEGIN", "no false completion");
    check(f.begin(op, base, authority, "wrong").code == "EXECUTOR_FENCE", "executor binding");
    const auto grant = f.begin(op);
    check(grant.operation->state == State::Executing && grant.permit_until > base &&
          grant.permit_until <= grant.operation->result_by, "begin");
    check(f.begin(op).code == "BEGIN_DENIED", "one-shot begin");
    check(!f.core.status(Lane::Normal, rid("one")).permit_until, "query no permit");
    auto forged = op; forged.operation_id = "other-op";
    check(f.report(forged).code == "EXECUTOR_FENCE", "operation fence");
    auto done = f.report(op);
    check(done.operation->state == State::Completed && done.operation->test_confirmation, "TEST result");
    check(f.report(op).replay, "result replay");
    check(f.report(op, Outcome::Failed).code == "RESULT_CONFLICT", "conflicting result");
    check(f.claim().request_id == rid("two"), "next FIFO");
}
void preexecution_expiry() {
    Fixture f;
    check(f.submit("one").code == "OK", "admit");
    auto changed = authority; changed.context.lease = "replacement";
    check(f.core.claim(Lane::Normal, "executor", changed, base, all_targets).code == "NO_WORK", "revoke before claim");
    check(f.core.status(Lane::Normal, rid("one")).operation->state == State::Rejected, "queued revoked");
    check(f.submit("two").code == "OK", "admit second");
    const auto op = f.claim();
    check(f.begin(op, base, changed).code == "BEGIN_DENIED", "revoke after dispatch");
    check(f.report(op).code == "RESULT_WITHOUT_BEGIN", "no begin proof");
    check(f.submit("three", authority, base, base + ms).code == "OK", "admit expiring");
    const auto expiring = f.claim();
    check(f.begin(expiring, base + ms).code == "BEGIN_DENIED", "deadline boundary");
    check(f.core.status(Lane::Normal, rid("three", base + ms)).operation->state == State::Expired, "expired unstarted");
    check(f.submit("four").code == "OK", "admit fresh");
    check(f.claim().request_id == rid("four"), "unstarted active slot released");
}
void uncertain_and_reconcile() {
    Fixture f;
    f.submit("one"); f.submit("two");
    auto op = f.claim();
    check(f.begin(op).code == "OK", "start");
    f.core.advance(authority, base + 100 * ms);
    check(f.core.status(Lane::Normal, rid("one")).operation->state == State::Uncertain, "timeout uncertain");
    check(f.core.claim(Lane::Normal, "executor", authority, base + 101 * ms, all_targets).code == "NO_WORK",
          "unknown blocks resource");
    check(f.begin(op, base + 101 * ms).code == "BEGIN_DENIED", "never redispatch uncertain");
    check(f.report(op, Outcome::Cancelled, base + 102 * ms).operation->state == State::Cancelled,
          "confirmed cancellation");
    check(f.claim(base + 103 * ms).request_id == rid("two"), "reconciled resource");
    Fixture g;
    g.submit("one"); auto running = g.claim(); check(g.begin(running).code == "OK", "start");
    g.core.advance(Authority{}, base + ms);
    check(g.core.status(Lane::Normal, rid("one")).operation->state == State::Uncertain,
          "authority loss not physical cancellation");
    check(g.report(running, Outcome::Failed, base + 2 * ms).operation->state == State::Failed,
          "explicit failure");
}
void protection() {
    Fixture f;
    f.submit("running");
    auto running = f.claim();
    f.begin(running);
    for (std::size_t i = 0; i < queue_capacity; ++i)
        check(f.submit("queued-" + std::to_string(i)).code == "OK", "fill queue");
    check(f.submit("overflow").code == "BUSY", "normal overflow");
    auto p1 = f.core.protect("stop1", registry::stop_id, Trigger::Protective, base);
    auto p0 = f.core.protect("stop0", registry::stop_id, Trigger::Emergency, base);
    check(p1.code == "OK" && p0.code == "OK" && f.core.diagnostics().emergency_latched,
          "independent protection admission");
    check(f.core.diagnostics().queued == 0 && f.core.diagnostics().normal_active, "inhibit cancels unstarted only");
    check(f.core.status(Lane::Normal, rid("running")).operation->state == State::Uncertain, "running unknown");
    check(f.submit("new").code == "PROTECTIVE_INHIBIT", "sticky inhibit");
    auto emergency = f.claim(base, authority, Lane::Protective, "stop-exec");
    check(emergency.trigger == Trigger::Emergency, "P0 first");
    // P0 awaiting its executor result does not serialize protection on normal active.
    check(f.begin(emergency, base, Authority{}, "stop-exec").code == "OK", "protect no ordinary lease");
    check(f.claim(base, authority, Lane::Protective, "stop-exec").trigger == Trigger::Protective,
          "separate P1 slot");
    check(f.core.protect("stop1", registry::stop_id, Trigger::Protective, base).replay, "protect replay");
    check(f.core.protect("stop1", registry::stop_id, Trigger::Emergency, base).code == "REQUEST_CONFLICT",
          "protect id conflict");
    check(f.core.protect("stop2", registry::stop_id, Trigger::Protective, base).code == "ALREADY_LATCHED",
          "coalesced protection not new success");
    check(f.report(emergency, Outcome::Completed, base, "stop-exec").operation->test_confirmation,
          "test-only stop");
    check(f.submit("still-denied").code == "PROTECTIVE_INHIBIT", "result does not clear latch");
    check(f.report(running).operation->state == State::Completed, "preserve already acquired outcome");
    Fixture g;
    g.core.protect("prior-stop", registry::stop_id, Trigger::Protective, base);
    auto prior = g.claim(base, Authority{}, Lane::Protective, "stop-exec");
    check(g.begin(prior, base, Authority{}, "stop-exec").code == "OK", "P1 executing");
    check(g.core.protect("emergency", registry::stop_id, Trigger::Emergency, base).code == "OK",
          "P0 accepted during P1 execution");
    check(g.claim(base, Authority{}, Lane::Protective, "stop-exec").trigger == Trigger::Emergency,
          "P0 does not wait on P1 result");
}
void bounded_ledger() {
    Fixture f;
    auto both = authority; both.test_logic_ready = true;
    const auto quota = ledger_capacity / registry::normal_targets.size();
    auto program = [&](const std::string& id, Ns now, Ns deadline) {
        return f.core.submit_program(id, registry::program_id, ctx, {ProgramAction::Pause,1}, deadline, both, now);
    };
    for (std::size_t i = 0; i < quota; ++i) {
        check(f.submit("id-" + std::to_string(i), both).code == "OK", "admit to resource ledger");
        const auto op = f.claim(base,both);
        check(f.begin(op,base,both).code == "OK", "begin to ledger");
        check(f.report(op).code == "OK", "finish to ledger");
    }
    check(f.core.diagnostics().retained == quota, "resource bound");
    check(f.submit("overflow",both).code == "BUSY", "no eviction before retention");
    check(f.submit("id-0",both).replay, "old id retained");
    for (std::size_t i = 0; i < quota; ++i) {
        check(program(rid("p-"+std::to_string(i)),base,start_by).code=="OK","other resource reserved");
        const auto op=f.claim(base,both);
        check(f.begin(op,base,both).code=="OK","program begin");
        check(f.core.report(op.lane,op.request_id,op.operation_id,"executor",Outcome::Completed,base,logic_targets,"OK").code=="OK","program finish");
    }
    check(f.core.diagnostics().retained==ledger_capacity,"global bound");
    check(program(rid("overflow-p"),base,start_by).code=="BUSY","program quota");
    check(f.core.diagnostics().retained==ledger_capacity,"no overflow mutation");
    f.core.advance(both,base+terminal_retention_ns-1);
    check(f.core.status(Lane::Normal,rid("id-0")).code=="OK","retain full window");
    const auto later=base+terminal_retention_ns;
    f.core.advance(both,later);
    check(f.core.diagnostics().retained==0,"terminal reclamation");
    check(f.core.status(Lane::Normal,rid("id-0")).code=="NOT_FOUND","evicted explicit unknown");
    check(f.core.submit(rid("id-0"),registry::capture_id,ctx,photo,start_by,both,later).code=="INVALID_START_DEADLINE","old ID expired");
    check(f.core.submit(rid("id-0"),registry::capture_id,ctx,photo,later+ms,both,later).code=="INVALID_REQUEST_ID","old ID with altered deadline refused");
    Core restarted{"new-generation", [] { return "operation-new"; }};
    check(restarted.submit(rid("id-0"),registry::capture_id,ctx,photo,start_by,authority,base).code=="INVALID_REQUEST_ID","previous generation denied even before expiry");
    check(restarted.status(Lane::Normal,rid("id-0")).code=="NOT_FOUND","RAM only on restart");
    check(restarted.claim(Lane::Normal,"executor",authority,base,all_targets).code=="NO_WORK","no startup replay");

    // Simulated monotonic time, not a physical rate or Pi latency claim.
    Fixture stress;
    auto a = both; a.expires = base+1000000ULL*ms;
    for (unsigned i=0; i<100000; ++i) {
        const auto now=base+200ULL*ms*i;
        a.expires=now+10000*ms;
        const auto deadline=now+4000*ms;
        const auto req=rid("stress-"+std::to_string(i),deadline);
        const bool robot=i%2==0;
        const auto r=robot ? stress.core.submit_program(req,registry::program_id,ctx,{ProgramAction::Pause,1},deadline,a,now)
                           : stress.core.submit(req,registry::capture_id,ctx,photo,deadline,a,now);
        check(r.code=="OK","long-running ledger admission");
        const auto op=stress.claim(now,a);
        check(stress.begin(op,now,a).permit_until>now,"stress begin");
        check(stress.core.report(op.lane,op.request_id,op.operation_id,"executor",Outcome::Completed,now,all_targets,robot?"OK":"").code=="OK","stress result");
        check(stress.core.diagnostics().retained<=ledger_capacity,"stress memory bound");
    }
    check(stress.core.diagnostics().admitted==100000,"100k admitted");
    check(stress.core.protect("stress-stop",registry::stop_id,Trigger::Emergency,base+200ULL*ms*100000).code=="OK","protection independent of ledger");
}
void independent_resources() {
    Fixture f;
    auto a=authority; a.test_logic_ready=true;
    const auto capture=f.submit("capture",a);
    check(capture.code=="OK","capture admitted");
    check(f.core.claim(Lane::Normal,"logic",a,base,logic_targets).code=="NO_WORK","no cross-target claim");
    const auto running=f.claim(base,a,Lane::Normal,"camera",camera_targets);
    check(f.core.begin(Lane::Normal,running.request_id,running.operation_id,"camera",a,base,logic_targets).code=="EXECUTOR_FENCE","wrong target begin despite matching executor");
    check(f.core.begin(Lane::Normal,running.request_id,running.operation_id,"camera",a,base,camera_targets).code=="OK","capture begin");
    check(f.core.report(Lane::Normal,running.request_id,running.operation_id,"camera",Outcome::Completed,base,logic_targets).code=="EXECUTOR_FENCE","wrong target report despite matching executor");
    for (std::size_t i=0;i<queue_capacity;++i)
        check(f.submit("queued-"+std::to_string(i),a).code=="OK","camera queue full");
    check(f.submit("overflow",a).code=="BUSY","camera queue limit");
    auto pause=[&](const std::string& name,Ns now) {
        return f.core.submit_program(rid(name),registry::program_id,ctx,{ProgramAction::Pause,1},start_by,a,now);
    };
    check(pause("pause",base).code=="OK","PAUSE during executing capture and full camera queue");
    const auto op=f.claim(base,a,Lane::Normal,"logic",logic_targets);
    check(op.program&&op.program->action==ProgramAction::Pause,"independent PAUSE dispatch");
    check(f.core.begin(Lane::Normal,op.request_id,op.operation_id,"logic",a,base,logic_targets).code=="OK","PAUSE begin");
    check(f.core.report(Lane::Normal,op.request_id,op.operation_id,"logic",Outcome::Completed,base,logic_targets,"OK").code=="OK","logical fixture PAUSE result");
    const auto later=base+100*ms;
    f.core.advance(a,later);
    check(f.core.status(Lane::Normal,running.request_id).operation->state==State::Uncertain,"uncertain capture");
    check(f.core.claim(Lane::Normal,"camera",a,later,camera_targets).code=="NO_WORK","uncertain blocks same target only");
    check(pause("pause2",later).code=="OK","PAUSE during uncertain capture");
    const auto p2=f.claim(later,a,Lane::Normal,"logic",logic_targets);
    check(p2.request_id==rid("pause2"),"independent PAUSE while uncertain");
    check(f.core.begin(Lane::Normal,p2.request_id,p2.operation_id,"logic",a,later,logic_targets).code=="OK","second PAUSE begin");
    check(f.core.report(Lane::Normal,p2.request_id,p2.operation_id,"logic",Outcome::Completed,later,logic_targets,"OK").code=="OK","second PAUSE outcome");
    f.core.advance(a,start_by);
    f.core.advance(a,base+terminal_retention_ns+5000*ms);
    check(f.core.status(Lane::Normal,running.request_id).operation->state==State::Uncertain,"uncertain never time-evicted");
    check(f.core.diagnostics().retained==1,"only unresolved remains");
    check(f.core.report(Lane::Normal,running.request_id,running.operation_id,"camera",Outcome::Cancelled,base+terminal_retention_ns+5000*ms,camera_targets).code=="OK","explicit reconciliation");
}
void protection_timeout() {
    Fixture f;
    auto r = f.core.protect("stop", registry::stop_id, Trigger::Protective, base);
    auto op = f.claim(base, Authority{}, Lane::Protective, "stop-exec");
    check(f.begin(op, base, Authority{}, "stop-exec").code == "OK", "protect begin");
    f.core.advance(Authority{}, base + 100 * ms);
    check(f.core.status(Lane::Protective, r.operation->request_id).operation->state == State::Uncertain,
          "protect timeout uncertain");
    check(f.core.diagnostics().protective_latched && f.submit("new").code == "PROTECTIVE_INHIBIT",
          "timeout does not release inhibit");
    Fixture g;
    g.core.protect("not-claimed", registry::stop_id, Trigger::Emergency, base);
    g.core.advance_protection(base + registry::stop_window_ms * ms);
    check(g.core.status(Lane::Protective, "not-claimed").operation->state == State::Expired,
          "undispatched stop timeout");
    check(g.core.diagnostics().emergency_latched &&
          g.core.claim(Lane::Protective, "stop-exec", Authority{}, base + registry::stop_window_ms * ms, all_targets)
              .code == "NO_WORK", "expired stop retains latch without replay");
}
void program_test() {
    Fixture f;
    auto a=authority; a.test_logic_ready=true;
    const ProgramTransition cmd{ProgramAction::Start,1};
    auto submit=[&](const Authority& auth, ProgramTransition transition=ProgramTransition{ProgramAction::Start,1}) {
        return f.core.submit_program(rid("program"),registry::program_id,ctx,transition,start_by,auth,base);
    };
    check(submit(authority).code=="TEST_LOGIC_UNAVAILABLE","default closed");
    check(submit(a).code=="OK"&&submit(a).replay,"idempotent program");
    check(submit(a,{ProgramAction::Pause,1}).code=="REQUEST_CONFLICT","program conflict");
    check(f.submit("program",a).code=="REQUEST_CONFLICT","cross-command conflict");
    auto op=f.claim(base,a);
    check(op.program&&*op.program==cmd,"typed dispatch");
    check(f.begin(op,base,a).permit_until>base,"one-shot begin");
    check(!f.begin(op,base,a).permit_until,"no second permit");
    auto report=[&](const std::string& reason) {
        return f.core.report(op.lane,op.request_id,op.operation_id,"executor",Outcome::Failed,base,all_targets,reason);
    };
    check(report("MISSION_REQUIRED").code=="OK"&&report("MISSION_REQUIRED").replay,"reason reconciliation");
    check(report("MODE_LOCKED").code=="RESULT_CONFLICT","reason conflict");
    Fixture g;
    check(g.core.submit_program(rid("p"),registry::program_id,ctx,cmd,start_by,a,base).code=="OK","second admission");
    auto pending=g.claim(base,a);
    check(g.begin(pending,base,authority).permit_until==0,"revocation before begin");
}
void operational_program_test() {
    Fixture f;
    auto real=authority; real.logic_ready=true; real.logic_instance="logic-instance";
    real.capture_ready=false; real.safety_allows_capture=false; // unrelated hardware unavailable
    auto both=real; both.test_logic_ready=true;
    const ProgramTransition cmd{ProgramAction::SelectAuto,1,real.logic_instance};
    auto submit=[&](const Authority& auth) {
        return f.core.submit_program(rid("actual"),registry::program_id,ctx,cmd,start_by,auth,base);
    };
    check(submit(both).code=="LOGIC_UNAVAILABLE","ambiguous authority denied");
    check(submit(real).operation->operational_logic,"operational admission pinned");
    auto op=f.claim(base,real);
    check(f.begin(op,base,real).permit_until>base,"operational logical begin");
    check(f.core.report(op.lane,op.request_id,op.operation_id,"executor",Outcome::Completed,base,all_targets,"OK").code
          =="CONFIRMATION_DOMAIN_MISMATCH","TEST receipt cannot confirm real result");
    auto report=[&](Outcome outcome, const std::string& reason) {
        return f.core.report(op.lane,op.request_id,op.operation_id,"executor",outcome,base,all_targets,reason,Confirmation::Logical);
    };
    auto done=report(Outcome::Completed,"OK");
    check(done.operation&&done.operation->logical_confirmation&&!done.operation->test_confirmation,"real logical result");
    check(report(Outcome::Completed,"OK").replay,"real logical replay");
    check(report(Outcome::Failed,"MISSING").code=="RESULT_CONFLICT","real conflicting report denied");
    auto fixture=authority;fixture.test_logic_ready=true;
    check(submit(fixture).code=="LOGIC_UNAVAILABLE","no cross-domain replay");
    check(f.core.submit_program(rid("actual"),registry::program_id,ctx,{ProgramAction::SelectAuto,1},start_by,fixture,base).code
          =="REQUEST_CONFLICT","fixture cannot replay operational request");
    check(f.submit("physical",real).code=="CAPABILITY_UNAVAILABLE","no capture capability invented");
    Fixture g;
    check(g.core.submit_program(rid("p"),registry::program_id,ctx,cmd,start_by,real,base).code=="OK","real queued");
    auto pending=g.claim(base,real);
    check(g.begin(pending,base,fixture).permit_until==0,"cannot substitute TEST authority at Begin");
    Fixture h;
    check(h.core.submit_program(rid("old"),registry::program_id,ctx,cmd,start_by,real,base).code=="OK","old epoch admitted");
    auto old=h.core.claim(Lane::Normal,real.logic_instance,real,base, all_targets).operation;
    check(h.core.begin(Lane::Normal,old->request_id,old->operation_id,real.logic_instance,real,base,logic_targets).permit_until>base,"old begin");
    auto unavailable=real;unavailable.logic_ready=false;
    h.core.advance(unavailable,base);
    check(h.core.status(Lane::Normal,rid("old")).operation->state==State::Uncertain,"old result uncertain");
    h.core.retire_logic(real.logic_instance,base);
    auto next=real;next.logic_instance="new-logic-instance";
    check(h.core.submit_program(rid("stale"),registry::program_id,ctx,cmd,start_by,next,base).code=="LOGIC_UNAVAILABLE","old state revision epoch refused");
    check(h.core.submit_program(rid("new"),registry::program_id,ctx,{ProgramAction::SelectAuto,1,next.logic_instance},start_by,next,base).code=="OK","new epoch admission");
    check(h.core.claim(Lane::Normal,next.logic_instance,next,base, all_targets).code=="OK","old uncertain operation cannot block fresh stopped logical process");
}
void idle_program_motion_fence() {
    auto live=authority;
    live.logic_ready=true; live.logic_instance="logic-instance"; live.program_idle=true;
    auto moving=live; moving.program_motion_settled=false;
    for (auto action:{ProgramAction::Start,ProgramAction::Resume}) {
        Fixture f;
        const ProgramTransition change{action,1,live.logic_instance};
        auto submit=[&](const Authority& a) {
            return f.core.submit_program(rid("move"),registry::program_id,ctx,change,start_by,a,base);
        };
        check(submit(moving).code=="MOTION_STOP_UNCONFIRMED","program start/resume requires STOP evidence");
        check(!f.core.program_motion_transition_pending(),"rejected start has no pending command");
        check(submit(live).code=="OK" && f.core.program_motion_transition_pending(),"queued start fences IDLE gesture");
        auto op=f.claim(base,live);
        check(f.core.program_motion_transition_pending(),"dispatched start fences IDLE gesture");
        check(f.begin(op,base,moving).permit_until==0,"evidence loss before Begin denies permit");
        check(!f.core.program_motion_transition_pending(),"pre-execution denial releases program fence");
    }
    Fixture f;
    check(f.core.submit_program(rid("mode"),registry::program_id,ctx,
        {ProgramAction::SelectAuto,1,live.logic_instance},start_by,moving,base).code=="OK",
        "mode preference independent from IDLE movement");
    check(!f.core.program_motion_transition_pending(),"mode selection is not program start");
    std::cout << "IDLE_PROGRAM_MOTION_FENCE PASS\n";
}
void configuration_test() {
    const std::string vision="a1000000-0000-4000-8000-000000000001";
    const std::string replacement="b1000000-0000-4000-8000-000000000001";
    const ConfigurationValue before{"L09_FAST","PROVISION",1,1};
    const ConfigurationSelection choice{"L05_AUTO",1,1};
    const Capture old_capture{"CAM01","L09_FAST",1};
    auto live=authority;
    live.logic_ready=true; live.logic_instance="logic-instance"; live.program_idle=true;
    live.capture_instance=vision; live.configuration=before; live.ready_profile=old_capture;
    live.power_ready=true;
    unsigned n=0;
    Core core("generation",[&]{return "config-"+std::to_string(++n);});
    const auto request=rid("config");
    auto submit=[&](const Authority& a,const ConfigurationSelection& p=ConfigurationSelection{"L05_AUTO",1,1}) {
        return core.submit_configuration(request,registry::configuration_id,ctx,p,start_by,a,base);
    };
    auto observer=live; observer.role=Role::Observer;
    auto busy=live; busy.program_idle=false;
    auto absent=live; absent.configuration.reset();
    check(submit(observer).code=="AUTHORITY_DENIED","observer config denied");
    check(submit(busy).code=="PROGRAM_NOT_IDLE","IDLE_ONLY");
    check(submit(absent).code=="CONFIGURATION_REVISION_CONFLICT","no active revision");
    check(submit(live,{"L05_AUTO",1,2}).code=="CONFIGURATION_REVISION_CONFLICT","stale expected revision");
    auto admitted=submit(live);
    check(admitted.operation&&admitted.operation->configuration&&core.configuration_pending(),"config admitted in camera ledger");
    check(submit(live).replay,"no duplicate config admission");
    check(core.submit(rid("new-photo"),registry::capture_id,ctx,old_capture,start_by,live,base,true).code==
          "CONFIGURATION_PENDING","no photo during apply");
    check(core.submit_program(rid("start"),registry::program_id,ctx,{ProgramAction::Start,1,live.logic_instance},
          start_by,live,base).code=="CONFIGURATION_PENDING","program cannot leave IDLE during apply");
    check(core.submit_power(rid("power"),registry::power_id,ctx,PowerAction::Reboot,start_by,live,base).code==
          "OPERATIONS_PENDING","power cannot interrupt apply");
    check(core.claim(Lane::Normal,replacement,live,base,camera_targets).code=="NO_WORK","wrong capability");
    auto op=core.claim(Lane::Normal,vision,live,base,camera_targets).operation.value();
    check(core.begin(Lane::Normal,request,op.operation_id,vision,live,base,camera_targets).permit_until==0,
          "no generic or physical permit");
    check(core.prepare_capture(request,op.operation_id,vision,live,base,camera_targets).permit_until==0,
          "no exposure preparation");
    check(core.begin_configuration(request,op.operation_id,vision,live,base).permit_until>base,"one config permit");
    check(core.begin_configuration(request,op.operation_id,vision,live,base).permit_until==0,"no retry permit");
    check(core.report(Lane::Normal,request,op.operation_id,vision,Outcome::Completed,base,camera_targets).code==
          "CONFIRMATION_DOMAIN_MISMATCH","no TEST confirmation");
    ConfigurationValue wrong{"L05_AUTO","wrong",1,2};
    check(core.report_configuration(request,op.operation_id,vision,ConfigurationDisposition::Applied,wrong,
          "OK",base).code=="CONFIGURATION_EVIDENCE_CONFLICT","exact durable identity required");
    ConfigurationValue after{"L05_AUTO",request,1,2};
    auto done=core.report_configuration(request,op.operation_id,vision,ConfigurationDisposition::Applied,after,"OK",base);
    check(done.operation&&done.operation->state==State::Completed&&!core.configuration_pending(),"confirmed commit");
    auto selected=live; selected.configuration=after; selected.ready_profile={"CAM01","L05_AUTO",1};
    check(submit(selected).replay,"lookup/replay cannot reapply");
    check(core.submit(rid("stale-photo"),registry::capture_id,ctx,old_capture,start_by,selected,base,true).code==
          "CAPABILITY_UNAVAILABLE","old profile rejected");
    check(core.submit(rid("fresh-photo"),registry::capture_id,ctx,selected.ready_profile,start_by,selected,base,true).code==
          "OK","new profile accepted");
    check(core.submit_configuration(rid("change"),registry::configuration_id,ctx,{"L09B_QUALITY",1,2},
          start_by,selected,base).code=="DEPENDENT_OPERATIONS_PENDING","queued shot not rebound");

    Core uncertain("generation",[&]{return "uncertain-"+std::to_string(++n);});
    check(uncertain.submit_configuration(request,registry::configuration_id,ctx,choice,start_by,live,base).code=="OK",
          "uncertain config admitted");
    auto active=uncertain.claim(Lane::Normal,vision,live,base,camera_targets).operation.value();
    check(uncertain.begin_configuration(request,active.operation_id,vision,live,base).permit_until>base,"one permit");
    check(uncertain.report_configuration(request,active.operation_id,vision,ConfigurationDisposition::Unknown,
          std::nullopt,"UNCONFIRMED",base).operation->state==State::Uncertain,"uncertainty held");
    uncertain.retire_capture(vision,base+ms);
    selected.capture_instance=replacement;
    auto recover=uncertain.claim(Lane::Normal,replacement,selected,base+ms,camera_targets);
    check(recover.code=="RECONCILE"&&!recover.permit_until,"replacement can only reconcile");
    check(uncertain.begin_configuration(request,active.operation_id,replacement,selected,base+ms).permit_until==0,
          "replacement cannot reapply");
    check(uncertain.report_configuration(request,active.operation_id,replacement,ConfigurationDisposition::Applied,
          after,"OK",base+ms,&selected).operation->state==State::Completed,"durable readback reconciliation");
    check(!uncertain.configuration_pending(),"reconciled configuration releases camera");
}
void operational_capture_test() {
    const std::string vision="a1000000-0000-4000-8000-000000000001";
    const std::string other="b1000000-0000-4000-8000-000000000001";
    const StorageReceipt receipt{"c1000000-0000-4000-8000-000000000001",
        "c1000000-0000-4000-8000-000000000002","c1000000-0000-4000-8000-000000000003",
        "c1000000-0000-4000-8000-000000000004",1,1,1};
    const Capture diagnostic{"CAM01","L09_DIAGNOSTIC",1};
    auto live=authority; live.capture_instance=vision; live.ready_profile=diagnostic;
    unsigned n=0;
    Core core("generation",[&]{return "capture-"+std::to_string(++n);});
    const auto request=rid("photo");
    auto offer=[&](const Authority& a,bool actual=true){
        return core.submit(request,registry::capture_id,ctx,diagnostic,start_by,a,base,actual);
    };
    auto no_ssm=live; no_ssm.safety_allows_capture=false;
    auto observer=live; observer.role=Role::Observer;
    auto auto_mode=live; auto_mode.manual=false;
    check(offer(authority).code=="CAPTURE_INSTANCE_FENCE","fixture cannot admit LIVE capture");
    check(offer(live,false).code=="CAPTURE_INSTANCE_FENCE","LIVE cannot become TEST capture");
    check(offer(no_ssm).code=="SSM_RESTRICTED","SSM restriction");
    check(offer(observer).code=="AUTHORITY_DENIED","Observer denied");
    check(offer(auto_mode).code=="MODE_DENIED","nonmanual denied");
    const auto prior_revision=core.capture_revision();
    auto admitted=offer(live);
    check(core.capture_revision()>prior_revision,"LIVE admission publishes capture revision");
    const auto admission_revision=core.capture_revision();
    check(admitted.operation&&admitted.operation->operational_capture,"actual capture admission");
    check(offer(live).replay,"idempotent admission");
    check(core.capture_revision()==admission_revision,"no capture change on replay");
    check(core.claim(Lane::Normal,other,live,base,camera_targets).code=="NO_WORK","wrong camera epoch");
    check(core.claim(Lane::Normal,vision,live,base,logic_targets).code=="NO_WORK","wrong target");
    auto dispatch=core.claim(Lane::Normal,vision,live,base,camera_targets);
    check(dispatch.operation&&dispatch.operation->state==State::Dispatched,"vision claim");
    const auto op=dispatch.operation->operation_id;
    check(core.begin(Lane::Normal,request,op,vision,live,base,camera_targets,receipt.operation).permit_until==0,
          "no exposure without preparation");
    auto prep=core.prepare_capture(request,op,vision,live,base,camera_targets);
    check(prep.operation&&prep.operation->state==State::Preparing&&prep.permit_until>base&&
          prep.operation->started==0,"prepare is reservation only");
    check(core.prepare_capture(request,op,vision,live,base,camera_targets).permit_until==0,"no preparation replay");
    check(core.status(Lane::Normal,request).permit_until==0,"status not a permit");
    // Native AF can last 10 s; preserve the immutable 5 s start window by
    // starting the 60 s execution budget at preparation, not extending it.
    const auto focused=base+11000*ms;
    core.advance(no_ssm,focused-ms);
    check(core.status(Lane::Normal,request).operation->state==State::Preparing,
          "temporary AF observation loss does not grant exposure or discard preparation");

    check(core.begin(Lane::Normal,request,op,vision,live,focused,camera_targets).permit_until==0,
          "durable reservation required before exposure");
    check(core.report_capture(request,op,vision,CaptureDisposition::Committed,focused,camera_targets,
          "STORAGE_COMMITTED",receipt.operation,receipt).code=="INVALID_STORAGE_RECEIPT","receipt without Begin denied");
    const auto begin=core.begin(Lane::Normal,request,op,vision,live,focused,camera_targets,receipt.operation);
    check(begin.operation&&begin.operation->state==State::Executing&&begin.permit_until==focused+250*ms&&
          begin.operation->result_by==prep.operation->result_by,"one-shot bounded exposure");
    check(core.begin(Lane::Normal,request,op,vision,live,focused,camera_targets,receipt.operation).permit_until==0,
          "lost Begin reply cannot repeat exposure");
    check(core.report(Lane::Normal,request,op,vision,Outcome::Completed,focused,camera_targets).code==
          "CONFIRMATION_DOMAIN_MISMATCH","TEST report denied");
    core.advance(no_ssm,focused+ms);
    check(core.status(Lane::Normal,request).operation->state==State::Uncertain,"loss is uncertainty");
    auto mismatch=receipt; mismatch.operation=mismatch.frame;
    check(core.report_capture(request,op,vision,CaptureDisposition::Committed,focused+ms,camera_targets,
          "STORAGE_COMMITTED",mismatch.operation,mismatch).code=="INVALID_STORAGE_RECEIPT","wrong reservation denied");
    auto settle=[&](const StorageReceipt& r,const std::string& executor=std::string{}) {
        return core.report_capture(request,op,executor.empty()?vision:executor,CaptureDisposition::Committed,
            focused+ms,camera_targets,"STORAGE_COMMITTED",r.operation,r);
    };
    check(settle(receipt,other).code=="EXECUTOR_FENCE","wrong Vision epoch cannot settle");
    const auto pending_revision=core.capture_revision();
    auto completed=settle(receipt);
    check(core.capture_revision()>pending_revision,"durable settlement publishes capture revision");
    check(completed.operation&&completed.operation->state==State::Completed&&
          completed.operation->storage_receipt==receipt&&!completed.operation->test_confirmation,
          "exact actual Storage receipt settles even after authority loss");
    check(settle(receipt).replay,"durable receipt replay only");
    auto different=receipt; different.original_revision=2;
    check(settle(different).code=="RESULT_CONFLICT","different receipt cannot overwrite");
    // Expiry after preparation: no late exposure, retain uncertainty until
    // trusted explicit no-exposure/cancelled reservation evidence.
    Core cancelled("generation",[]{return "capture-cancel";});
    const auto r2=rid("cancel");
    auto developer=live; developer.role=Role::Developer;
    check(cancelled.submit(r2,registry::capture_id,ctx,diagnostic,start_by,developer,base,true).code=="OK","Developer capture admission");
    auto d2=cancelled.claim(Lane::Normal,vision,live,base,camera_targets);
    const auto op2=d2.operation->operation_id;
    check(cancelled.prepare_capture(r2,op2,vision,live,base,camera_targets).permit_until>base,"second case preparation");
    auto permit=cancelled.begin(Lane::Normal,r2,op2,vision,live,base+60000*ms,camera_targets,receipt.operation);
    check(permit.permit_until==0 && cancelled.status(Lane::Normal,r2).operation->state==State::Uncertain,
          "execution timeout fences Begin after long preparation");
    auto no_shot=cancelled.report_capture(r2,op2,vision,CaptureDisposition::Unstarted,
        base+60001*ms,camera_targets,"AF_NOT_CONFIRMED",receipt.operation);
    check(no_shot.operation&&no_shot.operation->confirmed_unstarted&&no_shot.operation->state==State::Cancelled,
          "positive no-exposure evidence settles pre-Begin failure");
    // Same-owner unresolved after dispatched exposure cannot be re-claimed.
    Core unresolved("generation",[]{return "capture-unresolved";});
    const auto r3=rid("unknown");
    check(unresolved.submit(r3,registry::capture_id,ctx,diagnostic,start_by,live,base,true).code=="OK","unknown case admission");
    auto d3=unresolved.claim(Lane::Normal,vision,live,base,camera_targets);
    const auto op3=d3.operation->operation_id;
    check(unresolved.prepare_capture(r3,op3,vision,live,base,camera_targets).permit_until>base,"unknown case preparation");
    check(unresolved.begin(Lane::Normal,r3,op3,vision,live,base,camera_targets,receipt.operation).permit_until>base,"unknown case Begin");
    check(unresolved.report_capture(r3,op3,vision,CaptureDisposition::Unknown,base+ms,camera_targets,
          "NATIVE_TIMEOUT").operation->state==State::Uncertain,"native unknown retains resource");
    check(unresolved.report_capture(r3,op3,vision,CaptureDisposition::Unstarted,base+ms,camera_targets,
          "NO_SHOT").code=="INVALID_UNSTARTED_EVIDENCE","no empty cancellation after Begin");
    check(unresolved.claim(Lane::Normal,vision,live,base+ms,camera_targets).code=="NO_WORK","no redispatch unknown");
    check(!unresolved.capture_work_pending(),"no same-owner replay announcement");
    unresolved.retire_capture(vision,base+2*ms);
    check(unresolved.capture_work_pending(),"retired operation can be reconciled");
    auto replacement=live; replacement.capture_instance=other;
    auto recovery=unresolved.claim(Lane::Normal,other,replacement,base+2*ms,camera_targets);
    check(recovery.code=="RECONCILE" && recovery.operation->capture_retired && !recovery.permit_until,
          "replacement sees original operation without execution permit");
    check(unresolved.begin(Lane::Normal,r3,op3,other,replacement,base+2*ms,camera_targets,receipt.operation).permit_until==0,
          "replacement cannot expose");
    check(unresolved.report_capture(r3,op3,vision,CaptureDisposition::Committed,base+2*ms,camera_targets,
          "STORAGE_COMMITTED",receipt.operation,receipt).code=="EXECUTOR_FENCE","old owner retired");
    check(unresolved.report_capture(r3,op3,other,CaptureDisposition::Unstarted,base+2*ms,camera_targets,
          "NO_SHOT",{},std::nullopt,&replacement).code=="INVALID_UNSTARTED_EVIDENCE","replacement cannot assume no shot");
    check(unresolved.report_capture(r3,op3,other,CaptureDisposition::Committed,base+2*ms,camera_targets,
          "STORAGE_COMMITTED",receipt.operation,receipt,&replacement).operation->state==State::Completed,
          "replacement can reconcile exact durable receipt");
    check(!unresolved.capture_work_pending(),"resolved retired work removed");
    SafetyFence fence;
    check(!fence.receive(1,base,"SDH_UNAVAILABLE",base,base+ms),"unavailable SDH cannot authorize target");
    check(!fence.receive(1,base,"HARDWARE_UNQUALIFIED",base,base+SafetyFence::freshness_ns+1),"evidence cannot extend freshness");
    check(fence.receive(1,base,"HARDWARE_UNQUALIFIED",base,base+ms),"scoped fresh evidence accepted");
    check(fence.capture_allowed(base) && !fence.capture_allowed(base+ms),"expires at source deadline independently of heartbeat");
    check(std::string(fence.status(base+ms))=="HARDWARE_UNQUALIFIED","global restriction unchanged");

}
} // namespace
int main() {
    try {
        configuration_test(); std::cout << "CONFIGURATION_IDLE_CAS_DURABLE_REVISION_FENCES PASS\n";
        power_fences(); std::cout << "POWER_ADMISSION_STORAGE_AND_BOOT_FENCES PASS\n";
        program_test(); std::cout << "TEST_PROGRAM_AUTHORITY_AND_LEDGER PASS\n";
        operational_program_test(); std::cout << "OPERATIONAL_PROGRAM_DOMAIN_AND_LEDGER PASS\n";
        idle_program_motion_fence();
        operational_capture_test(); std::cout << "OPERATIONAL_CAPTURE_PREPARE_BEGIN_DURABLE_RECEIPT PASS\n";
        speed_selection();
        safety(); std::cout << "SSM_DENY_ONLY_FENCE PASS\n";
        request_identity_validation(); std::cout << "REQUEST_ID_CANONICAL_FORMAT PASS\n";
        validation(); std::cout << "REGISTRY_AUTHORITY_VALIDATION PASS\n";
        lifecycle(); std::cout << "IDEMPOTENT_FIFO_AND_ONE_SHOT_BEGIN PASS\n";
        preexecution_expiry(); std::cout << "DISPATCH_BEGIN_FENCES PASS\n";
        uncertain_and_reconcile(); std::cout << "UNCERTAIN_RECONCILIATION PASS\n";
        protection(); std::cout << "PRIORITY_INHIBIT_AND_CAPTURE_OUTCOME PASS\n";
        independent_resources(); std::cout << "INDEPENDENT_TARGET_PAUSE_AND_CAPABILITY_FENCES PASS\n";
        bounded_ledger(); std::cout << "BOUNDED_LEDGER_AND_COLD_START PASS\n";
        protection_timeout(); std::cout << "PROTECTION_TIMEOUT_LATCH PASS\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "SCH_CORE_FAILURE: " << e.what() << '\n';
        return 1;
    }
}

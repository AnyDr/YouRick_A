#include "core.hpp"
#include "safety_fence.hpp"
#include "registry_generated.hpp"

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

void check(bool yes, const char* text) {
    if (!yes) throw std::runtime_error(text);
}
struct Fixture {
    unsigned counter = 0;
    Core core{[this] { return "operation-" + std::to_string(++counter); }, 100};
    Result submit(const std::string& id, const Authority& a = authority, Ns now = base,
                  Ns deadline = start_by) {
        return core.submit(id, registry::capture_id, ctx, photo, deadline, a, now);
    }
    Operation claim(Ns now = base, const Authority& a = authority, Lane lane = Lane::Normal,
                    const std::string& executor = "executor") {
        auto r = core.claim(lane, executor, a, now);
        check(r.code == "OK" && r.operation && r.operation->state == State::Dispatched, "claim");
        return *r.operation;
    }
    Result begin(const Operation& op, Ns now = base, const Authority& a = authority,
                 const std::string& executor = "executor") {
        return core.begin(op.lane, op.request_id, op.operation_id, executor, a, now);
    }
    Result report(const Operation& op, Outcome outcome = Outcome::Completed, Ns now = base,
                  const std::string& executor = "executor") {
        return core.report(op.lane, op.request_id, op.operation_id, executor, outcome, now);
    }
};
void safety() {
    SafetyFence fence;
    check(std::string(fence.status(base))=="SSM_UNAVAILABLE","cold SSM");
    check(!fence.receive(1,base+1,"HARDWARE_UNQUALIFIED",base),"future refused");
    check(!fence.receive(1,base,"ALLOW",base),"allow refused");
    check(fence.receive(1,base,"HARDWARE_UNQUALIFIED",base),"deny accepted");
    check(!fence.receive(1,base+1,"SDH_UNAVAILABLE",base+1),"replay refused");
    check(!fence.receive(2,base,"SDH_UNAVAILABLE",base+1),"old observation refused");
    check(std::string(fence.status(base+SafetyFence::freshness_ns))=="SSM_UNAVAILABLE","expiry");
    Fixture f;
    auto denied=authority; denied.safety_allows_capture=false;
    check(f.submit("deny",denied).code=="SSM_RESTRICTED","deny admission");
    check(f.submit("accepted").code=="OK","test authority only");
    auto op=f.claim();
    check(f.begin(op,base,denied).code!="OK","deny begin");
}
void validation() {
    Fixture f;
    check(f.core.submit("id", "unknown", ctx, photo, start_by, authority, base).code ==
          "INVALID_COMMAND", "unknown command");
    check(f.core.submit("id", registry::capture_id, ctx, {"CAM01", "", 0}, start_by,
                        authority, base).code == "INVALID_COMMAND", "bad parameters");
    check(f.core.submit("id", registry::capture_id, ctx, {"CAM02", "TEST_PROFILE", 1},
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
    check(f.submit("one", authority, base, start_by + ms).code == "REQUEST_CONFLICT", "conflict");
    check(f.submit("two").code == "OK", "queue 2");
    check(f.core.claim(Lane::Protective, "stop-exec", Authority{}, base).code == "NO_WORK",
          "idle protective polling cannot revoke normal authority");
    const auto op = f.claim();
    check(op.request_id == "one", "FIFO");
    check(f.core.claim(Lane::Normal, "executor", authority, base).code == "NO_WORK", "single active");
    check(f.report(op).code == "RESULT_WITHOUT_BEGIN", "no false completion");
    check(f.begin(op, base, authority, "wrong").code == "EXECUTOR_FENCE", "executor binding");
    const auto grant = f.begin(op);
    check(grant.operation->state == State::Executing && grant.permit_until > base &&
          grant.permit_until <= grant.operation->result_by, "begin");
    check(f.begin(op).code == "BEGIN_DENIED", "one-shot begin");
    check(!f.core.status(Lane::Normal, "one").permit_until, "query no permit");
    auto forged = op; forged.operation_id = "other-op";
    check(f.report(forged).code == "EXECUTOR_FENCE", "operation fence");
    auto done = f.report(op);
    check(done.operation->state == State::Completed && done.operation->test_confirmation, "TEST result");
    check(f.report(op).replay, "result replay");
    check(f.report(op, Outcome::Failed).code == "RESULT_CONFLICT", "conflicting result");
    check(f.claim().request_id == "two", "next FIFO");
}
void preexecution_expiry() {
    Fixture f;
    check(f.submit("one").code == "OK", "admit");
    auto changed = authority; changed.context.lease = "replacement";
    check(f.core.claim(Lane::Normal, "executor", changed, base).code == "NO_WORK", "revoke before claim");
    check(f.core.status(Lane::Normal, "one").operation->state == State::Rejected, "queued revoked");
    check(f.submit("two").code == "OK", "admit second");
    const auto op = f.claim();
    check(f.begin(op, base, changed).code == "BEGIN_DENIED", "revoke after dispatch");
    check(f.report(op).code == "RESULT_WITHOUT_BEGIN", "no begin proof");
    check(f.submit("three", authority, base, base + ms).code == "OK", "admit expiring");
    const auto expiring = f.claim();
    check(f.begin(expiring, base + ms).code == "BEGIN_DENIED", "deadline boundary");
    check(f.core.status(Lane::Normal, "three").operation->state == State::Expired, "expired unstarted");
    check(f.submit("four").code == "OK", "admit fresh");
    check(f.claim().request_id == "four", "unstarted active slot released");
}
void uncertain_and_reconcile() {
    Fixture f;
    f.submit("one"); f.submit("two");
    auto op = f.claim();
    check(f.begin(op).code == "OK", "start");
    f.core.advance(authority, base + 100 * ms);
    check(f.core.status(Lane::Normal, "one").operation->state == State::Uncertain, "timeout uncertain");
    check(f.core.claim(Lane::Normal, "executor", authority, base + 101 * ms).code == "NO_WORK",
          "unknown blocks resource");
    check(f.begin(op, base + 101 * ms).code == "BEGIN_DENIED", "never redispatch uncertain");
    check(f.report(op, Outcome::Cancelled, base + 102 * ms).operation->state == State::Cancelled,
          "confirmed cancellation");
    check(f.claim(base + 103 * ms).request_id == "two", "reconciled resource");
    Fixture g;
    g.submit("one"); auto running = g.claim(); check(g.begin(running).code == "OK", "start");
    g.core.advance(Authority{}, base + ms);
    check(g.core.status(Lane::Normal, "one").operation->state == State::Uncertain,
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
    check(f.core.status(Lane::Normal, "running").operation->state == State::Uncertain, "running unknown");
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
    for (std::size_t i = 0; i < ledger_capacity; ++i) {
        check(f.submit("id-" + std::to_string(i)).code == "OK", "admit to ledger");
        const auto op = f.claim();
        check(f.begin(op).code == "OK", "begin to ledger");
        check(f.report(op).code == "OK", "finish to ledger");
    }
    check(f.core.diagnostics().retained == ledger_capacity, "ledger bound");
    check(f.submit("overflow").code == "BUSY", "no eviction");
    check(f.submit("id-0").replay, "old id retained");
    check(f.core.protect("stop", registry::stop_id, Trigger::Emergency, base).code == "OK",
          "protection independent of ledger");
    Fixture fresh;
    check(fresh.core.status(Lane::Normal, "id-0").code == "NOT_FOUND", "RAM only on restart");
    check(fresh.core.claim(Lane::Normal, "executor", authority, base).code == "NO_WORK", "no replay startup");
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
          g.core.claim(Lane::Protective, "stop-exec", Authority{}, base + registry::stop_window_ms * ms)
              .code == "NO_WORK", "expired stop retains latch without replay");
}
void program_test() {
    Fixture f;
    auto a=authority; a.test_logic_ready=true;
    const ProgramTransition cmd{ProgramAction::Start,1};
    auto submit=[&](const Authority& auth, ProgramTransition transition=ProgramTransition{ProgramAction::Start,1}) {
        return f.core.submit_program("program",registry::program_id,ctx,transition,start_by,auth,base);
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
        return f.core.report(op.lane,op.request_id,op.operation_id,"executor",Outcome::Failed,base,reason);
    };
    check(report("MISSION_REQUIRED").code=="OK"&&report("MISSION_REQUIRED").replay,"reason reconciliation");
    check(report("MODE_LOCKED").code=="RESULT_CONFLICT","reason conflict");
    Fixture g;
    check(g.core.submit_program("p",registry::program_id,ctx,cmd,start_by,a,base).code=="OK","second admission");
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
        return f.core.submit_program("actual",registry::program_id,ctx,cmd,start_by,auth,base);
    };
    check(submit(both).code=="LOGIC_UNAVAILABLE","ambiguous authority denied");
    check(submit(real).operation->operational_logic,"operational admission pinned");
    auto op=f.claim(base,real);
    check(f.begin(op,base,real).permit_until>base,"operational logical begin");
    check(f.core.report(op.lane,op.request_id,op.operation_id,"executor",Outcome::Completed,base,"OK").code
          =="CONFIRMATION_DOMAIN_MISMATCH","TEST receipt cannot confirm real result");
    auto report=[&](Outcome outcome, const std::string& reason) {
        return f.core.report(op.lane,op.request_id,op.operation_id,"executor",outcome,base,reason,Confirmation::Logical);
    };
    auto done=report(Outcome::Completed,"OK");
    check(done.operation&&done.operation->logical_confirmation&&!done.operation->test_confirmation,"real logical result");
    check(report(Outcome::Completed,"OK").replay,"real logical replay");
    check(report(Outcome::Failed,"MISSING").code=="RESULT_CONFLICT","real conflicting report denied");
    auto fixture=authority;fixture.test_logic_ready=true;
    check(submit(fixture).code=="LOGIC_UNAVAILABLE","no cross-domain replay");
    check(f.core.submit_program("actual",registry::program_id,ctx,{ProgramAction::SelectAuto,1},start_by,fixture,base).code
          =="REQUEST_CONFLICT","fixture cannot replay operational request");
    check(f.submit("physical",real).code=="CAPABILITY_UNAVAILABLE","no capture capability invented");
    Fixture g;
    check(g.core.submit_program("p",registry::program_id,ctx,cmd,start_by,real,base).code=="OK","real queued");
    auto pending=g.claim(base,real);
    check(g.begin(pending,base,fixture).permit_until==0,"cannot substitute TEST authority at Begin");
    Fixture h;
    check(h.core.submit_program("old",registry::program_id,ctx,cmd,start_by,real,base).code=="OK","old epoch admitted");
    auto old=h.core.claim(Lane::Normal,real.logic_instance,real,base).operation;
    check(h.core.begin(Lane::Normal,old->request_id,old->operation_id,real.logic_instance,real,base).permit_until>base,"old begin");
    auto unavailable=real;unavailable.logic_ready=false;
    h.core.advance(unavailable,base);
    check(h.core.status(Lane::Normal,"old").operation->state==State::Uncertain,"old result uncertain");
    h.core.retire_logic(real.logic_instance,base);
    auto next=real;next.logic_instance="new-logic-instance";
    check(h.core.submit_program("stale",registry::program_id,ctx,cmd,start_by,next,base).code=="LOGIC_UNAVAILABLE","old state revision epoch refused");
    check(h.core.submit_program("new",registry::program_id,ctx,{ProgramAction::SelectAuto,1,next.logic_instance},start_by,next,base).code=="OK","new epoch admission");
    check(h.core.claim(Lane::Normal,next.logic_instance,next,base).code=="OK","old uncertain operation cannot block fresh stopped logical process");
}
} // namespace
int main() {
    try {
        program_test(); std::cout << "TEST_PROGRAM_AUTHORITY_AND_LEDGER PASS\n";
        operational_program_test(); std::cout << "OPERATIONAL_PROGRAM_DOMAIN_AND_LEDGER PASS\n";
        safety(); std::cout << "SSM_DENY_ONLY_FENCE PASS\n";
        validation(); std::cout << "REGISTRY_AUTHORITY_VALIDATION PASS\n";
        lifecycle(); std::cout << "IDEMPOTENT_FIFO_AND_ONE_SHOT_BEGIN PASS\n";
        preexecution_expiry(); std::cout << "DISPATCH_BEGIN_FENCES PASS\n";
        uncertain_and_reconcile(); std::cout << "UNCERTAIN_RECONCILIATION PASS\n";
        protection(); std::cout << "PRIORITY_INHIBIT_AND_CAPTURE_OUTCOME PASS\n";
        bounded_ledger(); std::cout << "BOUNDED_LEDGER_AND_COLD_START PASS\n";
        protection_timeout(); std::cout << "PROTECTION_TIMEOUT_LATCH PASS\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "SCH_CORE_FAILURE: " << e.what() << '\n';
        return 1;
    }
}

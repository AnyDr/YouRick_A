#include "ownership.hpp"
#include "registry_generated.hpp"

#include <iostream>
#include <stdexcept>

using namespace yorik::sch;
namespace {
constexpr Ns ms = 1000000;
constexpr Ns base = 100 * ownership_second;
void check(bool value, const char* message) {
    if (!value) throw std::runtime_error(message);
}
struct Fixture {
    unsigned id = 0;
    Ownership own{[this] { return "id-" + std::to_string(++id); }};
    Ns now = base;
    std::uint64_t seq = 0;
    const SessionRef ins{"ins", "cred-i", "state-i", "control-i"};
    const SessionRef dev{"dev", "cred-d", "state-d", "control-d"};
    OwnershipEvent event(OwnershipAction action, const SessionRef& ref) {
        auto v = own.view(now);
        OwnershipEvent e{};
        e.action = action; e.ref = ref; e.sequence = ++seq; e.observed = now;
        e.generation = v.generation; e.lease = v.lease;
        return e;
    }
    void apply(OwnershipEvent e, const char* expected = "OK") {
        auto result = own.apply(e, now);
        if (result != expected) throw std::runtime_error(result + " != " + expected);
    }
    void action(OwnershipAction action, const SessionRef& ref, const char* expected = "OK") {
        apply(event(action, ref), expected);
    }
    void add(const SessionRef& ref, Role role, Ns expiry = base + session_duration) {
        auto e = event(OwnershipAction::Register, ref);
        e.role = role; e.expires = expiry; apply(e);
        if (role != Role::Observer) action(OwnershipAction::Bind, ref);
    }
    OwnershipView view() { return own.view(now); }
    void initial() { add(ins, Role::Inspector); action(OwnershipAction::Synchronize, ins); }
    void heartbeat(const SessionRef& ref, std::uint64_t sequence) {
        auto e = event(OwnershipAction::Heartbeat, ref); e.heartbeat_sequence = sequence;
        apply(e);
    }
};
void handback() {
    Fixture f;
    f.add(f.dev, Role::Developer);
    f.action(OwnershipAction::Synchronize, f.dev, "NO_AUTOMATIC_GRANT");
    f.initial();
    auto old = f.view();
    f.action(OwnershipAction::Takeover, f.dev);
    check(f.view().state == OwnershipState::TransferPending && f.own.authority(f.now).role == Role::None, "pending fences old");
    auto stale = f.event(OwnershipAction::Heartbeat, f.ins);
    stale.generation = old.generation; stale.lease = old.lease; stale.heartbeat_sequence = 1;
    f.apply(stale, "OWNERSHIP_FENCE");
    f.action(OwnershipAction::Complete, f.dev);
    check(f.view().subject == f.dev.session && f.view().lease != old.lease, "developer grant");
    f.action(OwnershipAction::Release, f.dev);
    f.action(OwnershipAction::Synchronize, f.ins);
    check(f.view().subject == f.ins.session, "inspector handback");
    f.action(OwnershipAction::Release, f.ins, "ROLE_DENIED");
    f.action(OwnershipAction::Logout, f.ins);
    check(f.view().state == OwnershipState::Inhibited && f.view().lease.empty(), "logout fences");
}
void lease_and_reservation() {
    Fixture f; f.initial();
    auto first = f.view();
    f.now += warning_duration;
    check(f.view().warning && f.own.authority(f.now).role == Role::None, "warning boundary");
    f.heartbeat(f.ins, 1);
    check(!f.view().warning && f.view().deadline == f.now + lease_duration, "heartbeat renew");
    auto duplicate = f.event(OwnershipAction::Heartbeat, f.ins); duplicate.heartbeat_sequence = 1;
    f.apply(duplicate, "HEARTBEAT_FENCE");
    f.now += lease_duration;
    auto reserve = f.view();
    check(reserve.state == OwnershipState::Reserved && reserve.lease.empty() &&
          reserve.deadline == base + warning_duration + reservation_duration, "independent lease timeout");
    f.action(OwnershipAction::Synchronize, f.ins, "STREAM_FENCE");
    f.action(OwnershipAction::Bind, f.ins, "STREAM_RETIRED");
    auto fresh = f.ins; fresh.control_stream = "new-control"; fresh.state_stream = "new-state";
    f.action(OwnershipAction::Bind, fresh);
    f.action(OwnershipAction::Lost, f.ins, "STREAM_FENCE");
    f.action(OwnershipAction::Synchronize, fresh);
    check(f.view().lease != first.lease, "new lease");
    f.action(OwnershipAction::Lost, fresh);
    auto last = f.view(); f.now += reservation_duration;
    check(f.view().state == OwnershipState::Inhibited && f.now == last.deadline, "reservation equality");
}
void rotation() {
    Fixture f; f.initial();
    auto held = f.view();
    auto e = f.event(OwnershipAction::Rotate, f.ins);
    e.new_credential = "new"; e.role = Role::Developer; e.expires = base + session_duration;
    f.apply(e);
    auto rotated = f.view();
    check(rotated.lease == held.lease && rotated.generation != held.generation &&
          rotated.deadline == held.deadline && rotated.role == Role::Developer &&
          f.own.authority(f.now).role == Role::None, "rotation no renewal and no old stream");
    f.action(OwnershipAction::Logout, f.ins, "SESSION_FENCE");
    auto current = f.ins; current.credential = "new"; current.control_stream = "new-control";
    f.action(OwnershipAction::Bind, current);
    check(f.own.authority(f.now).role == Role::Developer, "fresh binding");
    f.action(OwnershipAction::Lost, current);
    check(f.view().state == OwnershipState::Reserved, "developer reservation");
    Fixture g; g.initial(); g.action(OwnershipAction::Lost, g.ins);
    auto deadline = g.view().deadline;
    auto r = g.event(OwnershipAction::Rotate, g.ins);
    r.new_credential = "new"; r.role = Role::Developer; r.expires = base + session_duration;
    g.apply(r);
    check(g.view().deadline == deadline && g.view().role == Role::Developer, "reservation rotation");
}
void observer_elevation() {
    Fixture f; f.initial();
    const auto held = f.view();
    const SessionRef ob{"observer", "observer-cred", "observer-state", "observer-control"};
    f.add(ob, Role::Observer);
    auto e = f.event(OwnershipAction::Rotate, ob);
    e.new_credential = "developer-cred"; e.role = Role::Developer;
    e.expires = base + session_duration; f.apply(e);
    const auto after = f.view();
    check(after.subject == held.subject && after.generation == held.generation &&
          after.lease == held.lease && after.deadline == held.deadline, "observer elevation leaves inspector unchanged");
    f.action(OwnershipAction::Bind, ob, "SESSION_FENCE");
    auto dev = ob; dev.credential = e.new_credential;
    f.action(OwnershipAction::Bind, dev);
    f.action(OwnershipAction::Synchronize, dev, "NO_AUTOMATIC_GRANT");
    const SessionRef other{"other", "other-cred", "other-state", "other-control"};
    f.add(other, Role::Observer);
    auto denied = f.event(OwnershipAction::Rotate, other);
    denied.role = Role::Developer; denied.new_credential = "other-dev";
    denied.expires = base + session_duration;
    f.apply(denied, "ROTATION_DENIED");
    f.action(OwnershipAction::Takeover, dev);
    f.action(OwnershipAction::Complete, dev);
    f.action(OwnershipAction::Release, dev);
    f.action(OwnershipAction::Synchronize, f.ins);
    check(f.view().subject == f.ins.session, "inspector handback after elevated observer");
}
void bounded_and_expiry() {
    Fixture f; f.add(f.ins, Role::Inspector, base + 2500 * ms);
    f.add(f.dev, Role::Developer);
    for (int i = 0; i < 3; ++i) {
        SessionRef observer{"obs" + std::to_string(i), "cred", "state", "control"};
        f.add(observer, Role::Observer);
        f.action(OwnershipAction::Bind, observer, "ROLE_DENIED");
        f.action(OwnershipAction::Request, observer, "ROLE_DENIED");
    }
    auto e = f.event(OwnershipAction::Register, {"extra", "cred", {}, {}});
    e.role = Role::Observer; e.expires = base + session_duration; f.apply(e, "SESSION_DENIED");
    f.action(OwnershipAction::Synchronize, f.ins);
    f.now += 1500 * ms; f.heartbeat(f.ins, 1);
    check(f.view().deadline == base + 2500 * ms, "hard expiry bounds renewal");
    f.now += 1000 * ms;
    check(f.view().reason == "OWNER_SESSION_INVALID", "hard expiry revokes");
    f.action(OwnershipAction::Request, f.dev);
    check(f.view().role == Role::Developer, "explicit recovery");
}
void protection_and_gap() {
    Fixture f; f.initial(); f.add(f.dev, Role::Developer);
    f.action(OwnershipAction::Takeover, f.dev);
    f.now += lease_duration;
    f.action(OwnershipAction::Complete, f.dev, "TAKEOVER_DENIED");
    f.action(OwnershipAction::Synchronize, f.ins, "NO_AUTOMATIC_GRANT");
    f.action(OwnershipAction::Request, f.dev);
    f.own.inhibit();
    f.action(OwnershipAction::Request, f.ins, "PROTECTION_INHIBIT");
    check(f.view().protection && f.own.authority(f.now).role == Role::None, "protection sticky");
    Fixture g; g.initial();
    auto e = g.event(OwnershipAction::Heartbeat, g.ins); e.heartbeat_sequence = 1;
    g.apply(e); const auto deadline = g.view().deadline;
    g.apply(e, "STALE_SEQUENCE");
    check(g.view().deadline == deadline && g.view().last_event_code == "OK" &&
          g.view().sequence == e.sequence, "duplicate no renewal; lost ACK reconciles by sequence");
    ++g.seq;
    g.action(OwnershipAction::Logout, g.ins, "ADAPTER_RETIRED");
    check(g.view().adapter_fault && g.view().lease.empty(), "gap revokes");
    g.action(OwnershipAction::Register, g.ins, "ADAPTER_RETIRED");
    Fixture h; h.initial(); auto delayed = h.event(OwnershipAction::Heartbeat, h.ins);
    delayed.heartbeat_sequence = 1; h.now += warning_duration;
    h.apply(delayed, "ADAPTER_RETIRED");
}
// Replace the obsolete Python-policy assertions with native invariants.
void invalid_event_and_pending_exit() {
    Fixture f; f.initial(); f.add(f.dev, Role::Developer);
    f.heartbeat(f.ins, 3);
    const auto held = f.view();
    auto invalid = f.event(OwnershipAction::Heartbeat, f.ins);
    invalid.heartbeat_sequence = 0; f.apply(invalid, "HEARTBEAT_FENCE");
    invalid = f.event(OwnershipAction::Heartbeat, f.ins);
    invalid.heartbeat_sequence = 2; f.apply(invalid, "HEARTBEAT_FENCE");
    invalid = f.event(OwnershipAction::Heartbeat, f.dev);
    invalid.heartbeat_sequence = 4; f.apply(invalid, "LEASE_FENCE");
    invalid = f.event(OwnershipAction::Heartbeat, f.ins);
    invalid.heartbeat_sequence = 4; invalid.lease = "wrong"; f.apply(invalid, "LEASE_FENCE");
    auto forged = f.ins; forged.credential = "forged";
    f.action(OwnershipAction::Synchronize, forged, "SESSION_FENCE");
    check(f.view().deadline == held.deadline && f.view().generation == held.generation &&
          f.view().lease == held.lease, "invalid events never renew");
    f.action(OwnershipAction::Takeover, f.dev);
    f.action(OwnershipAction::Logout, f.ins);
    check(f.view().state == OwnershipState::TransferPending, "old owner logout cannot cancel new intent");
    f.action(OwnershipAction::Logout, f.dev);
    check(f.view().state == OwnershipState::Inhibited && f.view().reason == "REQUESTER_LOGOUT",
          "requester logout revokes pending transfer");
    f.action(OwnershipAction::Complete, f.dev, "SESSION_FENCE");
    Fixture g; g.initial(); g.add(g.dev, Role::Developer, base + 500 * ms);
    g.action(OwnershipAction::Takeover, g.dev);
    g.now += 500 * ms;
    check(g.view().reason == "REQUESTER_SESSION_INVALID", "pending hard expiry");
    g.action(OwnershipAction::Complete, g.dev, "SESSION_FENCE");
    g.action(OwnershipAction::Synchronize, g.ins, "NO_AUTOMATIC_GRANT");
}
void developer_reservation_and_protection() {
    Fixture f; f.initial(); f.add(f.dev, Role::Developer);
    f.action(OwnershipAction::Takeover, f.dev);
    f.action(OwnershipAction::Complete, f.dev);
    const auto held = f.view();
    f.action(OwnershipAction::Lost, f.dev);
    const auto reserved = f.view();
    f.action(OwnershipAction::Synchronize, f.ins, "NO_AUTOMATIC_GRANT");
    f.action(OwnershipAction::Request, f.ins, "CONTROL_UNAVAILABLE");
    check(f.view().deadline == reserved.deadline, "other terminal cannot extend reservation");
    f.action(OwnershipAction::Bind, f.dev, "STREAM_RETIRED");
    auto fresh = f.dev; fresh.control_stream = "new-dev-control";
    f.action(OwnershipAction::Bind, fresh);
    f.action(OwnershipAction::Synchronize, fresh);
    check(f.view().lease != held.lease && f.view().subject == fresh.session, "same developer fresh lease");
    f.action(OwnershipAction::Lost, fresh);
    f.own.inhibit();
    fresh.control_stream = "later-dev-control";
    f.action(OwnershipAction::Bind, fresh);
    f.action(OwnershipAction::Synchronize, fresh, "PROTECTION_INHIBIT");
    check(f.view().protection && f.view().state == OwnershipState::Inhibited &&
          f.view().lease.empty(), "protection cancels reservation");
}
void visibility_revision() {
    Fixture f;
    OwnershipRevision revision;
    auto observe = [&](bool active = true, const std::string& instance = "adapter") {
        return revision.observe(f.view(), f.own.authority(f.now).role != Role::None, active, instance);
    };
    check(observe() == 1 && observe() == 1, "initial semantic revision");
    f.add(f.ins, Role::Inspector);
    check(observe() == 1, "session registration/bind is not an ownership change");
    f.action(OwnershipAction::Synchronize, f.ins);
    check(observe() == 2, "grant advances revision");
    const auto held = f.view();
    f.now += 500 * ms;
    f.heartbeat(f.ins, 1);
    check(f.view().deadline != held.deadline && observe() == 2, "normal heartbeat is not a semantic change");
    f.now += warning_duration;
    check(observe() == 3 && f.view().warning, "warning changes without request or ownership-generation change");
    f.heartbeat(f.ins, 2);
    check(observe() == 4 && !f.view().warning, "warning clear is semantic");
    f.now += lease_duration;
    check(observe() == 5 && f.view().state == OwnershipState::Reserved, "autonomous lease expiry");
    f.now += 100 * ms;
    check(observe() == 5, "reservation countdown is not a semantic change");
    f.now = f.view().deadline;
    check(observe() == 6 && f.view().state == OwnershipState::Inhibited, "autonomous reservation expiry");
    check(observe(false) == 7 && observe(false) == 7, "adapter retirement changes once");
    check(observe(true, "new-adapter") == 8, "adapter instance change");
    f.own.inhibit();
    check(observe(true, "new-adapter") == 9, "protective inhibit");
    auto view=f.view();
    view.motion_speed_revision=1;
    check(revision.observe(view,false,true,"new-adapter")==10,"initial speed catalogue");
    view.motion_speed_percent=25; view.motion_speed_revision=2;
    check(revision.observe(view,false,true,"new-adapter")==11,"speed selection wakes existing notice");
    check(revision.observe(view,false,true,"new-adapter")==11,"unchanged selection no extra wake");
    view.motion_speed_revision=0; view.motion_speed_percent=0;
    check(revision.observe(view,false,true,"new-adapter")==12,"capability removed");

}
void command_fence() {
    Fixture f; f.initial(); f.add(f.dev, Role::Developer);
    Core core{"generation", [&f] { return "op-" + std::to_string(++f.id); }};
    const Capture profile{"CAM01", "TEST_PROFILE", 1};
    auto authority = [&]() {
        auto a = f.own.authority(f.now);
        a.manual = true; a.capture_ready = true; a.ready_profile = profile; a.safety_allows_capture = true; return a;
    };
    auto a = authority();
    const auto request = "generation:" + std::to_string(f.now + lease_duration) + ":req";
    const Core::Targets targets{registry::capture_target};
    auto submit = core.submit(request, registry::capture_id, a.context, profile, f.now + lease_duration, a, f.now);
    check(submit.code == "OK", "admitted");
    auto dispatch = core.claim(Lane::Normal, "exec", a, f.now, targets);
    check(dispatch.operation && dispatch.operation->state == State::Dispatched, "claimed");
    f.action(OwnershipAction::Takeover, f.dev);
    auto r = core.begin(Lane::Normal, request, dispatch.operation->operation_id, "exec", authority(), f.now, targets);
    check(!r.permit_until && core.status(Lane::Normal, request).operation->state == State::Rejected, "old queued command fenced");
}
}
int main() {
    try {
        for (auto test : {handback, lease_and_reservation, rotation, observer_elevation, bounded_and_expiry, protection_and_gap, invalid_event_and_pending_exit, developer_reservation_and_protection, visibility_revision, command_fence}) test();
        std::cout << "OWNERSHIP_HANDOVER_LEASE_ROTATION_BOUNDS_PROTECTION_VISIBILITY_COMMAND_FENCES PASS (10 groups)\n";
    } catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}

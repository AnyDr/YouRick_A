#include "core.hpp"
#include "registry_generated.hpp"

#include <algorithm>
#include <limits>
#include <stdexcept>
#include <utility>

namespace yorik::sch {
namespace {
constexpr Ns ms = 1000000;
constexpr Ns begin_window = 250 * ms; // logical/fixture permit, not qualified hardware timing
Ns after(Ns now, Ns delta) {
    return now > std::numeric_limits<Ns>::max() - delta ? std::numeric_limits<Ns>::max() : now + delta;
}
bool identifier(const std::string& id, std::size_t max = 128) {
    return !id.empty() && id.size() <= max &&
        std::all_of(id.begin(), id.end(), [](unsigned char c) {
            return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
                   (c >= '0' && c <= '9') || c == '_' || c == '-' || c == '.' || c == ':';
        });
}
bool context_valid(const Context& c) {
    return identifier(c.session) && identifier(c.lease) && identifier(c.epoch);
}
bool valid_capture(const Capture& c) {
    return identifier(c.camera, registry::camera_max) && identifier(c.preset, registry::preset_max)
        && c.revision >= registry::revision_min && c.revision <= registry::revision_max;
}
bool unresolved(State s) {
    return s == State::Queued || s == State::Dispatched || s == State::Executing || s == State::Uncertain;
}
State outcome_state(Outcome o) {
    switch (o) {
    case Outcome::Completed: return State::Completed;
    case Outcome::Failed: return State::Failed;
    case Outcome::Cancelled: return State::Cancelled;
    }
    throw std::invalid_argument("outcome");
}
Result okay(const Operation& o, bool replay = false, Ns until = 0) {
    return {"OK", o, replay, until};
}
} // namespace

Core::Core(IdFactory ids, std::uint32_t test_timeout)
    : ids_(std::move(ids)), test_timeout_(test_timeout) {
    if (!ids_ || test_timeout_ > std::min(registry::capture_timeout_ms, registry::stop_timeout_ms))
        throw std::invalid_argument("invalid SCH test timeout");
}
Result Core::deny(const char* code) {
    ++diag_.rejected;
    return {code, std::nullopt, false, 0};
}
const Operation* Core::find(Lane lane, const std::string& id) const {
    if (lane == Lane::Normal) {
        const auto it = ledger_.find(id);
        return it == ledger_.end() ? nullptr : &it->second;
    }
    for (const auto& stop : stops_) if (stop && stop->request_id == id) return &*stop;
    return nullptr;
}
Operation* Core::find(Lane lane, const std::string& id) {
    // All mutation is through the one owner of this non-const instance.
    return const_cast<Operation*>(std::as_const(*this).find(lane, id));
}
std::string Core::authority_error(const Operation& op, const Authority& a, Ns now) const {
    const auto& context=op.context; const auto& capture=op.capture;
    if (inhibited()) return "PROTECTIVE_INHIBIT";
    if (!context_valid(context) || !(context == a.context) || now >= a.expires ||
        (a.role != Role::Inspector && a.role != Role::Developer)) return "AUTHORITY_DENIED";
    if (op.program) {
        if (op.operational_logic)
            return a.logic_ready && !a.test_logic_ready && !a.logic_instance.empty() &&
                op.program->expected_instance==a.logic_instance ? "" : "LOGIC_UNAVAILABLE";
        return a.test_logic_ready && !a.logic_ready && op.program->expected_instance.empty() ? "" : "TEST_LOGIC_UNAVAILABLE";
    }
    if (!a.manual) return "MODE_DENIED";
    if (!a.capture_ready || !(capture == a.ready_profile)) return "CAPABILITY_UNAVAILABLE";
    if (!a.safety_allows_capture) return "SSM_RESTRICTED";
    return {};
}
void Core::change(Operation& op, State state, const char* reason, Ns now) {
    op.state = state;
    op.reason = reason;
    op.updated = now;
    if (state == State::Rejected) ++diag_.rejected;
    if (state == State::Expired) ++diag_.expired;
    if (state == State::Uncertain) ++diag_.uncertain;
    if (state == State::Completed) ++diag_.completed;
}
void Core::update(Operation& op, const Authority& a, Ns now) {
    if (op.state == State::Queued || op.state == State::Dispatched) {
        if (now >= op.start_by) {
            change(op, State::Expired, "START_DEADLINE", now);
        } else if (op.lane == Lane::Normal) {
            const auto reason = authority_error(op, a, now);
            if (!reason.empty()) change(op, State::Rejected, reason.c_str(), now);
        }
    } else if (op.state == State::Executing) {
        if (now >= op.result_by) change(op, State::Uncertain, "RESULT_TIMEOUT", now);
        else if (op.lane == Lane::Normal) {
            const auto reason = authority_error(op, a, now);
            if (!reason.empty()) change(op, State::Uncertain, reason.c_str(), now);
        }
        // Uncertain is not cancellation; a matching result may reconcile it.
    }
}
void Core::advance(const Authority& a, Ns now) {
    for (auto it = queue_.begin(); it != queue_.end();) {
        auto& op = ledger_.at(*it);
        update(op, a, now);
        if (op.state != State::Queued) it = queue_.erase(it);
        else ++it;
    }
    if (active_) {
        auto& op = ledger_.at(*active_);
        update(op, a, now);
        if (!unresolved(op.state)) active_.reset();
    }
    advance_protection(now);
}
void Core::retire_logic(const std::string& instance, Ns) {
    // Trusted supervisor has confirmed process absence. Preserve an uncertain
    // old result, never replay it; its stopped logical owner cannot mutate again.
    if (active_) {
        auto& op=ledger_.at(*active_);
        if (op.operational_logic && op.executor==instance && op.state==State::Uncertain)
            active_.reset();
    }
}
void Core::advance_protection(Ns now) {
    for (auto& stop : stops_) if (stop) update(*stop, Authority{}, now);
}
Result Core::submit(const std::string& request, const std::string& command,
                    const Context& context, const Capture& capture, Ns start_by,
                    const Authority& a, Ns now) {
    advance(a, now);
    if (!identifier(request) || command != registry::capture_id || !valid_capture(capture)
        || !context_valid(context)) return deny("INVALID_COMMAND");
    Operation op;
    op.request_id=request; op.command_id=command; op.context=context; op.capture=capture; op.start_by=start_by;
    return admit(std::move(op),a,now);
}
Result Core::submit_program(const std::string& request, const std::string& command,
                            const Context& context, const ProgramTransition& program, Ns start_by,
                            const Authority& a, Ns now) {
    advance(a,now);
    if (!identifier(request)||command!=registry::program_id||!context_valid(context)||
        !program.expected_revision||program.expected_revision>9007199254740991ULL||
        static_cast<unsigned>(program.action)>static_cast<unsigned>(ProgramAction::Finish)) return deny("INVALID_COMMAND");
    Operation op;
    op.request_id=request; op.command_id=command; op.context=context; op.program=program; op.start_by=start_by;
    op.operational_logic=a.logic_ready || !program.expected_instance.empty();
    return admit(std::move(op),a,now);
}
Result Core::admit(Operation op,const Authority& a,Ns now) {
    // Existing single bounded ledger, no second queue or permit path.
    const auto reason=authority_error(op,a,now);
    if (!reason.empty()) return deny(reason.c_str());
    if (auto* old=find(Lane::Normal,op.request_id)) {
        if (!(old->context==op.context)||!(old->capture==op.capture)||!(old->program==op.program)||
            old->command_id!=op.command_id||old->start_by!=op.start_by||old->operational_logic!=op.operational_logic) return deny("REQUEST_CONFLICT");
        return okay(*old,true);
    }
    const auto window=op.program?registry::program_window_ms:registry::capture_window_ms;
    if (op.start_by<=now||op.start_by-now>window*ms) return deny("INVALID_START_DEADLINE");
    if (queue_.size()>=queue_capacity||ledger_.size()>=ledger_capacity) { ++diag_.overflow; return deny("BUSY"); }
    op.operation_id=ids_(); op.admitted=op.updated=now;
    const auto request=op.request_id;
    auto it=ledger_.emplace(request,std::move(op)).first;
    queue_.push_back(request); ++diag_.admitted;
    return okay(it->second);
}
Result Core::protect(const std::string& request, const std::string& command, Trigger trigger, Ns now) {
    if (!identifier(request) || command != registry::stop_id ||
        (trigger != Trigger::Protective && trigger != Trigger::Emergency))
        return deny("INVALID_COMMAND");
    if (auto* old = find(Lane::Protective, request)) {
        if (old->trigger != trigger) return deny("REQUEST_CONFLICT");
        return okay(*old, true);
    }
    const std::size_t index = trigger == Trigger::Emergency ? 1 : 0;
    auto& slot = stops_[index];
    if (slot) return deny("ALREADY_LATCHED"); // latch is not a new successful operation
    Operation op;
    op.request_id = request; op.operation_id = ids_(); op.command_id = command;
    op.lane = Lane::Protective; op.trigger = trigger;
    op.admitted = op.updated = now; op.start_by = after(now, registry::stop_window_ms * ms);
    slot = std::move(op);
    ++diag_.admitted;
    // The independently retained inhibit acts immediately, not after dispatch.
    advance(Authority{}, now);
    return okay(*slot);
}
Result Core::status(Lane lane, const std::string& request) const {
    const auto* op = find(lane, request);
    return op ? okay(*op) : Result{"NOT_FOUND", std::nullopt, false, 0};
}
Result Core::issue(Operation& op, const std::string& executor, Ns now) {
    op.executor = executor;
    op.dispatched = now;
    change(op, State::Dispatched, "", now);
    ++diag_.dispatched;
    return okay(op);
}
Result Core::claim(Lane lane, const std::string& executor, const Authority& a, Ns now) {
    if (lane == Lane::Protective) advance_protection(now);
    else advance(a, now);
    if (!identifier(executor)) return deny("INVALID_EXECUTOR");
    if (lane == Lane::Protective) {
        // P0 has its own slot; it never waits on P1 completion or normal FIFO.
        for (auto index : {1u, 0u})
            if (stops_[index] && stops_[index]->state == State::Queued)
                return issue(*stops_[index], executor, now);
    } else if (!active_ && !queue_.empty()) {
        auto& op = ledger_.at(queue_.front());
        active_ = queue_.front();
        queue_.pop_front();
        return issue(op, executor, now);
    }
    return {"NO_WORK", std::nullopt, false, 0};
}
Result Core::begin(Lane lane, const std::string& request, const std::string& operation,
                   const std::string& executor, const Authority& a, Ns now) {
    if (lane == Lane::Protective) advance_protection(now);
    else advance(a, now);
    auto* op = find(lane, request);
    if (!op || op->operation_id != operation || op->executor != executor)
        return deny("EXECUTOR_FENCE");
    if (op->state != State::Dispatched) return deny("BEGIN_DENIED");
    // advance() rechecked expiry, inhibition and current external authority.
    // Grant is emitted only here; even an identical repeated Begin is denied.
    const auto max_ms = lane == Lane::Normal ? (op->program ? registry::program_timeout_ms : registry::capture_timeout_ms) : registry::stop_timeout_ms;
    const auto result_by = after(now, (test_timeout_ ? test_timeout_ : max_ms) * ms);
    const auto until = std::min({after(now, begin_window), op->start_by, result_by,
                                  lane == Lane::Normal ? a.expires : op->start_by});
    if (until <= now) return deny("BEGIN_DENIED");
    op->started = now;
    op->result_by = result_by;
    change(*op, State::Executing, "", now);
    ++diag_.begun;
    return okay(*op, false, until);
}
Result Core::report(Lane lane, const std::string& request, const std::string& operation,
                    const std::string& executor, Outcome outcome, Ns now, const std::string& reason,
                    Confirmation confirmation) {
    auto* op = find(lane, request);
    if (!op || op->operation_id != operation || op->executor != executor)
        return deny("EXECUTOR_FENCE");
    const bool real=confirmation==Confirmation::Logical;
    if (real != op->operational_logic || (real && !op->program))
        return deny("CONFIRMATION_DOMAIN_MISMATCH");
    if (op->program ? !identifier(reason) : !reason.empty()) return deny("INVALID_RESULT_REASON");
    const auto state = outcome_state(outcome);
    const auto result_reason=op->program?reason:std::string("TEST_CONFIRMATION");
    if (op->test_confirmation || op->logical_confirmation) {
        return op->state == state && op->reason==result_reason ? okay(*op, true) : deny("RESULT_CONFLICT");
    }
    if (op->state != State::Executing && op->state != State::Uncertain)
        return deny("RESULT_WITHOUT_BEGIN");
    op->logical_confirmation = real;
    op->test_confirmation = !real;
    change(*op, state, result_reason.c_str(), now);
    if (lane == Lane::Normal && active_ && *active_ == request) active_.reset();
    return okay(*op);
}
Diagnostics Core::diagnostics() const {
    auto result = diag_;
    result.queued = queue_.size(); result.retained = ledger_.size();
    result.protective_latched = inhibited();
    result.emergency_latched = stops_[1].has_value();
    result.normal_active = active_.has_value();
    return result;
}
} // namespace yorik::sch

#include "ownership.hpp"

#include <algorithm>
#include <limits>
#include <stdexcept>
#include <tuple>
#include <utility>

namespace yorik::sch {
namespace {
bool controller(Role role) { return role == Role::Inspector || role == Role::Developer; }
bool ready(const SessionRef& ref) {
    return !ref.state_stream.empty() && !ref.control_stream.empty();
}
bool vacancy(const OwnershipView& v) {
    return v.state == OwnershipState::Free ||
        (v.state == OwnershipState::Inhibited &&
         (v.reason == "OWNER_RELEASED" || v.reason == "OWNER_LOGOUT" ||
          v.reason == "OWNER_SESSION_INVALID" || v.reason == "RESERVATION_EXPIRED"));
}
}
std::uint64_t OwnershipRevision::observe(const OwnershipView& v, bool logical,
                                         bool active, const std::string& instance) {
    // The HELD deadline moves on every valid heartbeat. It still governs
    // authority in Ownership; it is not a semantic change for subscribers.
    const auto key = [](const OwnershipView& x) {
        return std::tie(x.state, x.generation, x.lease, x.subject, x.role, x.reason,
                        x.warning, x.protection, x.adapter_fault, x.power_available,
                        x.power_block_reason,x.power_request_id,x.power_state,x.power_reason,
                        x.motion_speed_revision,x.motion_speed_percent);
    };
    const bool deadline_changed = previous_ && v.state != OwnershipState::Held &&
                                  v.deadline != previous_->deadline;
    if (!previous_ || key(*previous_) != key(v) || deadline_changed ||
        logical_ != logical || active_ != active || instance_ != instance) {
        if (revision_ == std::numeric_limits<std::uint64_t>::max())
            throw std::overflow_error("Ownership revision exhausted");
        previous_ = v;
        logical_ = logical;
        active_ = active;
        instance_ = instance;
        ++revision_;
    }
    return revision_;
}

Ownership::Ownership(Core::IdFactory ids, logger::Sink* sink) : ids_(std::move(ids)), logger_(sink) {
    v_.generation = ids_();
}
void Ownership::transition(OwnershipState state, const char* reason,
                           const std::string& subject, Ns deadline) {
    // subject may alias v_.subject.
    const std::string next = subject;
    v_.state = state; v_.reason = reason; v_.subject = next;
    v_.generation = ids_(); v_.lease.clear(); v_.deadline = deadline;
    v_.warning = false; activity_ = 0; heartbeat_ = 0;
}
void Ownership::fault() {
    v_.adapter_fault = true;
    sessions_.clear();
    transition(OwnershipState::Inhibited, "ADAPTER_SEQUENCE_OR_FRESHNESS_LOST");
}
void Ownership::inhibit() {
    if (!v_.protection) {
        v_.protection = true;
        transition(OwnershipState::Inhibited, "PROTECTION_INHIBIT");
    }
}
void Ownership::reserve(const char* reason, Ns start, Ns now) {
    auto it = sessions_.find(v_.subject);
    if (it == sessions_.end() || now >= it->second.expires) {
        transition(OwnershipState::Inhibited, "OWNER_SESSION_INVALID");
        return;
    }
    const auto deadline = std::min(it->second.expires, start + reservation_duration);
    // Expired streams may never resume the lease via heartbeat.
    it->second.connected = false;
    if (now >= deadline) transition(OwnershipState::Inhibited, "RESERVATION_EXPIRED");
    else transition(OwnershipState::Reserved, reason, v_.subject, deadline);
}
void Ownership::advance(Ns now) {
    for (auto it = sessions_.begin(); it != sessions_.end();) {
        if (now < it->second.expires) { ++it; continue; }
        if (it->first == v_.subject)
            transition(OwnershipState::Inhibited, v_.state == OwnershipState::TransferPending ?
                       "REQUESTER_SESSION_INVALID" : v_.state == OwnershipState::Reserved ?
                       "RESERVATION_EXPIRED" : "OWNER_SESSION_INVALID");
        it = sessions_.erase(it);
    }
    if (!v_.deadline) return;
    if (now >= v_.deadline) {
        if (v_.state == OwnershipState::Held) reserve("CONTROL_TIMEOUT", activity_, now);
        else transition(OwnershipState::Inhibited, v_.state == OwnershipState::Reserved ?
                        "RESERVATION_EXPIRED" : "TRANSFER_TIMEOUT");
    } else if (v_.state == OwnershipState::Held)
        v_.warning = now >= activity_ + warning_duration;
}
bool Ownership::role_available(Role role, const std::string& except) const {
    std::size_t count = 0;
    for (const auto& entry : sessions_)
        if (entry.first != except && entry.second.role == role) ++count;
    return role != Role::None && count < (role == Role::Observer ? 3U : 1U);
}
bool Ownership::bound(const Session& s, const SessionRef& ref) const {
    return s.connected && ready(s.ref) && ref.state_stream == s.ref.state_stream &&
           ref.control_stream == s.ref.control_stream;
}
void Ownership::grant(const Session& s, const char* reason, Ns observed) {
    transition(OwnershipState::Held, reason, s.ref.session,
               std::min(s.expires, observed + lease_duration));
    v_.lease = ids_(); activity_ = observed;
}
std::string Ownership::apply(const OwnershipEvent& e, Ns now) {
    advance(now);
    if (v_.adapter_fault) return "ADAPTER_RETIRED";
    if (e.sequence <= v_.sequence) return "STALE_SEQUENCE";
    // A lost event can hide logout, rotation or link loss. Never skip forward.
    // Timestamps originate at the trusted adapter on this Pi, not terminals.
    if (v_.sequence == std::numeric_limits<std::uint64_t>::max() ||
        e.sequence != v_.sequence + 1 || !e.observed || e.observed > now ||
        now - e.observed >= warning_duration ||
        e.observed > std::numeric_limits<Ns>::max() - session_duration) {
        fault(); return "ADAPTER_RETIRED";
    }
    v_.sequence = e.sequence;
    v_.last_event_code = apply_current(e, now);
    return v_.last_event_code;
}
std::string Ownership::apply_current(const OwnershipEvent& e, Ns now) {
    const auto& ref = e.ref;
    auto it = sessions_.find(ref.session);
    if (e.action == OwnershipAction::Register) {
        if (it != sessions_.end() || sessions_.size() >= 5 ||
            !role_available(e.role) || ref.session.empty() || ref.credential.empty() ||
            e.expires <= now || e.expires > e.observed + session_duration)
            return "SESSION_DENIED";
        sessions_.emplace(ref.session, Session{{ref.session, ref.credential, {}, {}}, e.role, e.expires});
        return "OK";
    }
    if (it == sessions_.end() || it->second.ref.credential != ref.credential)
        return "SESSION_FENCE";
    auto& s = it->second;
    const bool subject = v_.subject == ref.session;
    if (e.action == OwnershipAction::Logout) {
        if (subject) transition(OwnershipState::Inhibited,
            v_.state == OwnershipState::TransferPending ? "REQUESTER_LOGOUT" : "OWNER_LOGOUT");
        sessions_.erase(it);
        return "OK";
    }
    if (e.action == OwnershipAction::Rotate) {
        if ((s.role != Role::Inspector && s.role != Role::Observer) || e.role != Role::Developer ||
            e.new_credential.empty() || e.new_credential == ref.credential ||
            !role_available(e.role, ref.session) || e.expires != s.expires)
            return "ROTATION_DENIED";
        s.role = e.role; s.ref.credential = e.new_credential;
        s.connected = false;
        // Keep absolute deadline and lease identity, fence old commands/streams.
        if (subject) {
            v_.generation = ids_(); heartbeat_ = 0;
            v_.reason = v_.state == OwnershipState::Reserved ? "RESERVATION_ELEVATED" : "OWNER_ELEVATED";
        }
        return "OK";
    }
    if (!controller(s.role)) return "ROLE_DENIED";
    if (e.action == OwnershipAction::Bind) {
        if (!ready(ref) || ref.state_stream == ref.control_stream) return "STREAM_REQUIRED";
        if (ref.state_stream == s.ref.state_stream && ref.control_stream == s.ref.control_stream)
            return s.connected ? "ALREADY_BOUND" : "STREAM_RETIRED";
        s.ref = ref; s.connected = true;
        // New authenticated pair is an explicit fence, not a lease renewal.
        if (subject) { v_.generation = ids_(); heartbeat_ = 0; }
        return "OK";
    }
    if (!bound(s, ref)) return "STREAM_FENCE";
    // A close of the current pair is a loss even across handback. Old pairs
    // are already fenced above; do not ignore a genuine close just because
    // another session changed the ownership generation.
    if (e.action == OwnershipAction::Lost) {
        s.connected = false;
        if (subject && v_.state == OwnershipState::Held) reserve("CONTROL_LINK_LOST", e.observed, now);
        else if (subject && v_.state == OwnershipState::TransferPending)
            transition(OwnershipState::Inhibited, "REQUESTER_LINK_LOST");
        return "OK";
    }
    if (e.generation != v_.generation) return "OWNERSHIP_FENCE";
    if (v_.protection) return "PROTECTION_INHIBIT";
    switch (e.action) {
    case OwnershipAction::Synchronize:
        if (v_.state == OwnershipState::Reserved && subject)
            grant(s, "RESERVATION_RESTORED", e.observed);
        else if (vacancy(v_) && s.role == Role::Inspector)
            grant(s, "INSPECTOR_ASSIGNED", e.observed);
        else return "NO_AUTOMATIC_GRANT";
        return "OK";
    case OwnershipAction::Request:
        if (v_.state != OwnershipState::Free && v_.state != OwnershipState::Inhibited)
            return "CONTROL_UNAVAILABLE";
        grant(s, "EXPLICIT_CONTROL", e.observed); return "OK";
    case OwnershipAction::Takeover:
        if (v_.state != OwnershipState::Held || subject || s.role != Role::Developer)
            return "TAKEOVER_DENIED";
        transition(OwnershipState::TransferPending, "TAKEOVER_PENDING", ref.session,
                   std::min(s.expires, e.observed + lease_duration));
        return "OK";
    case OwnershipAction::Complete:
        if (v_.state != OwnershipState::TransferPending || !subject || s.role != Role::Developer)
            return "TAKEOVER_DENIED";
        grant(s, "TAKEOVER_CONFIRMED", e.observed); return "OK";
    case OwnershipAction::Heartbeat:
    case OwnershipAction::Release:
        if (v_.state != OwnershipState::Held || !subject || e.lease != v_.lease)
            return "LEASE_FENCE";
        if (e.action == OwnershipAction::Release) {
            if (s.role != Role::Developer) return "ROLE_DENIED";
            transition(OwnershipState::Inhibited, "OWNER_RELEASED"); return "OK";
        }
        if (!e.heartbeat_sequence || e.heartbeat_sequence <= heartbeat_ || e.observed < activity_)
            return "HEARTBEAT_FENCE";
        heartbeat_ = e.heartbeat_sequence; activity_ = e.observed;
        v_.deadline = std::min(s.expires, activity_ + lease_duration);
        v_.warning = false; return "OK";
    default: return "ACTION_DENIED";
    }
}
void Ownership::log_view(Ns now) noexcept {
    if(!logger_)return;
    std::array<char,37> generation{};
    if(v_.generation.size()<generation.size())
        std::copy(v_.generation.begin(),v_.generation.end(),generation.begin());
    if(logged_&&generation==logged_generation_&&v_.state==logged_state_&&v_.role==logged_role_&&
        v_.warning==logged_warning_&&v_.protection==logged_protection_&&v_.adapter_fault==logged_fault_)return;
    const char* code="SCH_OWNERSHIP_FREE";
    switch(v_.state){case OwnershipState::Held:code="SCH_OWNERSHIP_HELD";break;
        case OwnershipState::Inhibited:code="SCH_OWNERSHIP_INHIBITED";break;
        case OwnershipState::Reserved:code="SCH_OWNERSHIP_RESERVED";break;
        case OwnershipState::TransferPending:code="SCH_OWNERSHIP_TRANSFER_PENDING";break;
        default:break;}
    auto role=v_.role==Role::Inspector?logger::Role::Inspector:
        v_.role==Role::Developer?logger::Role::Developer:logger::Role::System;
    const auto severity=v_.protection||v_.adapter_fault?logger::Severity::Critical:
        v_.warning||v_.state==OwnershipState::Reserved?logger::Severity::Warning:logger::Severity::Notice;
    const std::string_view reason=v_.protection?std::string_view("PROTECTION_INHIBIT"):
        v_.adapter_fault?std::string_view("ADAPTER_FAULT"):
        v_.warning?std::string_view("LINK_WARNING"):std::string_view(v_.reason);
    logger_->offer({now,severity,logger::Phase::Observed,role,code,reason});
    logged_=true;logged_generation_=generation;logged_state_=v_.state;logged_role_=v_.role;
    logged_warning_=v_.warning;logged_protection_=v_.protection;logged_fault_=v_.adapter_fault;
}
OwnershipView Ownership::view(Ns now) {
    advance(now);
    auto it = sessions_.find(v_.subject);
    v_.role = it == sessions_.end() ? Role::None : it->second.role;
    log_view(now);
    return v_;
}
bool Ownership::matches_motion_source(const SessionRef& ref,const Context& context,Ns now) {
    const auto grant=authority(now);
    const auto it=sessions_.find(ref.session);
    return grant.role!=Role::None && grant.expires>now && grant.context==context &&
        ref.session==context.session && it!=sessions_.end() &&
        it->second.ref.credential==ref.credential && bound(it->second,ref);
}
Authority Ownership::authority(Ns now) {
    advance(now);
    auto it = sessions_.find(v_.subject);
    if (v_.state != OwnershipState::Held || v_.warning || v_.protection ||
        v_.adapter_fault || it == sessions_.end() || !it->second.connected || !ready(it->second.ref)) return {};
    return {{v_.subject, v_.lease, v_.generation}, it->second.role, v_.deadline, false, false, {}};
}
} // namespace yorik::sch

#pragma once

#include "core.hpp"

namespace yorik::sch {
inline constexpr Ns ownership_second = 1000000000ULL;
inline constexpr Ns lease_duration = 2 * ownership_second;
inline constexpr Ns warning_duration = ownership_second;
inline constexpr Ns reservation_duration = 180 * ownership_second;
inline constexpr Ns session_duration = 8 * 3600 * ownership_second;

enum class OwnershipState { Free, Held, Inhibited, TransferPending, Reserved };
enum class OwnershipAction { Register, Rotate, Bind, Synchronize, Heartbeat, Lost, Logout,
                             Takeover, Complete, Release, Request };
struct SessionRef {
    std::string session, credential, state_stream, control_stream;
};
struct OwnershipEvent {
    OwnershipAction action;
    std::uint64_t sequence = 0;
    Ns observed = 0;
    SessionRef ref;
    std::string generation, lease, new_credential;
    Role role = Role::None;
    Ns expires = 0;
    std::uint64_t heartbeat_sequence = 0;
};
struct OwnershipView {
    OwnershipState state = OwnershipState::Free;
    std::string generation, lease, subject, reason = "INITIAL", last_event_code;
    Role role = Role::None;
    Ns deadline = 0;
    bool warning = false, protection = false, adapter_fault = false;
    std::uint64_t sequence = 0;
    bool power_available=false;
    std::string power_block_reason, power_request_id, power_reason;
    State power_state=State::Rejected;
    std::uint64_t motion_speed_revision=0; // 0 = not configured
    std::uint32_t motion_speed_percent=0; // selected, not measured/actuating
};

// Read-only semantic revision for the sole SCH owner's projection. Never
// changes lease/session state. Independent of request sequence and lease ACKs.
class OwnershipRevision {
public:
    std::uint64_t observe(const OwnershipView&, bool logical_authority,
                          bool adapter_active, const std::string& adapter_instance);
private:
    std::optional<OwnershipView> previous_;
    bool logical_ = false, active_ = false;
    std::string instance_;
    std::uint64_t revision_ = 0;
};

// One owner, same monotonic domain as SCH. Session facts are accepted only
// from the trusted Web capability, never directly from a terminal.
class Ownership {
public:
    explicit Ownership(Core::IdFactory ids, logger::Sink* sink = nullptr);
    void advance(Ns now);
    std::string apply(const OwnershipEvent&, Ns now);
    OwnershipView view(Ns now);
    Authority authority(Ns now);
    // Current bound pair and credential, in addition to the logical grant.
    bool matches_motion_source(const SessionRef&, const Context&, Ns now);
    void inhibit();
private:
    struct Session {
        SessionRef ref;
        Role role;
        Ns expires;
        bool connected = false;
    };
    Core::IdFactory ids_;
    std::map<std::string, Session> sessions_;
    OwnershipView v_;
    logger::Sink* const logger_;
    bool logged_=false;
    std::array<char,37> logged_generation_{};
    OwnershipState logged_state_=OwnershipState::Free;
    Role logged_role_=Role::None;
    bool logged_warning_=false,logged_protection_=false,logged_fault_=false;
    void log_view(Ns) noexcept;
    Ns activity_ = 0;
    std::uint64_t heartbeat_ = 0;
    void transition(OwnershipState, const char*, const std::string& = {}, Ns = 0);
    void reserve(const char*, Ns start, Ns now);
    void grant(const Session&, const char*, Ns observed);
    void fault();
    std::string apply_current(const OwnershipEvent&, Ns now);
    bool role_available(Role, const std::string& except = {}) const;
    bool bound(const Session&, const SessionRef&) const;
};
} // namespace yorik::sch

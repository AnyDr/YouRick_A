#pragma once
#include "../../logger/cpp/outbox.hpp"

#include <array>
#include <cstdint>
#include <deque>
#include <functional>
#include <map>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace yorik::sch {
using Ns = std::uint64_t;
inline constexpr std::size_t queue_capacity = 8;
inline constexpr std::size_t ledger_capacity = 1024;
inline constexpr Ns terminal_retention_ns = 60000000000ULL;

enum class Role { None, Inspector, Developer, Observer };
enum class State { Queued, Dispatched, Preparing, Executing, Completed, Rejected, Expired, Failed, Cancelled, Uncertain };
enum class Lane { Normal, Protective };
enum class Trigger { Protective, Emergency };
enum class Outcome { Completed, Failed, Cancelled };
// Evidence classes are mutually exclusive. Logical completion is not actuation.
enum class Confirmation { Test, Logical };
// Native capture results are distinctly typed, never a TEST or logical ACK.
enum class CaptureDisposition { Committed, Unstarted, Unknown };
enum class ConfigurationDisposition { Applied, Rejected, Unknown };
struct StorageReceipt {
    std::string operation, frame, original, metadata;
    std::uint64_t original_revision = 0, metadata_revision = 0, committed_realtime_ns = 0;
    bool operator==(const StorageReceipt& rhs) const {
        return operation == rhs.operation && frame == rhs.frame && original == rhs.original &&
            metadata == rhs.metadata && original_revision == rhs.original_revision &&
            metadata_revision == rhs.metadata_revision && committed_realtime_ns == rhs.committed_realtime_ns;
    }
};

struct Context {
    std::string session, lease, epoch;
    bool operator==(const Context& rhs) const {
        return session == rhs.session && lease == rhs.lease && epoch == rhs.epoch;
    }
};
struct Capture {
    std::string camera, preset;
    std::uint32_t revision = 0;
    bool operator==(const Capture& rhs) const {
        return camera == rhs.camera && preset == rhs.preset && revision == rhs.revision;
    }
};
// Readback is a trusted Vision observation of its durable active snapshot.
struct ConfigurationValue {
    std::string preset, request_id;
    std::uint32_t preset_revision = 0;
    std::uint64_t revision = 0;
    bool operator==(const ConfigurationValue& rhs) const {
        return preset==rhs.preset && request_id==rhs.request_id &&
            preset_revision==rhs.preset_revision && revision==rhs.revision;
    }
};
struct ConfigurationSelection {
    std::string preset;
    std::uint32_t preset_revision = 0;
    std::uint64_t expected_revision = 0;
    bool operator==(const ConfigurationSelection& rhs) const {
        return preset==rhs.preset && preset_revision==rhs.preset_revision &&
            expected_revision==rhs.expected_revision;
    }
};
enum class PowerAction { Shutdown, Reboot };
enum class ProgramAction { SelectMan, SelectAuto, Start, Pause, Resume, Finish };
struct ProgramTransition {
    ProgramAction action;
    std::uint64_t expected_revision;
    std::string expected_instance{};
    bool operator==(const ProgramTransition& rhs) const {
        return action==rhs.action && expected_revision==rhs.expected_revision && expected_instance==rhs.expected_instance;
    }
};
// Supplied by the native SCH ownership state or the isolated R02.C TEST
// fixture. The command ledger consumes this local observation, not credentials.
struct Authority {
    Context context;
    Role role = Role::None;
    Ns expires = 0;
    bool manual = false, capture_ready = false;
    Capture ready_profile;
    bool safety_allows_capture = false; // target-specific current SSM evidence or explicit TEST fixture
    bool test_logic_ready = false; // isolated logical fixture, never physical permission
    std::string logic_instance{};
    bool logic_ready = false; // authenticated real logical executor, never physical permission
    std::string capture_instance{}; // actual supervised Vision capability, empty in TEST
    bool power_ready = false; // current scoped bench readiness
    bool program_idle = false;
    std::optional<ConfigurationValue> configuration{}; // current capability readback, not a local default
    bool program_motion_settled = true; // pre-start fence when a control-capable Motion owner is bound
};
struct Operation {
    std::string request_id, operation_id, command_id, target;
    Lane lane = Lane::Normal;
    Trigger trigger = Trigger::Protective;
    Context context;
    Capture capture;
    std::optional<ProgramTransition> program;
    std::optional<PowerAction> power;
    std::optional<ConfigurationSelection> configuration;
    std::optional<ConfigurationValue> configuration_before, configuration_result;
    Role configuration_role = Role::None;
    Role admitted_role = Role::None; // immutable authenticated owner at admission; never a credential
    State state = State::Queued;
    std::string reason, executor;
    Ns admitted = 0, start_by = 0, dispatched = 0, started = 0, result_by = 0, updated = 0;
    bool operational_logic = false; // pinned at admission, never convertible from TEST
    bool test_confirmation = false;
    bool logical_confirmation = false;
    bool operational_capture = false;
    std::string capture_instance, storage_operation;
    Ns prepared = 0;
    std::optional<StorageReceipt> storage_receipt;
    bool confirmed_unstarted = false;
    bool capture_retired = false;
};
struct Result {
    std::string code;
    std::optional<Operation> operation;
    bool replay = false;
    // One-shot begin answer. Evidence namespace is pinned on the operation.
    // Never present on query or replay.
    Ns permit_until = 0;
};
struct Diagnostics {
    std::uint64_t admitted = 0, rejected = 0, dispatched = 0, begun = 0,
        completed = 0, expired = 0, uncertain = 0, overflow = 0;
    std::size_t queued = 0, retained = 0;
    bool protective_latched = false, emergency_latched = false, normal_active = false;
};

// Single owner / no internal threads or I/O. Inputs from the service's
// authenticated-capability boundary, not a credential supplied by a caller.
class Core {
public:
    using IdFactory = std::function<std::string()>;
    // Shorter timeout only for isolated tests; 0 uses the registry limit.
    // Explicit capability scope from the trusted endpoint, never from Submit.
    using Targets = std::vector<std::string_view>;
    explicit Core(std::string generation, IdFactory ids, std::uint32_t test_result_timeout_ms = 0);
    void set_logger(logger::Sink* sink) noexcept { logger_=sink; }
    Core(const Core&) = delete;
    Core& operator=(const Core&) = delete;

    Result submit(const std::string& request, const std::string& command,
                  const Context&, const Capture&, Ns start_by, const Authority&, Ns now, bool operational_capture = false);
    Result submit_program(const std::string& request, const std::string& command,
                          const Context&, const ProgramTransition&, Ns start_by, const Authority&, Ns now);
    Result submit_configuration(const std::string&, const std::string&, const Context&,
                                const ConfigurationSelection&, Ns, const Authority&, Ns);
    bool configuration_pending() const;
    Result begin_configuration(const std::string&, const std::string&, const std::string&,
                               const Authority&, Ns);
    Result report_configuration(const std::string&, const std::string&, const std::string&,
                                ConfigurationDisposition, const std::optional<ConfigurationValue>&, const std::string&, Ns,
                                const Authority* reconciliation_authority=nullptr);
    Result submit_power(const std::string&, const std::string&, const Context&, PowerAction, Ns,
                        const Authority&, Ns);
    bool power_fenced() const { return power_fenced_; }
    void restore_power_fence() { power_fenced_=true; }
    bool unsettled_normal() const;
    bool program_motion_transition_pending() const;
    const std::optional<Operation>& power_operation() const { return power_; }
    void power_started(Ns now);
    void power_result(State state, const char* reason, Ns now);
    Result protect(const std::string& request, const std::string& command, Trigger, Ns now);
    Result status(Lane, const std::string& request) const;
    Result claim(Lane, const std::string& executor, const Authority&, Ns now, const Targets&);
    Result begin(Lane, const std::string& request, const std::string& operation,
                 const std::string& executor, const Authority&, Ns now, const Targets&,
                 const std::string& storage_operation = {});
    // Capture-only preparation starts the fixed execution deadline; never grants exposure.
    Result prepare_capture(const std::string& request, const std::string& operation,
                           const std::string& executor, const Authority&, Ns now, const Targets&);
    Result report_capture(const std::string& request, const std::string& operation,
                           const std::string& executor, CaptureDisposition, Ns now, const Targets&,
                           const std::string& reason, const std::string& storage_operation = {},
                           const std::optional<StorageReceipt>& receipt = std::nullopt,
                           const Authority* reconciliation_authority = nullptr);
    Result report(Lane, const std::string& request, const std::string& operation,
                  const std::string& executor, Outcome, Ns now, const Targets&, const std::string& reason = {},
                  Confirmation confirmation = Confirmation::Test);
    void advance(const Authority&, Ns now);
    void retire_logic(const std::string& instance, Ns now);
    void retire_capture(const std::string& instance, Ns now);
    bool capture_work_pending() const;
    Ns capture_revision() const { return capture_revision_; }
    void advance_protection(Ns now);
    Diagnostics diagnostics() const;
private:
    const std::string generation_;
    IdFactory ids_;
    std::uint32_t test_timeout_;
    std::map<std::string, Operation> ledger_;
    struct Resource {
        std::deque<std::string> queue;
        std::optional<std::string> active;
        std::size_t retained = 0;
    };
    // Only the canonical DISCRETE_ACTION targets are installed here.
    std::map<std::string, Resource, std::less<>> resources_;
    // Ordered index of terminal entries in the same ledger, not another owner.
    std::deque<std::string> terminal_;
    void prune(Ns now);
    // Separate bounded records, independent of ordinary capacity. Sticky until
    // service restart (TEST only; production latch recovery belongs to SSM).
    std::array<std::optional<Operation>, 2> stops_;
    Diagnostics diag_;
    // One bounded, boot-scoped maintenance slot; ordinary resource quotas unchanged.
    std::optional<Operation> power_;
    bool power_fenced_=false;
    Ns capture_revision_ = 0;
    void capture_changed(const Operation&);
    bool inhibited() const { return stops_[0].has_value() || stops_[1].has_value(); }
    Operation* find(Lane, const std::string&);
    const Operation* find(Lane, const std::string&) const;
    std::string authority_error(const Operation&, const Authority&, Ns, bool check_capture_ready = true) const;
    Result admit(Operation, const Authority&, Ns);
    void change(Operation&, State, const char*, Ns);
    void update(Operation&, const Authority&, Ns);
    logger::Sink* logger_=nullptr;
    void log_operation(const Operation&, logger::Phase, Ns) noexcept;
    Result deny_admission(const char*, const std::string&, const std::string&, Ns);
    Result deny(const char*);
    Result issue(Operation&, const std::string&, Ns);
};
} // namespace yorik::sch

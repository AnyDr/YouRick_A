#pragma once
#include "../../logger/cpp/outbox.hpp"
#include <cstdint>
#include <optional>
#include <string>

namespace yorik::logic {
enum class Mode { Man, Auto };
enum class Program { Idle, Run, Pause };
enum class Action { SelectMan, SelectAuto, Start, Pause, Resume, Finish };
struct State {
    Mode mode = Mode::Man;
    Program program = Program::Idle;
    std::uint64_t revision = 1;
    std::optional<std::string> fixture_mission;
    std::string reason = "INITIAL";
};
// Pure logical state owner. A fixture mission is accepted only by the explicit
// isolated constructor, never by the operational default constructor. Logical
// mode selection cannot assert movement, exposure, standstill or completeness.
class Core {
public:
    Core() = default;
    explicit Core(std::optional<std::string> fixture_mission);
    void set_logger(logger::Sink* sink) noexcept;
    Core(const Core&) = delete;
    Core& operator=(const Core&) = delete;
    const State& state() const noexcept { return state_; }
    std::string apply(Action, std::uint64_t expected_revision, bool current_authority);
    void authority_lost(const std::string& reason);
private:
    State state_;
    logger::Sink* logger_=nullptr;
    void log_state(bool mode_changed,bool program_changed,logger::Phase) noexcept;
    bool isolated_ = false;
    void change(Mode, Program, const std::string&);
};
const char* name(Mode);
const char* name(Program);
// Identity contract only: no allocation or persistence by this component yet.
// A diagnostic TEST record never carries a real Mission or planned point ID.
struct CaptureIdentity {
    std::optional<std::string> mission, point;
    std::string camera, frame, operation;
    std::uint32_t attempt = 0;
};
bool valid_capture_identity(const CaptureIdentity&, bool mission_context);
} // namespace yorik::logic

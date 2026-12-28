#include "logic.hpp"
#include <algorithm>
#include <stdexcept>
#include <utility>

namespace yorik::logic {
namespace {
constexpr std::uint64_t max_revision = 9007199254740991ULL;
bool uuid(const std::string& s) {
    if (s.size()!=36 || s[14]!='4' || std::string("89ab").find(s[19])==std::string::npos) return false;
    for (std::size_t n=0;n<s.size();++n) {
        char c=s[n];
        if (n==8 || n==13 || n==18 || n==23) { if (c!='-') return false; }
        else if (!((c>='0'&&c<='9')||(c>='a'&&c<='f'))) return false;
    }
    return true;
}
}
Core::Core(std::optional<std::string> fixture_mission) : isolated_(true) {
    if (fixture_mission && !uuid(*fixture_mission)) throw std::invalid_argument("INVALID_FIXTURE_MISSION");
    state_.fixture_mission=std::move(fixture_mission);
}
void Core::set_logger(logger::Sink* sink) noexcept {
    logger_=sink;
    if(logger_)log_state(true,true,logger::Phase::Observed);
}
void Core::log_state(bool mode_changed,bool program_changed,logger::Phase phase) noexcept {
    if(!logger_)return;
    const auto now=logger::observed_now();
    if(mode_changed) logger_->offer({now,logger::Severity::Notice,phase,logger::Role::System,
        state_.mode==Mode::Man?"LOGIC_MODE_MAN":"LOGIC_MODE_AUTO",state_.reason});
    if(program_changed) logger_->offer({now,logger::Severity::Notice,phase,logger::Role::System,
        state_.program==Program::Idle?"LOGIC_PROGRAM_IDLE":
        state_.program==Program::Run?"LOGIC_PROGRAM_RUN":"LOGIC_PROGRAM_PAUSE",state_.reason});
}
void Core::change(Mode mode, Program program, const std::string& reason) {
    if (state_.revision>=max_revision) throw std::overflow_error("LOGIC_REVISION_LIMIT");
    const bool mc=state_.mode!=mode,pc=state_.program!=program;
    state_.mode=mode; state_.program=program; state_.reason=reason; ++state_.revision;
    log_state(mc,pc,logger::Phase::Applied);
}
std::string Core::apply(Action action, std::uint64_t expected, bool authority) {
    if (!authority) return "AUTHORITY_DENIED";
    if (expected!=state_.revision) return "STATE_REVISION_MISMATCH";
    const auto m=state_.mode; const auto p=state_.program;
    switch(action) {
    case Action::SelectMan: case Action::SelectAuto: {
        if (p==Program::Run) return "MODE_LOCKED";
        auto next=action==Action::SelectMan?Mode::Man:Mode::Auto;
        if (m!=next) change(next,p,isolated_?"TEST_MODE_SELECTED":"MODE_SELECTED");
        return "OK";
    }
    case Action::Start: case Action::Resume:
        if (p!=(action==Action::Start?Program::Idle:Program::Pause)) return "PROGRAM_TRANSITION_DENIED";
        if (!isolated_ || !state_.fixture_mission) return "MISSION_REQUIRED";
        if (m==Mode::Auto) return "NAVIGATION_UNQUALIFIED";
        change(m,Program::Run,"TEST_PROGRAM_RUNNING"); return "OK";
    case Action::Pause:
        if (p!=Program::Run) return "PROGRAM_TRANSITION_DENIED";
        change(m,Program::Pause,"TEST_PROGRAM_PAUSED"); return "OK";
    case Action::Finish:
        // Real FINISH requires confirmed stop + durable closure. Never fake it.
        if (p==Program::Run) change(m,Program::Pause,"STORAGE_UNAVAILABLE");
        return "STORAGE_UNAVAILABLE";
    }
    return "INVALID_ACTION";
}
void Core::authority_lost(const std::string& reason) {
    if (state_.program==Program::Run) change(state_.mode,Program::Pause,reason);
}
const char* name(Mode mode) { return mode==Mode::Man?"MAN":"AUTO"; }
const char* name(Program p) {
    switch(p) { case Program::Idle:return "IDLE"; case Program::Run:return "RUN"; case Program::Pause:return "PAUSE"; }
    throw std::logic_error("INVALID_PROGRAM");
}
bool valid_capture_identity(const CaptureIdentity& i, bool mission_context) {
    if (i.camera.size()!=5 || i.camera.substr(0,4)!="CAM0" || i.camera[4]<'1' || i.camera[4]>'5' ||
        !uuid(i.frame)||!uuid(i.operation)||i.frame==i.operation||!i.attempt) return false;
    if (!mission_context) return !i.mission && !i.point;
    return i.mission && i.point && uuid(*i.mission) && uuid(*i.point) && *i.mission!=*i.point &&
        *i.mission!=i.frame && *i.mission!=i.operation && *i.point!=i.frame && *i.point!=i.operation;
}
} // namespace yorik::logic

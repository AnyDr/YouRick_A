#include "logic.hpp"
#include <iostream>
#include <stdexcept>
using namespace yorik::logic;
namespace {
void check(bool value, const char* message) {
    if (!value) throw std::runtime_error(message);
}
const std::string mission="11111111-1111-4111-8111-111111111111";
const std::string point="22222222-2222-4222-8222-222222222222";
const std::string frame="33333333-3333-4333-8333-333333333333";
const std::string operation="44444444-4444-4444-8444-444444444444";
void transitions() {
    Core cold;
    check(cold.apply(Action::Start,1,true)=="MISSION_REQUIRED","no mission");
    check(cold.apply(Action::Finish,1,true)=="STORAGE_UNAVAILABLE","no fake finish");
    check(cold.apply(Action::SelectAuto,1,true)=="OK"&&cold.state().mode==Mode::Auto&&
          cold.state().reason=="MODE_SELECTED"&&cold.state().program==Program::Idle,"actual logical selection");
    check(cold.apply(Action::Start,2,true)=="MISSION_REQUIRED"&&!cold.state().fixture_mission,
          "operational start requires a real mission");
    check(cold.apply(Action::SelectMan,2,false)=="AUTHORITY_DENIED","actual selection requires authority");
    Core c(mission);
    auto apply=[&](Action a){return c.apply(a,c.state().revision,true);};
    check(c.apply(Action::Start,1,false)=="AUTHORITY_DENIED","authority");
    check(apply(Action::SelectAuto)=="OK"&&c.state().revision==2,"AUTO");
    check(c.apply(Action::SelectMan,1,true)=="STATE_REVISION_MISMATCH","stale");
    check(apply(Action::Start)=="NAVIGATION_UNQUALIFIED","no auto run");
    check(apply(Action::SelectMan)=="OK"&&apply(Action::Start)=="OK","manual logical start");
    check(c.state().program==Program::Run&&apply(Action::SelectAuto)=="MODE_LOCKED","mode lock");
    check(apply(Action::Pause)=="OK"&&apply(Action::SelectAuto)=="OK","paused mode");
    check(apply(Action::Resume)=="NAVIGATION_UNQUALIFIED","auto resume denied");
    check(apply(Action::SelectMan)=="OK"&&apply(Action::Resume)=="OK","explicit resume");
    c.authority_lost("TEST_AUTHORITY_LOST");
    auto rev=c.state().revision;
    check(c.state().program==Program::Pause&&c.state().reason=="TEST_AUTHORITY_LOST","loss pauses");
    c.authority_lost("TEST_AUTHORITY_LOST");
    check(c.state().revision==rev,"no repeat transition");
    check(apply(Action::Resume)=="OK"&&apply(Action::Finish)=="STORAGE_UNAVAILABLE"&&
          c.state().program==Program::Pause&&c.state().fixture_mission==mission,"durable closure required");
    check(Core(mission).state().program==Program::Idle,"restart no replay");
}
void identity() {
    CaptureIdentity i{mission,point,"CAM05",frame,operation,1};
    check(valid_capture_identity(i,true)&&!valid_capture_identity(i,false),"mission identity");
    i.mission.reset();check(!valid_capture_identity(i,true)&&!valid_capture_identity(i,false),"partial identity");
    i.point.reset();check(valid_capture_identity(i,false),"test identity");
    i.operation=frame;check(!valid_capture_identity(i,false),"collision");
    i.operation=operation;i.attempt=0;check(!valid_capture_identity(i,false),"attempt");
    i.attempt=1;i.camera="CAM06";check(!valid_capture_identity(i,false),"camera");
}
}
int main() {
    try { transitions(); identity(); std::cout<<"PROGRAM_FSM_AND_CAPTURE_IDENTITY PASS\n"; }
    catch (const std::exception& e) {std::cerr<<e.what()<<'\n';return 1;}
}

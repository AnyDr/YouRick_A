#pragma once
#include "motion_owner.hpp"

namespace yorik::sch {
// The authenticated adapter owns stream/credential and conservative clock
// translation. The SCH owns the grant, policy and target; neither is supplied
// by the terminal. The lane remains the sole gesture/sequence/expiry owner.
struct MotionInput {
    Context context;
    std::uint64_t gesture=0, sequence=0;
    Ns issued=0, deadline=0;
    bool begin=false;
    double drive=0, slide=0, turn=0;
    bool release=false;
};
inline const char* admit_motion_input(MotionOwner& owner,const std::string& generation,
                                     const MotionInput& input,const Authority& authority,
                                     const MotionPolicy& policy,bool current_source,Ns now) {
    if (!current_source || !(input.context==authority.context) ||
        authority.expires<=now ||
        (authority.role!=Role::Inspector && authority.role!=Role::Developer))
        return "MOTION_CONTEXT_FENCE";
    if (!input.gesture || !input.issued || input.gesture>input.issued ||
        input.issued>now || input.deadline<=now ||
        input.deadline-input.issued>MotionLane::ttl)
        return "MOTION_TIME_FENCE";
    if (input.release) {
        if (input.begin || !input.sequence || input.sequence>=(1ULL<<53) || input.drive!=0 || input.slide!=0 || input.turn!=0)
            return "INVALID_MOTION_RELEASE";
        return owner.release(input.context,input.gesture,input.sequence,authority,policy,now)
            ? "ADMITTED" : "MOTION_DENIED";
    }
    if (input.begin) {
        if (input.gesture!=input.issued || input.sequence ||
            input.drive!=0 || input.slide!=0 || input.turn!=0)
            return "INVALID_MOTION_BEGIN";
        return owner.begin({generation,input.context,input.gesture,input.issued,input.deadline},
                           authority,policy,now) ? "ADMITTED" : "MOTION_DENIED";
    }
    if (!input.sequence || input.sequence>=(1ULL<<53)) return "INVALID_MOTION_SEQUENCE";
    return owner.axes({input.context,input.gesture,input.sequence,input.issued,input.deadline,
                       input.drive,input.slide,input.turn},authority,policy,now)
        ? "ADMITTED" : "MOTION_DENIED";
}
}

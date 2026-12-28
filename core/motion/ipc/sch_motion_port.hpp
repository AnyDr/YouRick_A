#pragma once
#include "motion_ipc.hpp"
#include "../../sch/motion_bridge.hpp"

namespace yorik::motion {
// Construct the client only inside the bridge worker via this factory.
// Supervisor must supply the dedicated capability and both boot instances.
sch::MotionBridge::Factory make_sch_motion_port(std::filesystem::path, ycl::SharedAccess,
                                               std::string sch_instance, std::string motion_instance);
}

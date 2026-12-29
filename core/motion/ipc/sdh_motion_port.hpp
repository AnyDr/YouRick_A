#pragma once
#include "../telemetry.hpp"
#include "protocol.hpp"

namespace yorik::motion {
// Supervisor-issued grant: four per-group epochs and pinned SDH generation.
// No lifecycle/admin access from this producer.
struct SdhMotionGrant {
    std::filesystem::path writer_path;
    ycl::SharedAccess access;
    std::string generation;
    std::array<std::string,telemetry::groups.size()> epochs;
};
TelemetryPump::Factory make_sdh_motion_port(SdhMotionGrant);
}

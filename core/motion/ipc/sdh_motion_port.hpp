#pragma once
#include "../telemetry.hpp"
#include "protocol.hpp"

namespace yorik::motion {
// Supervisor-issued grant: two per-group epochs and pinned SDH generation.
// No lifecycle/admin access from this producer.
struct SdhMotionGrant {
    std::filesystem::path writer_path;
    ycl::SharedAccess access;
    std::string generation,battery_epoch,velocity_epoch;
};
TelemetryPump::Factory make_sdh_motion_port(SdhMotionGrant);
}

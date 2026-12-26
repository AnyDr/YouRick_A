#pragma once

#include "state.hpp"
#include <filesystem>
#include <sys/types.h>

namespace yorik::system_monitor {

// Read-only adapter for the existing root-owned redacted transaction view.
// Production binds only this fixed path/UID; arguments below permit isolated
// tests on a disposable directory without modifying the live root view.
sdh::Sample read_network_profile();
sdh::Sample read_network_profile(const std::filesystem::path& path, uid_t owner,
                                 const std::string& boot, double monotonic_seconds);

} // namespace yorik::system_monitor

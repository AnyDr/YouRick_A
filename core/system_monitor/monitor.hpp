#pragma once

#include "state.hpp"
#include <array>
#include <filesystem>

namespace yorik::system_monitor {

enum class Group { Computing, Storage, Network };

struct GroupSpec {
    Group kind;
    std::string owner, producer;
    std::vector<std::string> ids;
    std::uint64_t interval_ms;
};

// Binding membership is explicit; ownership, cadence and type semantics come
// from the one generated canonical SDH registry. No second registry.
using Groups = std::array<GroupSpec, 3>;
Groups groups(const sdh::Registry& registry);
using Generations = std::array<std::string, 3>;
std::vector<sdh::Binding> bindings(const Groups&, const Generations&);

// Local Linux paths. Alternative roots are used solely by deterministic tests;
// the isolated real producer uses these defaults and accepts no source paths.
struct Paths {
    std::filesystem::path proc = "/proc";
    std::filesystem::path sys = "/sys";
    std::filesystem::path root_storage = "/";
};

// One owner thread. Only the previous CPU counter set is retained.
// Kernel observation time is not a proven physical measurement timestamp;
// the wire observation times remain absent when unknown.
class Monitor {
public:
    explicit Monitor(const sdh::Registry&, Paths paths = {});
    std::vector<sdh::Sample> collect(Group);
private:
    struct Counter { std::uint64_t total, idle; };
    using Counters = std::map<std::string, Counter>;
    std::vector<sdh::Sample> computing();
    std::vector<sdh::Sample> cpu();
    std::vector<sdh::Sample> storage() const;
    std::vector<sdh::Sample> network() const;

    const sdh::Registry& registry_;
    const Paths paths_;
    const Groups groups_;
    std::optional<Counters> previous_cpu_;
};

// Advance from a schedule deadline, not acquisition completion; missed slots
// are skipped, never drained as a backlog. Nanoseconds on one monotonic clock.
std::uint64_t next_due(std::uint64_t due, std::uint64_t now, std::uint64_t interval_ns);

} // namespace yorik::system_monitor

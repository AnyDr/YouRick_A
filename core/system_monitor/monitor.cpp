#include "monitor.hpp"

#include <algorithm>
#include <arpa/inet.h>
#include <cerrno>
#include <charconv>
#include <cmath>
#include <cctype>
#include <cstring>
#include <fcntl.h>
#include <limits>
#include <iterator>
#include <locale>
#include <net/if.h>
#include <set>
#include <sstream>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <sys/statvfs.h>
#include <unistd.h>
#include <utility>

namespace yorik::system_monitor {
namespace {
using sdh::Sample;
using sdh::Value;
using sdh::Validity;
using sdh::Provenance;
using sdh::Error;
namespace fs = std::filesystem;
constexpr std::size_t max_file = 64 * 1024;
constexpr std::size_t max_cpu_rows = 128;
constexpr std::size_t max_interfaces = 32;

struct Fd {
    explicit Fd(int value) : value(value) {}
    ~Fd() { if (value >= 0) ::close(value); }
    Fd(const Fd&) = delete;
    Fd& operator=(const Fd&) = delete;
    int value;
};

Validity read_failure(int error) {
    return error == ENOENT || error == ENOTDIR ? Validity::Unavailable : Validity::Unknown;
}

struct Text { Validity state; std::string value; };
Text text_file(const fs::path& path, std::size_t limit = max_file) {
    Fd fd(::open(path.c_str(), O_RDONLY | O_CLOEXEC | O_NONBLOCK));
    if (fd.value < 0) return {read_failure(errno), {}};
    std::string out;
    char buffer[4096];
    while (true) {
        auto n = ::read(fd.value, buffer, std::min(sizeof(buffer), limit + 1 - out.size()));
        if (n < 0) {
            if (errno == EINTR) return {Validity::Unknown, {}}; // no unbounded retry
            return {read_failure(errno), {}};
        }
        if (!n) break;
        out.append(buffer, static_cast<std::size_t>(n));
        if (out.size() > limit) return {Validity::Invalid, {}};
    }
    const auto trim = [](unsigned char ch) { return ch == 0 || std::isspace(ch); };
    auto first = std::find_if_not(out.begin(), out.end(), trim);
    auto last = std::find_if_not(out.rbegin(), out.rend(), trim).base();
    if (first >= last) return {Validity::Invalid, {}};
    out = std::string(first, last);
    if (out.find('\0') != std::string::npos) return {Validity::Invalid, {}};
    return {Validity::Valid, std::move(out)};
}

std::istringstream input(const std::string& value) {
    std::istringstream result(value);
    result.imbue(std::locale::classic());
    return result;
}

template<class T>
std::optional<T> parse(const std::string& token) {
    T value{};
    const auto end = token.data() + token.size();
    auto result = std::from_chars(token.data(), end, value);
    if (result.ec != std::errc{} || result.ptr != end) return std::nullopt;
    return value;
}

std::optional<double> nonnegative_real(const std::string& token) {
    auto number = parse<double>(token);
    if (!number || !std::isfinite(*number) || *number < 0) return std::nullopt;
    return number;
}

Sample observation(std::string id, Provenance provenance, Validity state, Value value = {}) {
    return {std::move(id), std::move(value), state, provenance, std::nullopt, std::nullopt};
}
Sample missing(std::string id, Provenance provenance, Validity state) {
    return observation(std::move(id), provenance, state);
}

struct Entries { Validity state; std::vector<fs::path> paths; };
Entries paths_in(const fs::path& root, const std::string& prefix, std::size_t max_count) {
    std::error_code ec;
    fs::directory_iterator it(root, ec), end;
    if (ec) return {read_failure(ec.value()), {}};
    std::vector<fs::path> found;
    std::size_t scanned = 0;
    for (; it != end; it.increment(ec)) {
        if (ec) return {read_failure(ec.value()), {}};
        if (++scanned > 256) return {Validity::Invalid, {}};
        if (it->path().filename().string().rfind(prefix, 0) == 0) {
            // Loopback is deliberately excluded from network interface data.
            if (prefix.empty() && it->path().filename() == "lo") continue;
            if (found.size() >= max_count) return {Validity::Invalid, {}};
            found.push_back(it->path());
        }
    }
    if (ec) return {read_failure(ec.value()), {}};
    std::sort(found.begin(), found.end());
    return {Validity::Valid, std::move(found)};
}

Text sensor(const fs::path& root, const std::string& prefix, const std::string& name_file,
            const std::set<std::string>& names, const std::string& value_file) {
    auto list = paths_in(root, prefix, 64);
    if (list.state != Validity::Valid) return {list.state, {}};
    auto uncertain = Validity::Unavailable;
    for (const auto& dir : list.paths) {
        const auto name = text_file(dir / name_file, 128);
        if (name.state != Validity::Valid) { uncertain = Validity::Unknown; continue; }
        if (names.count(name.value)) return text_file(dir / value_file, 128);
    }
    return {uncertain, {}};
}

Sample model(const fs::path& proc) {
    auto raw = text_file(proc / "device-tree/model", 256);
    return observation("system.identity.model", Provenance::Reported, raw.state,
                       raw.state == Validity::Valid ? Value{std::move(raw.value)} : Value{});
}

Sample uptime(const fs::path& proc) {
    auto raw = text_file(proc / "uptime", 256);
    if (raw.state != Validity::Valid) return missing("system.uptime", Provenance::Reported, raw.state);
    auto stream = input(raw.value);
    std::string token;
    stream >> token;
    auto value = nonnegative_real(token);
    return value ? observation("system.uptime", Provenance::Reported, Validity::Valid, Value{*value})
                 : missing("system.uptime", Provenance::Reported, Validity::Invalid);
}

Sample load_average(const fs::path& proc) {
    auto raw = text_file(proc / "loadavg", 256);
    if (raw.state != Validity::Valid)
        return missing("system.cpu.load_average", Provenance::Reported, raw.state);
    auto stream = input(raw.value);
    Value::Object result;
    for (const auto* key : {"1m", "5m", "15m"}) {
        std::string token;
        stream >> token;
        const auto value = nonnegative_real(token);
        if (!value) return missing("system.cpu.load_average", Provenance::Reported, Validity::Invalid);
        result.emplace(key, Value{*value});
    }
    return observation("system.cpu.load_average", Provenance::Reported, Validity::Valid,
                       Value{std::move(result)});
}

Sample temperature(const fs::path& sys) {
    const auto raw = sensor(sys / "class/thermal", "thermal_zone", "type",
                            {"cpu-thermal","cpu_thermal","x86_pkg_temp"}, "temp");
    if (raw.state != Validity::Valid)
        return missing("system.cpu.temperature", Provenance::Measured, raw.state);
    const auto value = parse<std::int64_t>(raw.value);
    // Negative Celsius is physically possible; reject below absolute zero,
    // but do not infer thermal protection thresholds from this observation.
    if (!value || *value < -273150)
        return missing("system.cpu.temperature", Provenance::Measured, Validity::Invalid);
    return observation("system.cpu.temperature", Provenance::Measured, Validity::Valid,
                       Value{static_cast<double>(*value) / 1000.0});
}

Sample fan(const fs::path& sys) {
    const auto raw = sensor(sys / "class/hwmon", "hwmon", "name",
                            {"pwmfan","rpi_fan","pwm_fan"}, "fan1_input");
    if (raw.state != Validity::Valid)
        return missing("system.cooling.fan_speed", Provenance::Measured, raw.state);
    const auto value = parse<std::uint64_t>(raw.value);
    if (!value || *value > sdh::max_safe_integer)
        return missing("system.cooling.fan_speed", Provenance::Measured, Validity::Invalid);
    return observation("system.cooling.fan_speed", Provenance::Measured, Validity::Valid,
                       Value{static_cast<std::int64_t>(*value)});
}

std::vector<Sample> memory(const fs::path& proc) {
    const std::array<const char*,4> ids = {"system.memory.total", "system.memory.available",
                                         "system.memory.swap.total", "system.memory.swap.free"};
    const std::array<const char*,4> keys = {"MemTotal:", "MemAvailable:", "SwapTotal:", "SwapFree:"};
    auto raw = text_file(proc / "meminfo");
    std::array<Validity,4> states;
    states.fill(raw.state == Validity::Valid ? Validity::Unavailable : raw.state);
    std::array<std::uint64_t,4> amounts{};
    std::array<bool,4> seen{};
    if (raw.state == Validity::Valid) {
        auto stream = input(raw.value);
        std::string line;
        while (std::getline(stream, line)) {
            auto row = input(line);
            std::string key, token, unit, extra;
            row >> key;
            auto at = std::find(keys.begin(), keys.end(), key);
            if (at == keys.end()) continue;
            auto i = static_cast<std::size_t>(at - keys.begin());
            row >> token >> unit;
            const auto value = parse<std::uint64_t>(token);
            if (seen[i] || !value || unit != "kB" || (row >> extra) ||
                *value > sdh::max_safe_integer / 1024) states[i] = Validity::Invalid;
            else { amounts[i] = *value * 1024; states[i] = Validity::Valid; }
            seen[i] = true;
        }
    }
    for (const auto i : {1U,3U})
        if (states[i] == Validity::Valid && states[i-1] == Validity::Valid &&
            amounts[i] > amounts[i-1]) states[i] = Validity::Invalid;
    std::vector<Sample> result;
    for (std::size_t i = 0; i < ids.size(); ++i)
        result.push_back(observation(ids[i], Provenance::Reported, states[i],
            states[i] == Validity::Valid ? Value{static_cast<std::int64_t>(amounts[i])} : Value{}));
    return result;
}

bool cpu_name(const std::string& key) {
    return key == "cpu" || (key.size() > 3 && key.rfind("cpu", 0) == 0 &&
           std::all_of(key.begin() + 3, key.end(), [](unsigned char c) { return c >= '0' && c <= '9'; }));
}
} // namespace

Groups groups(const sdh::Registry& registry) {
    Groups result{{
        {Group::Computing,"system.computing","system.monitor.computing",
         {"system.identity.model","system.uptime","system.cpu.utilization","system.cpu.cores",
          "system.cpu.temperature","system.cpu.load_average","system.cooling.fan_speed",
          "system.memory.total","system.memory.available","system.memory.swap.total","system.memory.swap.free"},0},
        {Group::Storage,"system.computing","system.monitor.storage",
         {"system.storage.total","system.storage.free","system.storage.used"},0},
        {Group::Network,"network.os","system.monitor.network",{"network.interfaces"},0}
    }};
    std::set<std::string> bound;
    for (auto& group : result) {
        for (const auto& id : group.ids) {
            const auto& def = registry.at(id);
            if (def.owner != group.owner || def.update_policy != sdh::UpdatePolicy::Periodic ||
                !def.update_interval_ms || !*def.update_interval_ms ||
                *def.update_interval_ms > 60000 || !def.freshness_limit_ms ||
                *def.freshness_limit_ms < *def.update_interval_ms ||
                (group.interval_ms && group.interval_ms != *def.update_interval_ms) ||
                !bound.insert(id).second) throw Error("MONITOR_REGISTRY_MISMATCH");
            group.interval_ms = *def.update_interval_ms;
        }
    }
    return result;
}

std::vector<sdh::Binding> bindings(const Groups& specs, const Generations& generations) {
    std::vector<sdh::Binding> result;
    for (std::size_t i = 0; i < specs.size(); ++i)
        result.push_back({specs[i].owner, specs[i].producer, generations[i], sdh::Source::Live, specs[i].ids});
    return result;
}

Monitor::Monitor(const sdh::Registry& registry, Paths paths)
    : registry_(registry), paths_(std::move(paths)), groups_(groups(registry)) {}

std::vector<Sample> Monitor::cpu() {
    auto raw = text_file(paths_.proc / "stat");
    const auto both_missing = [](Validity state) {
        return std::vector<Sample>{missing("system.cpu.utilization",Provenance::Calculated,state),
                                   missing("system.cpu.cores",Provenance::Calculated,state)};
    };
    if (raw.state != Validity::Valid) { previous_cpu_.reset(); return both_missing(raw.state); }
    Counters current;
    bool malformed = false;
    auto stream = input(raw.value);
    std::string line;
    while (std::getline(stream, line)) {
        auto row = input(line);
        std::string key, token;
        row >> key;
        if (!cpu_name(key)) continue;
        Counter c{};
        unsigned i = 0;
        // First eight counters only: guest and guest_nice are already included in user/nice.
        for (; i < 8 && row >> token; ++i) {
            const auto value = parse<std::uint64_t>(token);
            if (!value || *value > std::numeric_limits<std::uint64_t>::max() - c.total) {
                malformed = true; break;
            }
            c.total += *value;
            if (i == 3 || i == 4) c.idle += *value;
        }
        if (i < 5 || malformed || current.size() >= max_cpu_rows ||
            !current.emplace(key, c).second) { malformed = true; break; }
    }
    if (malformed || !current.count("cpu")) { previous_cpu_.reset(); return both_missing(Validity::Invalid); }
    auto before = std::move(previous_cpu_);
    previous_cpu_ = current;
    if (!before) return both_missing(Validity::Unknown);
    // A counter reset invalidates the whole baseline.
    for (const auto& [key, c] : current) {
        auto old = before->find(key);
        if (old != before->end() && (c.total < old->second.total || c.idle < old->second.idle))
            return both_missing(Validity::Unknown);
    }
    Value aggregate;
    Value::Object cores;
    bool core_valid = false;
    for (const auto& [key,c] : current) {
        Value value;
        const auto old = before->find(key);
        if (old != before->end()) {
            const auto total = c.total - old->second.total;
            const auto idle = c.idle - old->second.idle;
            if (idle > total) { previous_cpu_.reset(); return both_missing(Validity::Invalid); }
            if (total) value = Value{100.0 * static_cast<double>(total - idle) / static_cast<double>(total)};
        }
        if (key == "cpu") aggregate = value;
        else { core_valid |= !value.absent(); cores.emplace(key,std::move(value)); }
    }
    const auto aggregate_state = aggregate.absent() ? Validity::Unknown : Validity::Valid;
    return {observation("system.cpu.utilization",Provenance::Calculated,aggregate_state,std::move(aggregate)),
            observation("system.cpu.cores",Provenance::Calculated,core_valid ? Validity::Valid : Validity::Unknown,
                        core_valid ? Value{std::move(cores)} : Value{})};
}

std::vector<Sample> Monitor::computing() {
    std::vector<Sample> result{model(paths_.proc),uptime(paths_.proc)};
    auto utilization = cpu();
    result.insert(result.end(), std::make_move_iterator(utilization.begin()), std::make_move_iterator(utilization.end()));
    result.push_back(temperature(paths_.sys));
    result.push_back(load_average(paths_.proc));
    result.push_back(fan(paths_.sys));
    auto mem = memory(paths_.proc);
    result.insert(result.end(), std::make_move_iterator(mem.begin()), std::make_move_iterator(mem.end()));
    return result;
}

std::vector<Sample> Monitor::storage() const {
    struct statvfs stats{};
    Validity state = Validity::Valid;
    if (::statvfs(paths_.root_storage.c_str(), &stats) != 0) state = read_failure(errno);
    else if (!stats.f_frsize || stats.f_bfree > stats.f_blocks || stats.f_bavail > stats.f_bfree ||
             stats.f_blocks > sdh::max_safe_integer / stats.f_frsize) state = Validity::Invalid;
    std::vector<Sample> result;
    const auto make = [&](const char* id, std::uint64_t blocks) {
        return observation(id, Provenance::Reported, state, state == Validity::Valid
                           ? Value{static_cast<std::int64_t>(blocks * stats.f_frsize)} : Value{});
    };
    result.push_back(make("system.storage.total", stats.f_blocks));
    result.push_back(make("system.storage.free", stats.f_bavail));
    result.push_back(make("system.storage.used", state == Validity::Valid ? stats.f_blocks-stats.f_bfree : 0));
    return result;
}

std::vector<Sample> Monitor::network() const {
    const auto list = paths_in(paths_.sys / "class/net", "", max_interfaces);
    const auto unavailable = [](Validity state) {
        return std::vector<Sample>{missing("network.interfaces", Provenance::Reported, state)};
    };
    if (list.state != Validity::Valid) return unavailable(list.state);
    Fd fd(::socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC, 0));
    if (fd.value < 0) return unavailable(Validity::Unknown);
    Value::Array interfaces;
    for (const auto& path : list.paths) {
        const auto name = path.filename().string();
        if (name.empty() || name.size() >= IFNAMSIZ) return unavailable(Validity::Invalid);
        const auto state = text_file(path / "operstate", 32);
        std::error_code ec;
        const bool wireless_dir = fs::is_directory(path / "wireless", ec);
        if (ec && ec != std::errc::no_such_file_or_directory && ec != std::errc::not_a_directory)
            return unavailable(Validity::Unknown);
        ec.clear();
        const bool phy = fs::exists(path / "phy80211", ec);
        if (ec && ec != std::errc::no_such_file_or_directory && ec != std::errc::not_a_directory)
            return unavailable(Validity::Unknown);
        ifreq req{};
        std::memcpy(req.ifr_name, name.c_str(), name.size()+1);
        Value ipv4;
        if (::ioctl(fd.value, SIOCGIFADDR, &req) == 0 && req.ifr_addr.sa_family == AF_INET) {
            char buffer[INET_ADDRSTRLEN]{};
            sockaddr_in address{};
            static_assert(sizeof(address) <= sizeof(req.ifr_addr), "IPv4 sockaddr");
            std::memcpy(&address, &req.ifr_addr, sizeof(address));
            if (::inet_ntop(AF_INET, &address.sin_addr, buffer, sizeof(buffer))) ipv4 = Value{std::string(buffer)};
        }
        interfaces.push_back(Value{Value::Object{
            {"name",Value{name}}, {"state",state.state == Validity::Valid ? Value{state.value} : Value{}},
            {"ipv4",std::move(ipv4)}, {"wireless",Value{wireless_dir || phy}}}});
    }
    return {observation("network.interfaces", Provenance::Reported, Validity::Valid,
                        Value{Value::Object{{"interfaces",Value{std::move(interfaces)}}}})};
}

std::vector<Sample> Monitor::collect(Group kind) {
    auto found = std::find_if(groups_.begin(),groups_.end(),[&](const GroupSpec& g){return g.kind == kind;});
    if (found == groups_.end()) throw Error("UNKNOWN_MONITOR_GROUP");
    auto result = kind == Group::Computing ? computing() : kind == Group::Storage ? storage() : network();
    if (result.size() != found->ids.size()) throw Error("INCOMPLETE_MONITOR_GROUP");
    for (std::size_t i = 0; i < result.size(); ++i) {
        auto& sample = result[i];
        if (sample.id != found->ids[i]) throw Error("MONITOR_GROUP_MISMATCH");
        try { registry_.validate(sample.id,sample.value); }
        catch (const Error&) { sample.value = {}; sample.validity = Validity::Invalid; }
    }
    return result;
}

std::uint64_t next_due(std::uint64_t due, std::uint64_t now, std::uint64_t interval_ns) {
    if (!interval_ns || now < due) throw Error("INVALID_SCHEDULE");
    // Difference is bounded by the current monotonic time. Saturation is an
    // explicit error, never a wrap-around immediately-due busy loop.
    const auto remainder = (now-due) % interval_ns;
    const auto delay = interval_ns-remainder;
    if (now > std::numeric_limits<std::uint64_t>::max()-delay) throw Error("SCHEDULE_OVERFLOW");
    return now+delay;
}

} // namespace yorik::system_monitor

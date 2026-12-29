#include "monitor.hpp"

#include <cmath>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <limits>
#include <set>
#include <sys/statvfs.h>

namespace {
namespace sm = yorik::system_monitor;
namespace sdh = yorik::sdh;
namespace fs = std::filesystem;
using sdh::Sample;
using sdh::Value;
using sdh::Validity;
using sdh::Provenance;

void check(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

struct Fixture {
    fs::path root;
    sm::Paths paths;
    Fixture() {
        auto base = (fs::temp_directory_path() / "system-monitor-test-XXXXXX").string();
        if (!::mkdtemp(base.data())) throw std::runtime_error("mkdtemp failed");
        root = base;
        paths = {root/"proc",root/"sys",root};
    }
    ~Fixture() { std::error_code ec; fs::remove_all(root,ec); }
    Fixture(const Fixture&) = delete;
    void put(const fs::path& path, const std::string& value) {
        fs::create_directories(path.parent_path());
        std::ofstream out(path,std::ios::binary);
        out << value;
        if (!out) throw std::runtime_error("fixture write failed");
    }
    void initial() {
        put(paths.proc/"device-tree/model",std::string("Raspberry Pi fixture")+'\0');
        put(paths.proc/"uptime","123.5 44.12\n");
        put(paths.proc/"stat","cpu 40 0 20 40 0 0 0 0 100 100\ncpu0 40 0 20 40 0 0 0 0\nintr 12\n");
        put(paths.proc/"loadavg","0.20 0.30 0.40 1/100 10\n");
        put(paths.proc/"meminfo","MemTotal: 1000 kB\nMemAvailable: 600 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n");
        put(paths.sys/"class/thermal/thermal_zone0/type","cpu-thermal\n");
        put(paths.sys/"class/thermal/thermal_zone0/temp","45200\n");
        put(paths.sys/"class/hwmon/hwmon0/name","pwmfan\n");
        put(paths.sys/"class/hwmon/hwmon0/fan1_input","0\n");
    }
};

const Sample& at(const std::vector<Sample>& group, const std::string& id) {
    for (const auto& value : group) if (value.id == id) return value;
    throw std::runtime_error("missing observation "+id);
}
void missing(const Sample& item, Validity state) {
    check(item.validity == state && item.value.absent(), "wrong absence semantics");
}
template<class T> const T& value(const Sample& item) {
    check(item.validity == Validity::Valid,"expected valid observation");
    return std::get<T>(item.value.data);
}
void complete(const std::vector<Sample>& samples, const sm::GroupSpec& spec) {
    check(samples.size() == spec.ids.size(),"group length");
    for (std::size_t i=0;i<samples.size();++i) {
        const auto& s = samples[i];
        check(s.id==spec.ids[i] && s.provenance && *s.provenance!=Provenance::Fixture
              && !s.measurement_utc_ns && !s.measurement_age_at_receipt_ms,"group order/provenance/age");
        check((s.validity==Validity::Valid) != s.value.absent(),"validity/value mismatch");
    }
}

void registry_groups() {
    const sdh::Registry reg;
    auto specs=sm::groups(reg);
    check(reg.revision()==11 && reg.entries().size()==70,"registry revision");
    check(specs[0].ids.size()==11 && specs[1].ids.size()==3 && specs[2].ids.size()==1 && specs[3].ids.size()==1,"group sizes");
    check(specs[0].interval_ms==1000 && specs[1].interval_ms==5000 && specs[2].interval_ms==1000 && specs[3].interval_ms==1000,"group cadence");
    std::set<std::string> ids;
    for (const auto& group:specs) for (const auto& id:group.ids)
        check(reg.at(id).owner==group.owner && ids.insert(id).second,"binding owner or duplicate");
    check(ids.size()==16 && ids.count("network.profile") && !ids.count("network.wifi.rssi"),"unexpected owner");
    auto bs=sm::bindings(specs,{"g1","g2","g3","g4"});
    for (std::size_t i=0;i<bs.size();++i)
        check(bs[i].ids==specs[i].ids && bs[i].source==sdh::Source::Live &&
              bs[i].owner==specs[i].owner && bs[i].generation=="g"+std::to_string(i+1),"binding");
}

void computing_values() {
    const sdh::Registry reg;
    Fixture f; f.initial();
    sm::Monitor monitor(reg,f.paths);
    auto first=monitor.collect(sm::Group::Computing);
    complete(first,sm::groups(reg)[0]);
    missing(at(first,"system.cpu.utilization"),Validity::Unknown);
    missing(at(first,"system.cpu.cores"),Validity::Unknown);
    check(value<std::string>(at(first,"system.identity.model"))=="Raspberry Pi fixture","model terminator");
    check(value<double>(at(first,"system.uptime"))==123.5,"uptime");
    check(value<double>(at(first,"system.cpu.temperature"))==45.2 &&
          at(first,"system.cpu.temperature").provenance==Provenance::Measured,"thermal");
    check(value<std::int64_t>(at(first,"system.cooling.fan_speed"))==0,"fan zero");
    check(value<std::int64_t>(at(first,"system.memory.total"))==1024000 &&
          value<std::int64_t>(at(first,"system.memory.available"))==614400 &&
          value<std::int64_t>(at(first,"system.memory.swap.total"))==0,"memory bytes");
    const auto load=value<Value::Object>(at(first,"system.cpu.load_average"));
    check(load.size()==3 && std::get<double>(load.at("5m").data)==0.3,"load average");
    f.put(f.paths.proc/"stat","cpu 100 0 35 65 0 0 0 0 999 999\ncpu0 100 0 35 65 0 0 0 0\ncpu1 10 0 0 20 0 0 0 0\n");
    auto second=monitor.collect(sm::Group::Computing);
    check(value<double>(at(second,"system.cpu.utilization"))==75.0 &&
          at(second,"system.cpu.utilization").provenance==Provenance::Calculated,"CPU delta/guest exclusion");
    const auto cores=value<Value::Object>(at(second,"system.cpu.cores"));
    check(std::get<double>(cores.at("cpu0").data)==75.0 && cores.at("cpu1").absent(),"new core absent");
}

void cpu_faults() {
    const sdh::Registry reg;
    Fixture f; f.initial();
    sm::Monitor monitor(reg,f.paths);
    const auto sample=[&](const std::string& row){
        f.put(f.paths.proc/"stat",row);
        return at(monitor.collect(sm::Group::Computing),"system.cpu.utilization");
    };
    missing(sample("cpu 40 0 20 40 0\ncpu0 40 0 20 40 0"),Validity::Unknown);
    check(value<double>(sample("cpu 100 0 35 65 0\ncpu0 100 0 35 65 0"))==75.0,"valid delta");
    missing(sample("cpu 4 0 2 4 0\ncpu0 4 0 2 4 0"),Validity::Unknown); // reset
    check(value<double>(sample("cpu 6 0 2 6 0\ncpu0 6 0 2 6 0"))==50.0,"reset baseline");
    missing(sample("cpu 6 0 2 6 0\ncpu0 6 0 2 6 0"),Validity::Unknown); // zero elapsed ticks
    missing(sample("cpu 1 0 0 14 0\ncpu0 1 0 0 14 0"),Validity::Invalid); // idle delta > total
    missing(sample("cpu 4 0 2 20 0\ncpu0 4 0 2 20 0"),Validity::Unknown); // reset after invalid
    missing(sample("cpu 1 0 2 3 0\ncpu 1 0 2 3 0"),Validity::Invalid);
    missing(sample("cpu 18446744073709551615 1 0 0 0"),Validity::Invalid); // overflow
    fs::remove(f.paths.proc/"stat");
    missing(at(monitor.collect(sm::Group::Computing),"system.cpu.utilization"),Validity::Unavailable);
    missing(sample("cpu 1 0 2 3 0\ncpu0 1 0 2 3 0"),Validity::Unknown);
}

void absent_and_invalid() {
    const sdh::Registry reg;
    Fixture f; f.initial();
    sm::Monitor monitor(reg,f.paths);
    fs::remove(f.paths.sys/"class/hwmon/hwmon0/fan1_input");
    f.put(f.paths.sys/"class/thermal/thermal_zone0/temp","not a number");
    f.put(f.paths.proc/"meminfo","MemTotal: 10 kB\nMemAvailable: 20 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\nSwapFree: 0 kB");
    f.put(f.paths.proc/"loadavg","0.1 NaN 0.3");
    f.put(f.paths.proc/"uptime","-1 0");
    f.put(f.paths.proc/"device-tree/model",std::string(257,'x'));
    auto s=monitor.collect(sm::Group::Computing);
    missing(at(s,"system.cooling.fan_speed"),Validity::Unavailable);
    missing(at(s,"system.cpu.temperature"),Validity::Invalid);
    missing(at(s,"system.memory.available"),Validity::Invalid);
    missing(at(s,"system.memory.swap.free"),Validity::Invalid);
    missing(at(s,"system.cpu.load_average"),Validity::Invalid);
    missing(at(s,"system.uptime"),Validity::Invalid);
    missing(at(s,"system.identity.model"),Validity::Invalid);
    check(value<std::int64_t>(at(s,"system.memory.swap.total"))==0,"known zero remains valid");
    f.put(f.paths.proc/"device-tree/model",std::string(1,static_cast<char>(0xff)));
    f.put(f.paths.sys/"class/thermal/thermal_zone0/temp","-5000");
    f.put(f.paths.sys/"class/hwmon/hwmon0/fan1_input","12.5");
    s=monitor.collect(sm::Group::Computing);
    missing(at(s,"system.identity.model"),Validity::Invalid);
    check(value<double>(at(s,"system.cpu.temperature"))==-5.0,"negative Celsius");
    missing(at(s,"system.cooling.fan_speed"),Validity::Invalid);
}

void storage_observations() {
    const sdh::Registry reg;
    Fixture f;
    sm::Monitor monitor(reg,f.paths);
    const auto s=monitor.collect(sm::Group::Storage);
    complete(s,sm::groups(reg)[1]);
    struct statvfs stats{};
    check(::statvfs(f.root.c_str(),&stats)==0,"test filesystem");
    const auto total=value<std::int64_t>(at(s,"system.storage.total"));
    const auto free=value<std::int64_t>(at(s,"system.storage.free"));
    const auto used=value<std::int64_t>(at(s,"system.storage.used"));
    check(static_cast<std::uint64_t>(total)==stats.f_blocks*stats.f_frsize && free>=0 &&
          used>=0 && free<=total && used<=total-free,"root capacity semantics");
    auto bad=f.paths; bad.root_storage=f.root/"absent";
    sm::Monitor unavailable(reg,bad);
    for (const auto& r:unavailable.collect(sm::Group::Storage)) missing(r,Validity::Unavailable);
}

void interface_observations() {
    const sdh::Registry reg;
    Fixture f;
    f.put(f.paths.sys/"class/net/lo/operstate","unknown");
    f.put(f.paths.sys/"class/net/eth-fixture/operstate","down");
    f.put(f.paths.sys/"class/net/wlan-fixture/operstate","up");
    fs::create_directories(f.paths.sys/"class/net/wlan-fixture/wireless");
    sm::Monitor monitor(reg,f.paths);
    auto s=monitor.collect(sm::Group::Network);
    complete(s,sm::groups(reg)[2]);
    const auto& result=value<Value::Object>(s.front());
    const auto& interfaces=std::get<Value::Array>(result.at("interfaces").data);
    check(interfaces.size()==2,"loopback exclusion");
    const auto& a=std::get<Value::Object>(interfaces[0].data);
    const auto& b=std::get<Value::Object>(interfaces[1].data);
    check(a.size()==4 && b.size()==4 && std::get<std::string>(a.at("name").data)=="eth-fixture" &&
          std::get<std::string>(a.at("state").data)=="down" && !std::get<bool>(a.at("wireless").data) &&
          std::get<bool>(b.at("wireless").data),"interface schema");
    for (int i=0;i<32;++i) fs::create_directories(f.paths.sys/"class/net"/("f"+std::to_string(i)));
    missing(monitor.collect(sm::Group::Network).front(),Validity::Invalid);
    fs::remove_all(f.paths.sys/"class/net");
    missing(monitor.collect(sm::Group::Network).front(),Validity::Unavailable);
}

void schedule_no_backlog() {
    check(sm::next_due(100,100,10)==110 && sm::next_due(100,109,10)==110 &&
          sm::next_due(100,110,10)==120 && sm::next_due(100,159,10)==160,"deadline skip");
    bool rejected=false;
    try { sm::next_due(0,std::numeric_limits<std::uint64_t>::max(),1); }
    catch (const sdh::Error&) { rejected=true; }
    check(rejected,"schedule overflow");
    rejected=false;
    try { sm::next_due(100,99,10); } catch(const sdh::Error&) { rejected=true; }
    check(rejected,"clock regression");
}
} // namespace

int main() {
    const std::pair<const char*,void(*)()> tests[]={
        {"REGISTRY_GROUP_CONTRACT",registry_groups},{"COMPUTING_VALUES_BASELINE",computing_values},
        {"CPU_RESET_INVALID",cpu_faults},{"SOURCE_ABSENT_INVALID_ZERO",absent_and_invalid},
        {"STORAGE_CAPACITY",storage_observations},{"NETWORK_INTERFACE_SHAPE",interface_observations},
        {"SCHEDULE_NO_BACKLOG",schedule_no_backlog}};
    try {
        for (const auto& [name,fn]:tests) { fn(); std::cout << name << " PASS\n"; }
        std::cout << "SYSTEM_MONITOR_CORE_PASS (7/7)\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "SYSTEM_MONITOR_TEST_FAILED: " << e.what() << '\n';
        return 1;
    }
}

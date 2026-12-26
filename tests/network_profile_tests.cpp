#include "network_profile.hpp"

#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <sys/stat.h>
#include <unistd.h>

namespace {
namespace sm = yorik::system_monitor;
using yorik::sdh::Sample;
using yorik::sdh::Validity;
using yorik::sdh::Value;
namespace fs = std::filesystem;
constexpr char boot[] = "9e7b2bcd-5c28-4094-aa4d-bb9e7fa636ed";

void check(bool condition, const char* message) {
    if (!condition) throw std::runtime_error(message);
}
struct Fixture {
    fs::path directory;
    fs::path path;
    Fixture() {
        auto base = (fs::temp_directory_path()/"yorik-profile-test-XXXXXX").string();
        if (!::mkdtemp(base.data())) throw std::runtime_error("mkdtemp failed");
        directory=base;
        path=directory/"status.json";
    }
    ~Fixture() { std::error_code ignored; fs::remove_all(directory,ignored); }
    void write(const std::string& value) {
        const auto candidate=directory/"next.json";
        { std::ofstream out(candidate); out<<value; check(bool(out),"fixture write failed"); }
        fs::permissions(candidate,fs::perms::owner_read|fs::perms::owner_write);
        fs::rename(candidate,path);
    }
    Sample read(double now=1000) const {
        return sm::read_network_profile(path,::getuid(),boot,now);
    }
};

std::string status(std::string active="\"development\"", std::string confirmed="\"development\"",
                   std::string recovery="null", std::string phase="", double deadline=1100) {
    const auto pending=phase.empty()?std::string("null"):
        "{\"id\":\"12345678-1234-1234-1234-123456789abc\",\"target\":\"standalone\",\"phase\":\""+
            phase+"\",\"deadline\":"+std::to_string(deadline)+",\"boot\":\""+boot+"\"}";
    const auto endpoint=active=="null"?"null":active=="\"development\""?
        "\"https://192.168.178.88:8000\"":"\"https://192.168.10.1:8000\"";
    return std::string("{\"boot_id\":\"")+boot+
        "\",\"profiles\":{\"development\":true,\"standalone\":true,\"office\":false},"+
        "\"origins\":{\"development\":\"https://192.168.178.88:8000\",\"standalone\":\"https://192.168.10.1:8000\"},"+
        "\"current\":"+active+",\"confirmed\":"+confirmed+",\"recovery\":"+recovery+
        ",\"origin\":"+endpoint+",\"pending\":"+pending+"}";
}
const Value::Object& verified(const Sample& s) {
    check(s.id=="network.profile" && s.validity==Validity::Valid &&
          s.provenance==yorik::sdh::Provenance::Reported &&
          !s.measurement_utc_ns && !s.measurement_age_at_receipt_ms,"invalid sample");
    const auto& fields=std::get<Value::Object>(s.value.data);
    check(fields.size()==4 && fields.count("active") && fields.count("confirmed") &&
          fields.count("phase") && fields.count("status_revision"),"unexpected public fields");
    return fields;
}
std::string get(const Sample& s, const std::string& key) {
    return std::get<std::string>(verified(s).at(key).data);
}

void cases() {
    Fixture f;
    check(f.read().validity==Validity::Unavailable,"missing view");
    f.write(status());
    auto stable=f.read();
    check(get(stable,"phase")=="STABLE" && get(stable,"active")=="development","stable view");
    const auto version=get(stable,"status_revision");
    check(get(f.read(),"status_revision")==version,"unchanged root file version");
    f.write(status());
    check(get(f.read(),"status_revision")!=version,"replacement version");
    f.write(status("\"standalone\"","\"development\"","null","awaiting_confirmation"));
    check(get(f.read(),"phase")=="PENDING" && get(f.read(),"active")=="standalone","pending");
    auto expired=f.read(1100);
    check(get(expired,"phase")=="TRANSITION" && verified(expired).at("active").absent(),"expired pending");
    for (const auto* phase : {"switching","rollback_requested","rolling_back","rollback_failed"}) {
        f.write(status("null","\"development\"","null",phase));
        auto transition=f.read();
        check(get(transition,"phase")=="TRANSITION" && verified(transition).at("active").absent(),
              "must not fabricate transition profile");
    }
    f.write(status("\"standalone\"","\"development\"","\"standalone\""));
    check(get(f.read(),"phase")=="RECOVERY","recovery");
    f.write(status("\"standalone\"","\"standalone\""));
    check(get(f.read(),"phase")=="STABLE","confirmed target");
    f.write(status("\"development\"","\"development\"","null","switching"));
    check(f.read().validity==Validity::Invalid,"false current during switch");
    f.write(status("null","null"));
    check(f.read().validity==Validity::Unknown,"unverified stable identity");
    auto malformed=status();
    const std::string endpoint="https://192.168.178.88:8000";
    malformed.replace(malformed.find(endpoint),endpoint.size(),"https://192.168.178.99:8000");
    f.write(malformed);
    check(f.read().validity==Validity::Invalid,"current endpoint mismatch");
    f.write(status("\"standalone\"","\"development\"","null","awaiting_confirmation",-1));
    check(f.read().validity==Validity::Invalid,"negative deadline");
    f.write(status());
    check(sm::read_network_profile(f.path,::getuid(),"11111111-1111-1111-1111-111111111111",1000).
          validity==Validity::Invalid,"wrong boot");
    check(sm::read_network_profile(f.path,::getuid()+1,boot,1000).validity==Validity::Invalid,"wrong owner");
    fs::permissions(f.path,fs::perms::group_write,fs::perm_options::add);
    check(f.read().validity==Validity::Invalid,"writable source");
    fs::permissions(f.directory,fs::perms::others_write,fs::perm_options::add);
    check(f.read().validity==Validity::Invalid,"writable directory");
    fs::permissions(f.directory,fs::perms::others_write,fs::perm_options::remove);
    fs::remove(f.path);
    fs::create_symlink("/proc/sys/kernel/random/boot_id",f.path);
    check(f.read().validity==Validity::Invalid,"symlink source");
    fs::remove(f.path);
    f.write(std::string(8193,'x'));
    check(f.read().validity==Validity::Invalid,"oversized status");
    f.write("{bad");
    check(f.read().validity==Validity::Invalid,"malformed status");
    std::cout<<"NETWORK_PROFILE_SOURCE_AND_TRANSITIONS_PASS\n";
}
} // namespace

int main(int argc, char** argv) {
    try {
        if (argc==1) cases();
        else if (argc==5 && std::string(argv[1])=="--fixture") {
            // This executable is test-only; the production adapter has a fixed
            // root path and UID. Output only the public revision for parity.
            const auto view=sm::read_network_profile(argv[2],::getuid(),argv[3],std::stod(argv[4]));
            std::cout<<get(view,"status_revision")<<'\n';
        } else if (argc==2 && std::string(argv[1])=="--live") {
            const auto view=sm::read_network_profile();
            std::cout<<get(view,"status_revision")<<'\n';
        } else return 2;
        return 0;
    } catch (const std::exception& e) {
        std::cerr<<"NETWORK_PROFILE_TEST_FAILED: "<<e.what()<<'\n';
        return 1;
    }
}

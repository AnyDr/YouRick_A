#include "network_profile.hpp"

#include <google/protobuf/struct.pb.h>
#include <google/protobuf/util/json_util.h>

#include <arpa/inet.h>
#include <cerrno>
#include <cmath>
#include <fcntl.h>
#include <fstream>
#include <limits>
#include <locale>
#include <sstream>
#include <utility>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

namespace yorik::system_monitor {
namespace {
namespace pb = google::protobuf;
using sdh::Sample;
using sdh::Value;
using sdh::Validity;

constexpr std::size_t status_limit = 8192;
constexpr char status_path[] = "/run/yorik-network-ui/status.json";
constexpr char data_id[] = "network.profile";
const std::string profiles[] = {"development", "standalone", "office"};

struct Fd {
    explicit Fd(int value) : fd(value) {}
    ~Fd() { if (fd >= 0) ::close(fd); }
    Fd(const Fd&) = delete;
    Fd& operator=(const Fd&) = delete;
    int fd;
};

Sample sample(Validity validity, Value value = {}) {
    return {data_id, std::move(value), validity, sdh::Provenance::Reported,
            std::nullopt, std::nullopt};
}

bool trusted(const struct stat& st, uid_t owner, bool directory) {
    return (directory ? S_ISDIR(st.st_mode) : S_ISREG(st.st_mode)) &&
           st.st_uid == owner && !(st.st_mode & (S_IWGRP | S_IWOTH));
}

std::uint64_t time_ns(const timespec& value) {
    if (value.tv_sec < 0 || value.tv_nsec < 0 || value.tv_nsec >= 1000000000 ||
        static_cast<std::uint64_t>(value.tv_sec) >
            (std::numeric_limits<std::uint64_t>::max() - value.tv_nsec) / 1000000000ULL)
        throw sdh::Error("INVALID_NETWORK_STATUS_TIME");
    return static_cast<std::uint64_t>(value.tv_sec) * 1000000000ULL + value.tv_nsec;
}

// Version of the exact opened root file (not a transaction ID or credential).
// Python's protected details reader uses the same hexadecimal representation.
// Check the open descriptor and directory entry again after the bounded read
// so concurrent atomic replacement cannot attach new details to old evidence.
std::string revision(const struct stat& st) {
    std::ostringstream out;
    out.imbue(std::locale::classic());
    out << std::hex << static_cast<std::uint64_t>(st.st_dev) << '-'
        << static_cast<std::uint64_t>(st.st_ino) << '-' << time_ns(st.st_mtim)
        << '-' << time_ns(st.st_ctim) << '-' << static_cast<std::uint64_t>(st.st_size);
    return out.str();
}

const pb::Value& field(const pb::Struct& object, const std::string& key) {
    const auto found = object.fields().find(key);
    if (found == object.fields().end()) throw sdh::Error("MISSING_NETWORK_STATUS_FIELD");
    return found->second;
}
const pb::Struct& object(const pb::Value& value) {
    if (value.kind_case() != pb::Value::kStructValue) throw sdh::Error("INVALID_NETWORK_STATUS_OBJECT");
    return value.struct_value();
}
std::string text(const pb::Value& value) {
    if (value.kind_case() != pb::Value::kStringValue) throw sdh::Error("INVALID_NETWORK_STATUS_TEXT");
    return value.string_value();
}
bool null(const pb::Value& value) { return value.kind_case() == pb::Value::kNullValue; }
bool known_profile(const std::string& value) {
    for (const auto& candidate : profiles) if (value == candidate) return true;
    return false;
}
bool uuid(const std::string& value) {
    if (value.size() != 36) return false;
    for (std::size_t i = 0; i < value.size(); ++i) {
        const auto c = value[i];
        if (i == 8 || i == 13 || i == 18 || i == 23) { if (c != '-') return false; }
        else if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return false;
    }
    return true;
}
bool origin(const std::string& value) {
    if (value.size() <= 13 || value.compare(0,8,"https://") ||
        value.compare(value.size()-5,5,":8000")) return false;
    const auto address = value.substr(8,value.size()-13);
    in_addr binary{};
    char canonical[INET_ADDRSTRLEN]{};
    return ::inet_pton(AF_INET,address.c_str(),&binary) == 1 &&
           ::inet_ntop(AF_INET,&binary,canonical,sizeof(canonical)) &&
           address == canonical;
}
std::optional<std::string> profile(const pb::Value& value, const pb::Struct& configured) {
    if (null(value)) return std::nullopt;
    const auto name = text(value);
    if (!known_profile(name) || !field(configured,name).bool_value())
        throw sdh::Error("INVALID_NETWORK_PROFILE");
    return name;
}
Value optional_value(const std::optional<std::string>& value) {
    return value ? Value{*value} : Value{};
}

Sample project(const std::string& raw, const std::string& version,
               const std::string& boot, double now) {
    pb::Struct view;
    if (!pb::util::JsonStringToMessage(raw,&view).ok() || view.fields_size()!=8 ||
        !uuid(boot) || text(field(view,"boot_id"))!=boot || !std::isfinite(now) || now<0)
        return sample(Validity::Invalid);
    const auto& configured = object(field(view,"profiles"));
    if (configured.fields_size()!=3) return sample(Validity::Invalid);
    for (const auto& name : profiles)
        if (field(configured,name).kind_case()!=pb::Value::kBoolValue)
            return sample(Validity::Invalid);
    const auto& origins = object(field(view,"origins"));
    if (origins.fields_size()>3) return sample(Validity::Invalid);
    for (const auto& entry : origins.fields())
        if (!known_profile(entry.first) || !origin(text(entry.second))) return sample(Validity::Invalid);
    auto active = profile(field(view,"current"),configured);
    const auto confirmed = profile(field(view,"confirmed"),configured);
    const auto recovery = profile(field(view,"recovery"),configured);
    const auto& endpoint = field(view,"origin");
    if (active) {
        const auto current_origin = text(endpoint);
        if (!origin(current_origin) || current_origin != text(field(origins,*active)))
            return sample(Validity::Invalid);
    } else if (!null(endpoint)) return sample(Validity::Invalid);
    const auto& pending = field(view,"pending");
    std::string phase;
    if (!null(pending)) {
        const auto& transaction = object(pending);
        const auto target = profile(field(transaction,"target"),configured);
        const auto status = text(field(transaction,"phase"));
        const auto& deadline = field(transaction,"deadline");
        if (transaction.fields_size()!=5 || !target || !uuid(text(field(transaction,"id"))) ||
            text(field(transaction,"boot"))!=boot || deadline.kind_case()!=pb::Value::kNumberValue ||
            !std::isfinite(deadline.number_value()) || deadline.number_value()<0)
            return sample(Validity::Invalid);
        if (status=="awaiting_confirmation") {
            if (active!=target) return sample(Validity::Invalid);
            if (now<deadline.number_value()) phase="PENDING";
            else { phase="TRANSITION"; active.reset(); }
        } else if (status=="switching" || status=="rollback_requested" ||
                   status=="rolling_back" || status=="rollback_failed") {
            if (active) return sample(Validity::Invalid);
            phase="TRANSITION";
        } else return sample(Validity::Invalid);
    } else if (recovery) {
        if (active!=recovery) return sample(Validity::Invalid);
        phase="RECOVERY";
    } else {
        if (!active || active!=confirmed) return sample(Validity::Unknown);
        phase="STABLE";
    }
    return sample(Validity::Valid,Value{Value::Object{
        {"active",optional_value(active)}, {"confirmed",optional_value(confirmed)},
        {"phase",Value{phase}}, {"status_revision",Value{version}}}});
}

} // namespace

Sample read_network_profile(const std::filesystem::path& path, uid_t owner,
                            const std::string& boot, double now) {
    try {
        Fd dir(::open(path.parent_path().c_str(),O_RDONLY|O_DIRECTORY|O_CLOEXEC|O_NOFOLLOW));
        if (dir.fd<0) return sample(errno==ENOENT ? Validity::Unavailable : Validity::Unknown);
        struct stat directory{};
        if (::fstat(dir.fd,&directory)<0 || !trusted(directory,owner,true))
            return sample(Validity::Invalid);
        Fd file(::openat(dir.fd,path.filename().c_str(),O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK));
        if (file.fd<0) return sample(errno==ENOENT ? Validity::Unavailable :
                                     errno==ELOOP ? Validity::Invalid : Validity::Unknown);
        struct stat before{}, after{}, entry{};
        if (::fstat(file.fd,&before)<0 || !trusted(before,owner,false) ||
            before.st_size<0 || static_cast<std::uint64_t>(before.st_size)>status_limit)
            return sample(Validity::Invalid);
        std::string raw;
        char buffer[4096];
        for (;;) {
            const auto n=::read(file.fd,buffer,sizeof(buffer));
            if (n<0) return sample(Validity::Unknown);
            if (!n) break;
            raw.append(buffer,static_cast<std::size_t>(n));
            if (raw.size()>status_limit) return sample(Validity::Invalid);
        }
        const auto version=revision(before);
        if (::fstat(file.fd,&after)<0 || ::fstatat(dir.fd,path.filename().c_str(),&entry,AT_SYMLINK_NOFOLLOW)<0 ||
            !trusted(after,owner,false) || !trusted(entry,owner,false) ||
            revision(after)!=version || revision(entry)!=version ||
            raw.size()!=static_cast<std::size_t>(before.st_size))
            return sample(Validity::Unknown);
        return project(raw,version,boot,now);
    } catch (const sdh::Error&) {
        return sample(Validity::Invalid);
    }
}

Sample read_network_profile() {
    std::ifstream input("/proc/sys/kernel/random/boot_id");
    std::string boot;
    timespec now{};
    if (!(input>>boot) || ::clock_gettime(CLOCK_MONOTONIC,&now)<0) return sample(Validity::Unknown);
    return read_network_profile(status_path,0,boot,static_cast<double>(now.tv_sec)+now.tv_nsec/1e9);
}

} // namespace yorik::system_monitor

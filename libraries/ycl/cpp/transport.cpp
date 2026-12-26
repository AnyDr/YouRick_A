#include "transport.hpp"

#include <zmq.h>
#include <sys/file.h>
#include <sys/random.h>
#include <sys/stat.h>
#include <sys/xattr.h>
#include <fcntl.h>
#include <unistd.h>
#include <time.h>

#include <cerrno>
#include <exception>
#include <thread>
#include <utility>

namespace yorik::ycl {
namespace {
constexpr int hwm = 4;
constexpr int max_extra_parts = 8;
constexpr std::uint64_t ns_per_ms = 1000000;

void validate_timeout(int ms, bool zero = false) {
    if (ms < (zero ? 0 : 1) || ms > max_timeout_ms)
        throw std::invalid_argument("invalid bounded timeout");
}

void validate_payload(const std::string& data) {
    if (data.empty() || data.size() > max_message_bytes)
        throw Error("INVALID_SIZE");
}

void validate_route(const std::string& route) {
    if (route.empty() || route.size() > 255) throw Error("INVALID_ROUTE");
}

bool owned(const struct stat& info) { return info.st_uid == ::getuid(); }

// Do not silently follow or replace filesystem socket entries.
bool inspect(const std::filesystem::path& path, struct stat& info) {
    if (::lstat(path.c_str(), &info) == 0) return true;
    if (errno == ENOENT) return false;
    throw Error("ENDPOINT_PROBE_FAILED");
}

// A root-owned, non-writable ancestor chain prevents client-side replacement
// of the server-owned leaf. No ACL extension may widen its dedicated group.
void no_acl(const std::filesystem::path& path, const char* name) {
    if (::lgetxattr(path.c_str(), name, nullptr, 0) >= 0 ||
        (errno != ENODATA && errno != ENOTSUP))
        throw Error("IPC_ACL_REFUSED");
}
void shared_node(const std::filesystem::path& path, const struct stat& info,
                 SharedAccess policy, bool directory, bool final_mode = true) {
    if (info.st_uid != policy.owner || info.st_gid != policy.group ||
        (directory ? !S_ISDIR(info.st_mode) : !S_ISSOCK(info.st_mode)) ||
        (final_mode && (info.st_mode & 07777) != (directory ? 02750 : 0660)))
        throw Error("IPC_SHARED_PERMISSIONS");
    no_acl(path, "system.posix_acl_access");
    if (directory) no_acl(path, "system.posix_acl_default");
}
void validate_path(const std::filesystem::path& path, std::optional<SharedAccess> access,
                   bool server) {
    const auto name = path.filename();
    if (!path.is_absolute() || name.empty() || name == "." || name == ".." ||
        path.native().size() > 107 || path.native().find('\0') != std::string::npos ||
        std::filesystem::canonical(path.parent_path()) != path.parent_path())
        throw std::invalid_argument("absolute canonical IPC path required");
    struct stat info{};
    if (!inspect(path.parent_path(), info)) throw Error("IPC_PARENT_MISSING");
    if (!access) {
        if (!S_ISDIR(info.st_mode) || !owned(info) || (info.st_mode & 07777) != 0700)
            throw std::invalid_argument("IPC parent must be an owner-private mode 0700 directory");
        if (inspect(path, info) && (!S_ISSOCK(info.st_mode) || !owned(info)))
            throw std::invalid_argument("existing IPC entry is not an owned socket");
        return;
    }
    if (access->owner == 0 || access->group == 0 || (server && !owned(info)) ||
        ::getuid() != ::geteuid() || ::getgid() != ::getegid())
        throw Error("IPC_SHARED_IDENTITY");
    shared_node(path.parent_path(), info, *access, true);
    for (auto ancestor = path.parent_path().parent_path(); ; ancestor = ancestor.parent_path()) {
        if (!inspect(ancestor, info) || !S_ISDIR(info.st_mode) || info.st_uid != 0 ||
            (info.st_mode & 0022)) throw Error("IPC_UNTRUSTED_ANCESTOR");
        if (ancestor == ancestor.root_path()) break;
    }
    if (inspect(path, info)) shared_node(path, info, *access, false);
    else if (!server) throw Error("IPC_SHARED_SOCKET_MISSING");
}

class NativeError : public Error {
public:
    explicit NativeError(int error) : Error("NATIVE_IO_FAILED"), number(error) {}
    int number;
};
void checked(int result) {
    if (result < 0) throw NativeError(zmq_errno());
}
template<class T>
void set_option(void* socket, int key, const T& value) {
    checked(zmq_setsockopt(socket, key, &value, sizeof(value)));
}

class Frame {
public:
    Frame() { checked(zmq_msg_init(&msg_)); }
    ~Frame() { zmq_msg_close(&msg_); }
    Frame(const Frame&) = delete;
    Frame& operator=(const Frame&) = delete;
    void read(void* socket) { checked(zmq_msg_recv(&msg_, socket, ZMQ_DONTWAIT)); }
    std::string bytes() {
        auto n = zmq_msg_size(&msg_);
        if (n > max_message_bytes) throw Error("FRAMING_LIMIT");
        if (!n) return {};
        return {static_cast<const char*>(zmq_msg_data(&msg_)), n};
    }
private:
    zmq_msg_t msg_;
};
}  // namespace

std::uint64_t monotonic_ns() {
    timespec ts{};
    if (::clock_gettime(CLOCK_MONOTONIC, &ts) != 0) throw Error("CLOCK_UNAVAILABLE");
    return static_cast<std::uint64_t>(ts.tv_sec) * 1000000000ULL +
        static_cast<std::uint64_t>(ts.tv_nsec);
}

std::string uuid4() {
    unsigned char bytes[16]{};
    for (std::size_t offset = 0; offset < sizeof(bytes);) {
        const auto n = ::getrandom(bytes + offset, sizeof(bytes) - offset, GRND_NONBLOCK);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) throw Error("IDENTITY_UNAVAILABLE");
        offset += static_cast<std::size_t>(n);
    }
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    constexpr char hex[] = "0123456789abcdef";
    std::string result;
    result.reserve(36);
    for (std::size_t i = 0; i < sizeof(bytes); ++i) {
        if (i == 4 || i == 6 || i == 8 || i == 10) result += '-';
        result += hex[bytes[i] >> 4];
        result += hex[bytes[i] & 15];
    }
    return result;
}

namespace detail {
class Endpoint {
public:
    Endpoint(const std::filesystem::path& path, int kind, std::optional<SharedAccess> access)
        : path_(path) {
        validate_path(path_, access, kind == ZMQ_ROUTER || kind == ZMQ_PUB);
        try {
            context_ = zmq_ctx_new();
            if (!context_) throw NativeError(zmq_errno());
            socket_ = zmq_socket(context_, kind);
            if (!socket_) throw NativeError(zmq_errno());
            set_option(socket_, ZMQ_LINGER, 0);
            set_option(socket_, ZMQ_SNDHWM, hwm);
            set_option(socket_, ZMQ_RCVHWM, hwm);
            set_option(socket_, ZMQ_MAXMSGSIZE, static_cast<std::int64_t>(max_message_bytes));
            const auto address = "ipc://" + path_.string();
            if (kind == ZMQ_ROUTER || kind == ZMQ_PUB) {
                acquire_lock();
                struct stat info{};
                if (inspect(path_, info)) throw Error("ENDPOINT_EXISTS");
                if (kind == ZMQ_ROUTER) {
                    set_option(socket_, ZMQ_ROUTER_MANDATORY, 1);
                    set_option(socket_, ZMQ_ROUTER_HANDOVER, 0);
                }
                checked(zmq_bind(socket_, address.c_str()));
                if (!inspect(path_, identity_) || !S_ISSOCK(identity_.st_mode) || !owned(identity_))
                    throw Error("ENDPOINT_CHANGED");
                bound_ = true;
                if (access) {
                    shared_node(path_, identity_, *access, false, false);
                    // The setgid directory supplies the group. Clients never
                    // obtain directory write permission, including during bind.
                    if (::chmod(path_.c_str(), 0660) != 0 || !inspect(path_, info) ||
                        info.st_dev != identity_.st_dev || info.st_ino != identity_.st_ino)
                        throw Error("IPC_SHARED_SOCKET_SETUP");
                    shared_node(path_, info, *access, false);
                }
            } else {
                if (kind == ZMQ_SUB) {
                    checked(zmq_setsockopt(socket_, ZMQ_SUBSCRIBE, "", 0));
                } else {
                    set_option(socket_, ZMQ_IMMEDIATE, 1);
                    const auto id = uuid4();
                    checked(zmq_setsockopt(socket_, ZMQ_ROUTING_ID, id.data(), id.size()));
                }
                checked(zmq_connect(socket_, address.c_str()));
            }
        } catch (...) {
            close_noexcept();
            throw;
        }
    }

    ~Endpoint() { close_noexcept(); }
    Endpoint(const Endpoint&) = delete;
    Endpoint& operator=(const Endpoint&) = delete;

    void close() {
        assert_owner();
        if (socket_) {
            zmq_close(socket_);
            socket_ = nullptr;
        }
        if (context_) {
            while (zmq_ctx_term(context_) < 0 && zmq_errno() == EINTR) {}
            context_ = nullptr;
        }
        // Keep the cross-language endpoint lock until cleanup of our own inode.
        try {
            if (std::exchange(bound_, false)) {
                struct stat info{};
                if (inspect(path_, info)) {
                    if (!owned(info) || !S_ISSOCK(info.st_mode) ||
                        info.st_dev != identity_.st_dev || info.st_ino != identity_.st_ino)
                        throw Error("ENDPOINT_CHANGED");
                    if (::unlink(path_.c_str()) != 0) throw Error("ENDPOINT_CLEANUP_FAILED");
                }
            }
        } catch (...) {
            release_lock();
            throw;
        }
        release_lock();
    }

    void check() const {
        assert_owner();
        if (!socket_) throw Error("CLOSED");
    }

    bool poll(short events, std::uint64_t deadline) {
        while (true) {
            const auto now = monotonic_ns();
            const auto remaining = now >= deadline ? 0 :
                (deadline - now + ns_per_ms - 1) / ns_per_ms;
            zmq_pollitem_t item{socket_, 0, events, 0};
            const int result = zmq_poll(&item, 1, static_cast<long>(remaining));
            if (result >= 0) return (item.revents & events) != 0;
            const int error = zmq_errno();
            if (error != EINTR) throw NativeError(error);
            if (monotonic_ns() >= deadline) return false;
        }
    }

    std::string read_frame() {
        Frame frame;
        frame.read(socket_);
        return frame.bytes();
    }

    bool more() {
        int value{};
        std::size_t size = sizeof(value);
        checked(zmq_getsockopt(socket_, ZMQ_RCVMORE, &value, &size));
        return value != 0;
    }

    void require_end() {
        if (!more()) return;
        for (int i = 0; i < max_extra_parts; ++i) {
            Frame frame;
            frame.read(socket_); // discard without copying
            if (!more()) throw Error("INVALID_FRAMING");
        }
        close();
        throw Error("FRAMING_LIMIT");
    }

    void send(const std::string& data, int flags) {
        checked(zmq_send(socket_, data.data(), data.size(), flags | ZMQ_DONTWAIT));
    }

private:
    void assert_owner() const {
        if (owner_ != std::this_thread::get_id()) throw Error("WRONG_THREAD");
    }
    void close_noexcept() noexcept {
        // A libzmq socket must not be used or destroyed by a different thread.
        if (owner_ != std::this_thread::get_id()) std::terminate();
        try { close(); } catch (...) {} // explicit close reports cleanup faults
    }
    void acquire_lock() {
        const auto lock_path = path_.string() + ".lock";
        lock_ = ::open(lock_path.c_str(), O_RDWR | O_CREAT | O_NOFOLLOW |
                       O_NONBLOCK | O_CLOEXEC, 0600);
        if (lock_ < 0) throw Error("ENDPOINT_LOCK_FAILED");
        struct stat info{};
        if (::fstat(lock_, &info) != 0 || !S_ISREG(info.st_mode) || !owned(info) ||
            (info.st_mode & 07777) != 0600) throw Error("ENDPOINT_LOCK_INVALID");
        if (::flock(lock_, LOCK_EX | LOCK_NB) != 0) {
            if (errno == EWOULDBLOCK) throw Error("ENDPOINT_OWNED");
            throw Error("ENDPOINT_LOCK_FAILED");
        }
    }
    void release_lock() noexcept {
        if (lock_ >= 0) ::close(std::exchange(lock_, -1));
    }

    const std::thread::id owner_ = std::this_thread::get_id();
    std::filesystem::path path_;
    void* context_ = nullptr;
    void* socket_ = nullptr;
    int lock_ = -1;
    struct stat identity_{};
    bool bound_ = false;
};
}  // namespace detail

LocalRouter::LocalRouter(const std::filesystem::path& path, std::optional<SharedAccess> access)
    : endpoint_(std::make_unique<detail::Endpoint>(path, ZMQ_ROUTER, access)) {}
LocalRouter::~LocalRouter() = default;
void LocalRouter::close() { endpoint_->close(); }

std::optional<RoutedMessage> LocalRouter::receive(int timeout_ms) {
    endpoint_->check();
    validate_timeout(timeout_ms, true);
    try {
        if (!endpoint_->poll(ZMQ_POLLIN, monotonic_ns() + timeout_ms * ns_per_ms))
            return std::nullopt;
        auto route = endpoint_->read_frame();
        if (!endpoint_->more()) throw Error("INVALID_FRAMING");
        auto data = endpoint_->read_frame();
        endpoint_->require_end();
        validate_route(route);
        validate_payload(data);
        return RoutedMessage{std::move(route), std::move(data)};
    } catch (const NativeError&) {
        close();
        throw Error("RECEIVE_FAILED");
    } catch (const Error& e) {
        if (std::string(e.what()) == "FRAMING_LIMIT") close();
        throw;
    }
}

void LocalRouter::reply(const RoutedMessage& request, const std::string& data) {
    endpoint_->check();
    validate_payload(data);
    validate_route(request.route);
    try {
        endpoint_->send(request.route, ZMQ_SNDMORE);
    } catch (const NativeError& e) {
        if (e.number == EHOSTUNREACH || e.number == EAGAIN) throw Error("ROUTE_UNAVAILABLE");
        close();
        throw Error("SEND_FAILED");
    }
    try {
        endpoint_->send(data, 0);
    } catch (const NativeError&) {
        close();
        throw Error("SEND_FAILED");
    }
}

LocalPublisher::LocalPublisher(const std::filesystem::path& path, std::optional<SharedAccess> access)
    : endpoint_(std::make_unique<detail::Endpoint>(path, ZMQ_PUB, access)) {}
LocalPublisher::~LocalPublisher() = default;
void LocalPublisher::close() { endpoint_->close(); }
void LocalPublisher::publish(const std::string& data) {
    endpoint_->check();
    validate_payload(data);
    try {
        endpoint_->send(data, 0);
    } catch (const NativeError&) {
        close();
        throw Error("PUBLISH_FAILED");
    }
}

LocalSubscriber::LocalSubscriber(const std::filesystem::path& path, std::optional<SharedAccess> access)
    : endpoint_(std::make_unique<detail::Endpoint>(path, ZMQ_SUB, access)) {}
LocalSubscriber::~LocalSubscriber() = default;
void LocalSubscriber::close() { endpoint_->close(); }

std::optional<std::string> LocalSubscriber::receive(int timeout_ms) {
    endpoint_->check();
    validate_timeout(timeout_ms, true);
    try {
        if (!endpoint_->poll(ZMQ_POLLIN, monotonic_ns() + timeout_ms * ns_per_ms))
            return std::nullopt;
        auto data = endpoint_->read_frame();
        endpoint_->require_end();
        validate_payload(data);
        return data;
    } catch (const NativeError&) {
        close();
        throw Error("RECEIVE_FAILED");
    } catch (const Error& e) {
        if (std::string(e.what()) == "FRAMING_LIMIT") close();
        throw;
    }
}

LocalDealer::LocalDealer(const std::filesystem::path& path, std::optional<SharedAccess> access)
    : endpoint_(std::make_unique<detail::Endpoint>(path, ZMQ_DEALER, access)) {}
LocalDealer::~LocalDealer() = default;
void LocalDealer::close() { endpoint_->close(); }

std::string LocalDealer::exchange(const std::string& data, int timeout_ms) {
    endpoint_->check();
    validate_payload(data);
    validate_timeout(timeout_ms);
    const auto deadline = monotonic_ns() + timeout_ms * ns_per_ms;
    try {
        if (!endpoint_->poll(ZMQ_POLLOUT, deadline) || monotonic_ns() >= deadline)
            throw Error("SEND_TIMEOUT");
        endpoint_->send(data, 0);
        if (!endpoint_->poll(ZMQ_POLLIN, deadline)) throw Error("REPLY_TIMEOUT");
        auto reply = endpoint_->read_frame();
        endpoint_->require_end();
        if (monotonic_ns() >= deadline) throw Error("REPLY_TIMEOUT");
        validate_payload(reply);
        return reply;
    } catch (const NativeError&) {
        close();
        throw Error("EXCHANGE_FAILED");
    } catch (...) {
        close(); // uncertain exchange: no resend, no reuse of socket
        throw;
    }
}
}  // namespace yorik::ycl

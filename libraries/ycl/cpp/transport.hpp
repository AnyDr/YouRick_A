#pragma once

#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <memory>
#include <optional>
#include <stdexcept>
#include <string>
#include <sys/types.h>

namespace yorik::ycl {
inline constexpr std::size_t max_message_bytes = 64 * 1024;
inline constexpr int max_timeout_ms = 5000;

class Error : public std::runtime_error {
public:
    explicit Error(const std::string& code) : std::runtime_error(code) {}
};

std::uint64_t monotonic_ns();
std::string uuid4();

struct RoutedMessage {
    std::string route;
    std::string payload;  // Binary bytes, not text.
};

namespace detail { class Endpoint; }

// Shared endpoint authority is the trusted Linux owner/group and a dedicated
// non-writable-to-clients directory. No payload identity is a credential.
// This is an explicit opt-in; the existing private 0700 mode remains default.
struct SharedAccess { uid_t owner; gid_t group; };

// Construct, use and destroy each non-movable endpoint in its owning thread.
// No implicit retries or recovery.
class LocalRouter {
public:
    explicit LocalRouter(const std::filesystem::path&,
                        std::optional<SharedAccess> = std::nullopt);
    ~LocalRouter();
    LocalRouter(const LocalRouter&) = delete;
    LocalRouter& operator=(const LocalRouter&) = delete;
    std::optional<RoutedMessage> receive(int timeout_ms = 1000);
    void reply(const RoutedMessage&, const std::string&);
    void close();
private:
    std::unique_ptr<detail::Endpoint> endpoint_;
};

// Single-frame best-effort PUB; success is not a delivery acknowledgement.
class LocalPublisher {
public:
    explicit LocalPublisher(const std::filesystem::path&,
                        std::optional<SharedAccess> = std::nullopt);
    ~LocalPublisher();
    LocalPublisher(const LocalPublisher&) = delete;
    LocalPublisher& operator=(const LocalPublisher&) = delete;
    void publish(const std::string&);
    void close();
private:
    std::unique_ptr<detail::Endpoint> endpoint_;
};

// Connect-only, bounded single-frame best-effort SUB. State ordering and
// resynchronization belong to the application, not this transport.
class LocalSubscriber {
public:
    explicit LocalSubscriber(const std::filesystem::path&,
                             std::optional<SharedAccess> = std::nullopt);
    ~LocalSubscriber();
    LocalSubscriber(const LocalSubscriber&) = delete;
    LocalSubscriber& operator=(const LocalSubscriber&) = delete;
    std::optional<std::string> receive(int timeout_ms = 1000);
    void close();
private:
    std::unique_ptr<detail::Endpoint> endpoint_;
};

class LocalDealer {
public:
    explicit LocalDealer(const std::filesystem::path&,
                        std::optional<SharedAccess> = std::nullopt);
    ~LocalDealer();
    LocalDealer(const LocalDealer&) = delete;
    LocalDealer& operator=(const LocalDealer&) = delete;
    std::string exchange(const std::string&, int timeout_ms = 1000);
    void close();
private:
    std::unique_ptr<detail::Endpoint> endpoint_;
};
}  // namespace yorik::ycl

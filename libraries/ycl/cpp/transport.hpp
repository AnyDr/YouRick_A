#pragma once

#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <memory>
#include <optional>
#include <stdexcept>
#include <string>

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

// Linux, same-UID cooperative IPC only. Construct, use and destroy each
// non-movable endpoint in its owning thread. No implicit retries or recovery.
class LocalRouter {
public:
    explicit LocalRouter(const std::filesystem::path&);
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
    explicit LocalPublisher(const std::filesystem::path&);
    ~LocalPublisher();
    LocalPublisher(const LocalPublisher&) = delete;
    LocalPublisher& operator=(const LocalPublisher&) = delete;
    void publish(const std::string&);
    void close();
private:
    std::unique_ptr<detail::Endpoint> endpoint_;
};

class LocalDealer {
public:
    explicit LocalDealer(const std::filesystem::path&);
    ~LocalDealer();
    LocalDealer(const LocalDealer&) = delete;
    LocalDealer& operator=(const LocalDealer&) = delete;
    std::string exchange(const std::string&, int timeout_ms = 1000);
    void close();
private:
    std::unique_ptr<detail::Endpoint> endpoint_;
};
}  // namespace yorik::ycl

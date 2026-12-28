#pragma once
#include "outbox.hpp"
#include <filesystem>
#include <memory>
#include <string>
#include <string_view>
namespace yorik::logger {
// Isolated TEST or explicitly enabled LIVE client. Lifetime starts before the
// source loop, ends after the source stops emitting. close() joins worker;
// never call it from an authority/protection hot path.
class Client final : public Sink {
public:
    Client(const std::filesystem::path& isolated_root,Source source,std::string instance);
    ~Client();
    Client(const Client&)=delete;
    Client& operator=(const Client&)=delete;
    void offer(const EventView&) noexcept override;
    Counts counts(bool critical) const noexcept;
    void close() noexcept;
private:
    explicit Client(Source source,std::string instance);
    friend std::unique_ptr<Client> make_live_client(Source,std::string_view) noexcept;
    struct Impl;
    std::unique_ptr<Impl> impl_;
};
// No endpoint readiness dependency; disabled or failed setup returns null.
std::unique_ptr<Client> make_live_client(Source,std::string_view instance={}) noexcept;
} // namespace yorik::logger

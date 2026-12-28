#pragma once
#include "outbox.hpp"
#include <filesystem>
#include <memory>
#include <string>
namespace yorik::logger {
// Explicit isolated same-UID TEST client only. Lifetime starts before the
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
    struct Impl;
    std::unique_ptr<Impl> impl_;
};
} // namespace yorik::logger

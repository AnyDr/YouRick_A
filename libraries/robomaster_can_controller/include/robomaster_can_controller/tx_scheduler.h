// YORIK-A bounded transport scheduling. All methods use one external owner lock.
#pragma once
#include "message.h"
#include <chrono>
#include <deque>
#include <optional>

namespace robomaster_can_controller {
enum class TxKind { Other, Enable, Nonzero, Zero, Neutral, Stop, Disable };
enum class TxAdmission { Accepted, Replaced, Rejected, Overflow };
enum class TxAction { Idle, Heartbeat, Packet, InputExpired, TransportFault };
struct TxPacket {
    Message message;
    TxKind kind;
    std::chrono::steady_clock::time_point deadline{};
};
struct TxDecision {
    TxAction action = TxAction::Idle;
    std::optional<TxPacket> packet;
    // Only populated on actual deadline transition, not generic inhibition.
    std::chrono::steady_clock::time_point expired_deadline{};
    const char* expired_stage=nullptr;
};
class TxScheduler {
public:
    using Clock = std::chrono::steady_clock;
    // Local transport fallback; separate from operator lease and Motion Service watchdog.
    // Provisional bench threshold: 5 nominal 20 ms command cycles.
    static constexpr auto command_ttl = std::chrono::milliseconds(100);
    static constexpr size_t normal_limit = 10;
    TxAdmission submit(const Message& message, TxKind kind, Clock::time_point now,
                       std::optional<Clock::time_point> source_deadline = {});
    bool enableSent() const { return enable_sent_ && !faulted_; }
    bool normalPending() const { return !normal_.empty(); }
    bool protectivePending() const { return bool(stop_) || bool(disable_); }
    TxDecision next(Clock::time_point now, bool heartbeat_due);
    std::optional<Clock::time_point> stopSentAt() const { return last_stop_sent_; }
    void sent(const TxPacket& packet, Clock::time_point at=Clock::now()); // successful SocketCAN send, not a controller ACK
    Clock::time_point wakeBy(Clock::time_point heartbeat) const;
private:
    std::deque<TxPacket> normal_;
    std::optional<TxPacket> drive_, stop_, disable_;
    std::optional<Clock::time_point> active_deadline_, last_stop_sent_;
    bool enable_sent_ = false, faulted_ = false, expiry_fenced_ = false;
    void inhibit();
};
}

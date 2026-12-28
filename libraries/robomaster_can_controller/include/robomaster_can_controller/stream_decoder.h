// YORIK-A bounded DJI CAN packet framing.
#pragma once
#include "message.h"
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <vector>

namespace robomaster_can_controller {
struct StreamStatistics {
    uint64_t packets = 0, invalid_headers = 0, invalid_crc = 0;
    uint64_t discarded_bytes = 0, partial_timeouts = 0;
};
class StreamDecoder {
public:
    using Clock = std::chrono::steady_clock;
    static constexpr size_t max_packet = 1023;
    static constexpr auto partial_timeout = std::chrono::milliseconds(100);
    // Only one classic CAN data frame at a time; decoder owned by RX thread.
    std::vector<Message> feed(const uint8_t* bytes, size_t count, Clock::time_point now);
    void expire(Clock::time_point now);
    const StreamStatistics& statistics() const { return stats_; }
    size_t pending() const { return buffer_.size(); }
private:
    std::vector<uint8_t> buffer_;
    Clock::time_point last_{};
    StreamStatistics stats_{};
    void discard(size_t count);
};

// Only the message families seen in the qualified bench capture are routed.
enum class ReceiveKind { Telemetry, Reply, Other };
ReceiveKind classifyReceive(const Message& message);
}

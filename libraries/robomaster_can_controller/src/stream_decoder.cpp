#include "robomaster_can_controller/stream_decoder.h"
#include "robomaster_can_controller/utils.h"
#include "robomaster_can_controller/definitions.h"
#include <algorithm>

namespace robomaster_can_controller {
void StreamDecoder::discard(size_t count) {
    stats_.discarded_bytes += count;
    buffer_.erase(buffer_.begin(), buffer_.begin() + count);
}
void StreamDecoder::expire(Clock::time_point now) {
    if (!buffer_.empty() && now - last_ >= partial_timeout) {
        ++stats_.partial_timeouts;
        discard(buffer_.size());
    }
}
std::vector<Message> StreamDecoder::feed(const uint8_t* bytes, size_t count, Clock::time_point now) {
    expire(now);
    std::vector<Message> result;
    if (!bytes || count == 0 || count > 8) return result;
    last_ = now;
    buffer_.insert(buffer_.end(), bytes, bytes + count);
    // At most max_packet - 1 retained bytes plus one classic CAN frame.
    for (;;) {
        auto first = std::find(buffer_.begin(), buffer_.end(), uint8_t{0x55});
        discard(static_cast<size_t>(first - buffer_.begin()));
        if (buffer_.size() < 4) break;
        const size_t length = buffer_[1] | (size_t(buffer_[2] & 3) << 8);
        if ((buffer_[2] & 0xfc) != 4 || length < 10 ||
            calculateCRC8(buffer_.data(), 3) != buffer_[3]) {
            ++stats_.invalid_headers;
            discard(1); // Recover even when the next valid header is inside corrupted data.
            continue;
        }
        if (buffer_.size() < length) break;
        Message message(DEVICE_ID_MOTION_CONTROLLER,
                        std::vector<uint8_t>(buffer_.begin(), buffer_.begin() + length));
        if (!message.isValid()) {
            ++stats_.invalid_crc;
            discard(1);
            continue;
        }
        message.setReceivedAt(now);
        result.push_back(std::move(message));
        ++stats_.packets;
        buffer_.erase(buffer_.begin(), buffer_.begin() + length);
    }
    return result;
}
ReceiveKind classifyReceive(const Message& message) {
    if (!message.isValid() || message.getDeviceId() != DEVICE_ID_MOTION_CONTROLLER)
        return ReceiveKind::Other;
    const auto p = message.getPayload();
    const auto type = message.getType();
    if (type == 0x0903 && p.size() >= 4 &&
        p[0] == 0x20 && p[1] == 0x48 && p[2] == 0x08 && p[3] == 0)
        return ReceiveKind::Telemetry;
    if (p.size() >= 3 && p[0] == 0x80 &&
        ((type == 0x0903 && p[1] == 0x48) ||
         ((type == 0x09c3 || type == 0xc9c3) && p[1] == 0x3f)))
        return ReceiveKind::Reply;
    return ReceiveKind::Other;
}
}

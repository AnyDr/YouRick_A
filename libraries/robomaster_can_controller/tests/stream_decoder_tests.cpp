#include "robomaster_can_controller/stream_decoder.h"
#include "robomaster_can_controller/utils.h"
#include <algorithm>
#include <chrono>
#include <iostream>
#include <stdexcept>
#include <string>

using namespace robomaster_can_controller;
using namespace std::chrono_literals;
static void check(bool result, const char* message) {
    if (!result) throw std::runtime_error(message);
}
static std::vector<uint8_t> hex(const std::string& s) {
    std::vector<uint8_t> bytes;
    for (size_t i = 0; i < s.size(); i += 2)
        bytes.push_back(static_cast<uint8_t>(std::stoul(s.substr(i, 2), nullptr, 16)));
    return bytes;
}
static std::vector<Message> feed(StreamDecoder& decoder, const std::vector<uint8_t>& bytes,
                                size_t fragment, StreamDecoder::Clock::time_point& now) {
    std::vector<Message> result;
    for (size_t i = 0; i < bytes.size(); i += fragment) {
        now += 1ms;
        auto messages = decoder.feed(bytes.data() + i, std::min(fragment, bytes.size()-i), now);
        result.insert(result.end(), messages.begin(), messages.end());
        check(decoder.pending() < StreamDecoder::max_packet, "unbounded pending packet");
    }
    return result;
}
int main() {
    try {
        auto now = StreamDecoder::Clock::time_point{} + 1s;
        // Exact 0x202 packet from owner capture on 28 Dec 2026.
        const auto captured = hex("55490493030A4000"
            "00000E7A20202020" "202030205B4C2D46" "4D555F5645525349"
            "4F4E5D6765742070" "726F647563742069" "64206661696C6564"
            "202C20726573756C" "74203D2031200037" "39");
        for (size_t fragment = 1; fragment <= 8; ++fragment) {
            StreamDecoder parser;
            auto msgs = feed(parser, captured, fragment, now);
            check(msgs.size() == 1 && msgs[0].getType() == 0x0a03 && msgs[0].getSequence() == 0x40,
                  "captured packet decode");
            check(msgs[0].receivedAt() == now && parser.pending() == 0, "timestamp or packet tail");
        }
        for (size_t length : {10u, 13u, 255u, 256u, 1023u}) {
            Message original(0x202, 0x0903, 5, std::vector<uint8_t>(length - 10, 0xaa));
            auto bytes = original.toVector();
            check(bytes.size() == length, "packet length");
            StreamDecoder parser;
            auto msgs = feed(parser, bytes, 8, now);
            check(msgs.size() == 1 && msgs[0].getLength() == length, "10-bit framing");
        }
        const auto ack = Message(0x202, 0x09c3, 7, {0x80,0x3f,0x19,0}).toVector();
        auto bad = captured; bad.back() ^= 1;
        auto bad_header = captured; bad_header[3] ^= 1;
        StreamDecoder parser;
        std::vector<uint8_t> combined{0,0x55,0,4,0,0,0};
        combined.insert(combined.end(), bad_header.begin(), bad_header.end());
        combined.insert(combined.end(), bad.begin(), bad.end());
        combined.insert(combined.end(), ack.begin(), ack.end());
        combined.insert(combined.end(), ack.begin(), ack.end());
        auto messages = feed(parser, combined, 8, now);
        check(messages.size() == 2 && classifyReceive(messages[0]) == ReceiveKind::Reply &&
              classifyReceive(messages[1]) == ReceiveKind::Reply, "corruption resync");
        check(parser.statistics().invalid_headers > 0 && parser.statistics().invalid_crc > 0,
              "corruption not counted");
        check(!Message(0x202, bad).isValid() && !Message(0x202, bad_header).isValid(),
              "invalid direct decode accepted");
        check(!Message(0x202, 0x0903, 0, std::vector<uint8_t>(1014)).isValid(), "oversized TX accepted");
        check(parser.feed(captured.data(), 8, now).empty(), "partial accepted");
        now += 101ms;
        parser.expire(now);
        check(parser.pending() == 0 && parser.statistics().partial_timeouts == 1, "partial expiry");
        messages = feed(parser, ack, 8, now);
        check(messages.size() == 1, "recovery after expiry");
        check(classifyReceive(Message(0x202,0x0903,0,{0x20,0x48,8,0})) == ReceiveKind::Telemetry,
              "telemetry classifier");
        check(classifyReceive(Message(0x202,0x0903,0,{0x80,0x48,4})) == ReceiveKind::Reply,
              "subscription reply classifier");
        check(classifyReceive(Message(0x202,0x0903,0,{0x80,0x48})) == ReceiveKind::Other,
              "short reply classifier");
        check(classifyReceive(Message(0x201,0x09c3,0,{0x80,0x3f,0x19,0})) == ReceiveKind::Other,
              "wrong source accepted");
        std::cout << "Stream decoder tests PASS (capture + synthetic negative cases)\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}

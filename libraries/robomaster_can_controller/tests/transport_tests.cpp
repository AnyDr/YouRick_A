// YORIK-A transport regression tests: no CAN device or motion required.
#include "robomaster_can_controller/robomaster.h"
#include "robomaster_can_controller/can_socket.h"
#include "robomaster_can_controller/queue_msg.h"
#include <fcntl.h>
#include <iostream>
#include <stdexcept>

using namespace robomaster_can_controller;

static void check(bool result, const char* message) {
    if (!result) throw std::runtime_error(message);
}

int main() {
    try {
        // A signed negative temperature and negative current must survive
        // little-endian decoder conversion; a short packet is not a sample.
        Message battery(0x202, 0x0903, 0, std::vector<uint8_t>(10));
        battery.setValueUInt16(0,11684);
        battery.setValueInt16(2,-50);
        battery.setValueInt32(4,-254);
        battery.setValueUInt8(8,69);
        const auto decoded=decodeDataBattery(0,battery);
        check(decoded.has_data && decoded.adc_value==11684 && decoded.temperature==-50 &&
              decoded.current==-254 && decoded.percent==69, "battery signed decode");
        check(!decodeDataBattery(1,battery).has_data, "short battery sample accepted");
        const int stdin_before = fcntl(STDIN_FILENO, F_GETFD);
        { CanSocket socket; }
        check(fcntl(STDIN_FILENO, F_GETFD) == stdin_before, "unopened socket closed stdin");
        for (int i = 0; i < 10; ++i) {
            RoboMaster robot;
            check(!robot.init("yrk_no_can"), "missing interface accepted");
            robot.stopTransport();
            robot.stopTransport();
            check(!robot.isRunning(), "failed init marked running");
        }
        QueueMsg queue;
        for (size_t i = 0; i < queue.maxQueueSize(); ++i)
            check(queue.tryPush(Message(0x201, 0xc309, i, {0, 0x3f, 0x60})), "early overflow");
        check(!queue.tryPush(Message(0x201, 0xc309, 99, {0, 0x3f, 0x60})), "TX overflow accepted");
        check(queue.size() == queue.maxQueueSize(), "queue not bounded");
        for (size_t i = 0; i < queue.maxQueueSize(); ++i) {
            auto msg = queue.pop();
            check(msg.isValid(), "queued message lost");
            check(msg.toVector()[6] == i, "queued message replaced or reordered");
        }
        check(queue.empty(), "queue not empty");
        std::cout << "Transport tests PASS (no hardware)" << std::endl;
        return 0;
    } catch (const std::exception& e) {
        std::cerr << e.what() << std::endl;
        return 1;
    }
}

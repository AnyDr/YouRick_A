// Copyright Fraunhofer IML
//
// Licensed under the MIT License.
// For details on the licensing terms, see the LICENSE file.
// SPDX-License-Identifier: MIT

#ifndef ROBOMASTER_CAN_CONTROLLER_HANDLER_H_
#define ROBOMASTER_CAN_CONTROLLER_HANDLER_H_

#include "can_socket.h"
#include "message.h"
#include "queue_msg.h"
#include "stream_decoder.h"
#include "tx_scheduler.h"

 
#include <thread>
#include <atomic>
#include <queue>
#include <condition_variable>
#include <functional>

namespace robomaster_can_controller
{

/**
 * @brief This class handles the incoming and outcoming RoboMaster message over the can bus.
 * 
 */
struct TransportDiagnostics {
    StreamStatistics stream{};
    uint64_t telemetry = 0, replies = 0, other = 0, rx_overflows = 0;
    uint64_t rx_read_errors = 0, tx_failures = 0, tx_overflows = 0, callback_failures = 0;
    uint64_t tx_rejected = 0, tx_replaced = 0, tx_expired = 0, tx_packets = 0;
};
class Handler
{
private:
    /**
     * @brief CanSocket class for the can bus io.
     */
    CanSocket can_socket_;
    std::atomic<uint16_t> counter_drive_{0};
    /**
     * @brief Thread for reading on the can socket and put valid messages in the receiver queue.
     */
    std::thread thread_receiver_;
    /**
     * @brief Thread for sending messages on the can bus. Also triggers the 10 ms heartbeat to keept the RoboMaster alive.
     */
    std::thread thread_sender_;
    /**
     * @brief Thread for processiong the messages in receiver queue and trigger the callback function for RoboMaster states. 
     */
    std::thread thread_handler_;
    /**
     * @brief Receiver queue for received messages.
     */
    QueueMsg queue_receiver_;
    /**
     * @brief Senmder queue for seding messages.
     */
    TxScheduler queue_sender_; // Protected by cv_sender_mutex_ through packet send.
    /**
     * @brief conditional variable for the handler thread, when new messages put in the receiver queue.
     */
    std::condition_variable cv_handler_;
    /**
     * @brief Mutex of the handler conditional variable.
     */
    std::mutex cv_handler_mutex_;
    /**
     * @brief Conditional varaible for the sender thread, when new messages put into the sender queue.
     */
    std::condition_variable cv_sender_;
    /**
     * @brief Mutex of the sender conditional variable.
     */
    mutable std::mutex cv_sender_mutex_;
    // Optional telemetry-only startup: require a freshly decoded peer packet
    // before sending heartbeat or subscriptions. Transition and wake are
    // serialized by the sender mutex; atomic fast path avoids RX contention.
    std::atomic<bool> peer_seen_{true};
    mutable bool command_ready_=false; // sender lock; single Handler lifetime
    /**
     * @brief callback function for the data of the robomaster motion controller.
     */
    std::function<void(const Message&)> callback_data_robomaster_state_;
    std::function<void(const Message&)> callback_reply_;
    mutable std::mutex diagnostics_mutex_;
    TransportDiagnostics diagnostics_{};
    /**
     * @brief Flag of the initilaisation of the handler class. True when the can socket was successful initialised.
     */
    std::atomic<bool> flag_initialised_;
    /**
     * @brief Flag then the threads are running to prevent multiply starts.
     */
    std::atomic<bool> flag_stop_;

    /**
     * @brief Run function of the sender thread.
     */
    void runSenderThread();

    /**
     * @brief Run function of the receiver thread.
     */
    void runReceiverThread();

    /**
     * @brief Run function of the handler thread.
     */
    void runHandlerThread();

    /**
     * @brief Notify all conditional variable eg. stopping the threads.
     */
    void notifyAll();

    /**
     * @brief Joining all started threads.
     */
    void joinAll();

    /**
     * @brief Send the message to the can socket.
     * 
     * @param id The can device it.
     * @param data Data of the hole message.
     * @return true, by success.
     * @return false, by failing to send the message.
     */
    bool sendMessage(const uint32_t id, const std::vector<uint8_t> &data);

    /**
     * @brief Send the message to the can socket.
     * 
     * @param msg The RoboMaster message.
     * @return true, by success.
     * @return false, by failing to send the message.
     */
    bool sendMessage(const Message &msg);

    /**
     * @brief Process the received messages from the message queue and triggers callback functions.
     * 
     * @param msg RoboMaster message.
     */
    void processReceivedMessage(const Message &msg);
 
public:
    /**
     * @brief Construct a new Handler object.
     * 
     */
    Handler();
    
    /**
     * @brief Destroy the Handler object and stopped the threads.
     */
    ~Handler();

    // Stop and join transport threads before callback owners are destroyed.
    // Single lifecycle; construct a new instance for a new connection.
    void stop(bool drain_protection=false);

    /**
     * @brief Init the can socket and start the threads.
     * 
     * @param can_interface The can interface name.
     * @return true, when successful initialised.
     * @return false, by failing the initialisation.
     */
    bool init(const std::string &can_interface="can0",bool passive_start=false);

    /**
     * @brief Bind the given callbackfunction for triggering when the message for the RoboMasterState is received.
     * 
     * @param func The callbackfunction to trigger.
     */
    void bindCallbackDataRoboMasterState(std::function<void(const Message&)> func);
    // Raw observed reply; does not establish physical execution. Bind before init.
    void bindCallbackReply(std::function<void(const Message&)> func);
    TransportDiagnostics diagnostics() const;

    /**
     * @brief Push a message to the sender queue to send it over the can bus.
     * 
     * @param msg A RoboMaster message.
     */
    // True means admitted to transport only, never executed by DJI.
    bool pushMessage(const Message &msg, TxKind kind = TxKind::Other,
                     std::optional<TxScheduler::Clock::time_point> source_deadline = {});
    bool enableSent() const;
    bool commandReady() const;
    std::optional<TxScheduler::Clock::time_point> stopSentAt() const;
    uint16_t nextDriveSequence() { return counter_drive_.fetch_add(1); }
    uint16_t driveSequence() const { return counter_drive_.load(); }
    Message wheelZeroMessage();

    /**
     * @brief State if the handler is running or not.
     * 
     * @return true If the Handler is running an ready to receive and send messages.
     * @return false If the handler was stopped due to error.
     */
    bool isRunning() const;
};

} // namespace robomaster_can_controller

#endif // ROBOMASTER_CAN_CONTROLLER_HANDLER_H_
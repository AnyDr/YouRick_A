// Copyright Fraunhofer IML
//
// Licensed under the MIT License.
// For details on the licensing terms, see the LICENSE file.
// SPDX-License-Identifier: MIT

#include "robomaster_can_controller/handler.h"
#include "robomaster_can_controller/utils.h"
#include "robomaster_can_controller/definitions.h"

#include <iostream>
#include <sstream>
#include <algorithm>
#include <utility>

namespace robomaster_can_controller
{


// The maximal number of following frame error for the can bus to stop the thread.
const static size_t STD_MAX_ERROR_COUNT = 3;
const static std::chrono::milliseconds STD_HEARTBEAT_TIME =  std::chrono::milliseconds(10);

Handler::Handler()
    : flag_initialised_(false),
      flag_stop_(false)
{

}

void Handler::notifyAll()
{
    { std::lock_guard<std::mutex> lock(cv_handler_mutex_); cv_handler_.notify_all(); }
    { std::lock_guard<std::mutex> lock(cv_sender_mutex_); cv_sender_.notify_all(); }
}

void Handler::joinAll()
{
    if (thread_receiver_.joinable()) thread_receiver_.join();
    if (thread_sender_.joinable()) thread_sender_.join();
    if (thread_handler_.joinable()) thread_handler_.join();
}

Handler::~Handler()
{
    stop();
}

void Handler::stop(bool drain_protection)
{
    if (drain_protection) {
        std::unique_lock<std::mutex> lock(cv_sender_mutex_);
        // Exclusive explicit owner close, after STOP/DISABLE admission. The
        // sender lock covers the actual send, not merely dequeue. Never wait
        // for a controller ACK, failed transport or silent peer.
        cv_sender_.wait_for(lock, std::chrono::milliseconds(100), [this] {
            return flag_stop_ || !peer_seen_ || !queue_sender_.protectivePending();
        });
        if (queue_sender_.protectivePending())
            std::cerr << "[Handler] shutdown protective dispatch unconfirmed" << std::endl;
        flag_stop_ = true;
    } else flag_stop_ = true;
    notifyAll();
    joinAll();
    flag_initialised_ = false;
}

bool Handler::init(const std::string &can_interface,bool passive_start)
{
    if (this->flag_initialised_ || this->flag_stop_)
    {
        std::cerr << "[Handler::init]: Handler is already running!" << std::endl;
        return false;
    }
    else if(this->can_socket_.init(can_interface))
    {
        if (!this->can_socket_.setTimeout(0.1))
            return false;
        peer_seen_=!passive_start; // before starting any worker
        this->flag_initialised_ = true;
        try {
            this->thread_receiver_ = std::thread(&Handler::runReceiverThread, this);
            this->thread_sender_ = std::thread(&Handler::runSenderThread, this);
            this->thread_handler_ = std::thread(&Handler::runHandlerThread, this);
        } catch (...) {
            stop();
            return false;
        }
        return true;
    }
    else
    {
        std::cerr << "[Handler::init]: Could not init Handler!" << std::endl;
        return false;
    }
}

bool Handler::isRunning() const
{
    return this->flag_initialised_ && !this->flag_stop_;
}

bool Handler::sendMessage(const uint32_t id, const std::vector<uint8_t> &data)
{
    if (data.empty()) return false;
    uint8_t frame_data[8];

    for (size_t i = 0; i < data.size(); i += 8)
    {
        if (flag_stop_) return false;
        const size_t frame_length = std::min(static_cast<size_t>(8), data.size() - i);

        std::copy(data.begin() + i, data.begin() + i + frame_length, frame_data);

        if(!this->can_socket_.sendFrame(id, frame_data, frame_length))
        {
            return false; 
        }

        // sleep to not overfill the can bus
        // std::this_thread::sleep_for(std::chrono::microseconds(75));  
    }

    return true;
}

bool Handler::sendMessage(const Message &msg)
{
    return this->sendMessage(msg.getDeviceId(), msg.toVector());
}

void Handler::runReceiverThread()
{
    StreamDecoder decoder;
    uint32_t frame_id = 0;
    uint8_t frame_buffer[8]{};
    size_t frame_length = 0;
    size_t error_counter = 0;

    while (error_counter <= STD_MAX_ERROR_COUNT && !flag_stop_) {
        if (!can_socket_.readFrame(frame_id, frame_buffer, frame_length)) {
            ++error_counter;
            { std::lock_guard<std::mutex> lock(diagnostics_mutex_); ++diagnostics_.rx_read_errors; }
            continue;
        }
        const auto now = std::chrono::steady_clock::now();
        decoder.expire(now);
        std::vector<Message> messages;
        if (frame_length != 0 && frame_id == DEVICE_ID_MOTION_CONTROLLER) {
            messages = decoder.feed(frame_buffer, frame_length, now);
            error_counter = 0;
        }
        // Decoder returns complete CRC-checked DJI packets from CAN ID 0x202.
        // Diagnostic broadcasts also prove peer traffic before subscription.
        if (!peer_seen_ && !messages.empty()) {
            std::lock_guard<std::mutex> lock(cv_sender_mutex_);
            if (!peer_seen_) { peer_seen_=true; cv_sender_.notify_one(); }
        }
        bool overflow = false;
        {
            std::lock_guard<std::mutex> lock(diagnostics_mutex_);
            diagnostics_.stream = decoder.statistics();
            for (const auto& msg : messages) {
                switch (classifyReceive(msg)) {
                case ReceiveKind::Telemetry: ++diagnostics_.telemetry; break;
                case ReceiveKind::Reply: ++diagnostics_.replies; break;
                case ReceiveKind::Other: ++diagnostics_.other; continue;
                }
                // Do not silently drop replies or measurements on a saturated RX path.
                if (!queue_receiver_.tryPush(msg)) {
                    ++diagnostics_.rx_overflows;
                    overflow = true;
                    break;
                }
                cv_handler_.notify_one();
            }
        }
        if (overflow) {
            flag_stop_ = true;
            notifyAll();
            std::cerr << "[Handler] RX queue overflow; transport stopped" << std::endl;
            break;
        }
    }
    if (error_counter > STD_MAX_ERROR_COUNT) {
        flag_stop_ = true;
        notifyAll();
        std::cerr << "[Handler] RX transport fault" << std::endl;
    }
}

Message Handler::wheelZeroMessage() {
    return Message(DEVICE_ID_INTELLI_CONTROLLER,0xc3c9,nextDriveSequence(),
                   {0x40,0x3f,0x20,0,0,0,0,0,0,0,0});
}

void Handler::runSenderThread()
{
    uint16_t heartbeat_counter = 0;
    auto heartbeat = std::chrono::steady_clock::now();
    for (;;) {
        const char* fault = nullptr;
        bool input_expired=false;
        const char* expired_stage=nullptr;
        std::chrono::steady_clock::time_point expired_deadline{}, expired_observed{};
        {
            // Serialize admission and dispatch: a protective request cannot be
            // overtaken by a previously queued drive packet. At most one packet
            // already in flight; SocketCAN TX is nonblocking.
            std::unique_lock<std::mutex> lock(cv_sender_mutex_);
            cv_sender_.wait(lock,[this]{return flag_stop_ || peer_seen_;});
            if (flag_stop_) break;
            auto now = std::chrono::steady_clock::now();
            auto decision = queue_sender_.next(now, now >= heartbeat);
            if (decision.action == TxAction::Idle) {
                cv_sender_.wait_until(lock, queue_sender_.wakeBy(heartbeat));
                continue;
            }
            if (decision.action == TxAction::InputExpired) {
                // Independent watchdog: discard all drive/enable work and send
                // the same protective zero as the owner, before any heartbeat.
                // Keep the re-enable fence until a subsequent owner STOP.
                expired_stage=decision.expired_stage;
                expired_deadline=decision.expired_deadline;
                expired_observed=now;
                const TxPacket stop{wheelZeroMessage(),TxKind::Stop,now};
                const bool success=sendMessage(stop.message);
                if (success) {
                    queue_sender_.sent(stop);
                    input_expired=true;
                    cv_sender_.notify_all();
                } else {
                    flag_stop_=true;
                    fault="CAN_TX_FAILED";
                }
                std::lock_guard<std::mutex> d(diagnostics_mutex_);
                ++diagnostics_.tx_expired;
                if (success) ++diagnostics_.tx_packets;
                else ++diagnostics_.tx_failures;
            } else if (decision.action == TxAction::TransportFault) {
                flag_stop_=true;
                fault="TX_SCHEDULER_FAULT";
            } else {
                bool success;
                if (decision.action == TxAction::Heartbeat) {
                    success = sendMessage(Message(DEVICE_ID_INTELLI_CONTROLLER, 0xc309, heartbeat_counter++,
                        {0x00,0x3f,0x60,0x00,0x04,0x20,0x00,0x01,0x00,0x40,0x00,0x02,0x10,0x00,0x03,0x00,0x00}));
                    heartbeat = std::chrono::steady_clock::now() + STD_HEARTBEAT_TIME;
                } else {
                    success = sendMessage(decision.packet->message);
                    if (success) queue_sender_.sent(*decision.packet);
                    if (decision.packet->kind==TxKind::Neutral || decision.packet->kind==TxKind::Stop ||
                        decision.packet->kind==TxKind::Disable)
                        cv_sender_.notify_all(); // wake bounded owner-close drain
                }
                std::lock_guard<std::mutex> d(diagnostics_mutex_);
                if (success) ++diagnostics_.tx_packets;
                else {
                    ++diagnostics_.tx_failures;
                    flag_stop_ = true;
                    fault = "CAN_TX_FAILED";
                }
            }
        }
        if (input_expired) {
            const auto ns=[](auto t) {
                return std::chrono::duration_cast<std::chrono::nanoseconds>(t.time_since_epoch()).count();
            };
            std::clog<<"MOTION_CAN_INPUT_EXPIRED stage="<<expired_stage
                     <<" deadline_ns="<<ns(expired_deadline)
                     <<" observed_ns="<<ns(expired_observed)<<" protective_zero_written=1\n";
        }
        if (fault) {
            notifyAll(); // Outside the sender mutex.
            std::ostringstream line;
            line<<"[Handler] "<<fault<<"; transport stopped";
            if (expired_stage) {
                const auto ns=[](auto t) {
                    return std::chrono::duration_cast<std::chrono::nanoseconds>(t.time_since_epoch()).count();
                };
                line<<" MOTION_CAN_DEADLINE stage="<<expired_stage
                    <<" deadline_ns="<<ns(expired_deadline)<<" observed_ns="<<ns(expired_observed);
            }
            std::cerr<<line.str()<<std::endl;
            break;
        }
    }
}

void Handler::runHandlerThread()
{
    while (!this->flag_stop_)
    {
        if (!this->queue_receiver_.empty())
        {
            const Message msg = this->queue_receiver_.pop();

            if (msg.isValid())
            {
                try {
                    this->processReceivedMessage(msg);
                } catch (...) {
                    { std::lock_guard<std::mutex> lock(diagnostics_mutex_); ++diagnostics_.callback_failures; }
                    flag_stop_ = true;
                    notifyAll();
                    std::cerr << "[Handler] receive callback failed; transport stopped" << std::endl;
                    break;
                }
            }
        }
        // wait until new message is arrived or a notify for shutdown.
        else
        {
            std::unique_lock<std::mutex> lock(this->cv_handler_mutex_);
            this->cv_handler_.wait_for(lock, STD_HEARTBEAT_TIME, [this] { return flag_stop_ || !queue_receiver_.empty(); });
        }
    }
}

bool Handler::pushMessage(const Message& msg, TxKind kind,
                          std::optional<TxScheduler::Clock::time_point> source_deadline)
{
    TxAdmission result;
    {
        std::lock_guard<std::mutex> lock(cv_sender_mutex_);
        if (!isRunning()) return false;
        result = queue_sender_.submit(msg, kind, std::chrono::steady_clock::now(), source_deadline);
        if (result == TxAdmission::Overflow) flag_stop_ = true;
        std::lock_guard<std::mutex> d(diagnostics_mutex_);
        if (result == TxAdmission::Overflow) ++diagnostics_.tx_overflows;
        if (result == TxAdmission::Rejected) ++diagnostics_.tx_rejected;
        if (result == TxAdmission::Replaced) ++diagnostics_.tx_replaced;
    }
    if (result == TxAdmission::Overflow) {
        notifyAll();
        std::cerr << "[Handler] TX queue overflow; transport stopped" << std::endl;
        return false;
    }
    if (result == TxAdmission::Rejected) return false;
    cv_sender_.notify_one();
    return true;
}

void Handler::bindCallbackDataRoboMasterState(std::function<void(const Message&)> func)
{
    this->callback_data_robomaster_state_ = func;
}

void Handler::bindCallbackReply(std::function<void(const Message&)> func)
{
    callback_reply_ = std::move(func);
}
bool Handler::enableSent() const
{
    std::lock_guard<std::mutex> lock(cv_sender_mutex_);
    return isRunning() && queue_sender_.enableSent();
}

bool Handler::commandReady() const
{
    std::lock_guard<std::mutex> lock(cv_sender_mutex_);
    if (!isRunning() || !peer_seen_) return false;
    // Called after RoboMaster::init queued the boot subscription packets.
    // Wait for their successful writes, not successful telemetry acquisition.
    // Once established, ordinary Enable/Other queue activity is not a loss of readiness.
    if (!command_ready_ && !queue_sender_.normalPending()) command_ready_=true;
    return command_ready_;
}

std::optional<TxScheduler::Clock::time_point> Handler::stopSentAt() const
{
    std::lock_guard<std::mutex> lock(cv_sender_mutex_);
    if (!isRunning() || queue_sender_.protectivePending() || queue_sender_.enableSent()) return {};
    return queue_sender_.stopSentAt();
}

TransportDiagnostics Handler::diagnostics() const
{
    std::lock_guard<std::mutex> lock(diagnostics_mutex_);
    return diagnostics_;
}
void Handler::processReceivedMessage(const Message& msg)
{
    switch (classifyReceive(msg)) {
    case ReceiveKind::Telemetry:
        if (callback_data_robomaster_state_) callback_data_robomaster_state_(msg);
        break;
    case ReceiveKind::Reply:
        if (callback_reply_) callback_reply_(msg);
        break;
    default: break;
    }
}

} // namespace robomaster_can_controller
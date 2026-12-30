#include "robomaster_can_controller/tx_scheduler.h"
#include "robomaster_can_controller/definitions.h"
#include <algorithm>

namespace robomaster_can_controller {
namespace {
bool matches(const Message& msg, TxKind kind) {
    if (!msg.isValid() || msg.getDeviceId() != DEVICE_ID_INTELLI_CONTROLLER) return false;
    const auto p = msg.getPayload();
    const auto type = msg.getType();
    const bool enable = type == 0xc309 && p.size() >= 3 &&
                        p[0] == 0x40 && p[1] == 0x3f && p[2] == 0x19;
    const bool wheel = type == 0xc3c9 && p.size() >= 3 &&
                       p[0] == 0x40 && p[1] == 0x3f && p[2] == 0x20;
    const bool body = type == 0xc3c9 && p.size() >= 3 &&
                      p[0] == 0 && p[1] == 0x3f && p[2] == 0x21;
    if (kind == TxKind::Other) return !enable && !wheel && !body;
    if (kind == TxKind::Enable || kind == TxKind::Disable)
        return enable && p.size() == 4 && p[3] == (kind == TxKind::Enable ? 1 : 0);
    if ((!wheel || p.size() != 11) && (!body || p.size() != 15)) return false;
    bool zero = true;
    // The velocity fields are IEEE float; +/-0 are both zero. Other patterns are
    // treated as nonzero here. The typed API checks finite values.
    for (size_t i = 3; i < p.size(); ++i)
        if (p[i] != 0 && !(body && ((i - 3) % 4 == 3) && p[i] == 0x80))
            zero = false;
    if (kind == TxKind::Stop || kind == TxKind::Neutral) return wheel && zero;
    return kind == (zero ? TxKind::Zero : TxKind::Nonzero);
}
}
void TxScheduler::inhibit() {
    enable_sent_ = false;
    drive_.reset();
    if (stop_ && stop_->kind==TxKind::Neutral) stop_.reset();
    normal_.clear();
    // active_deadline_ stays until a protective packet is actually sent.
}
TxAdmission TxScheduler::submit(const Message& msg, TxKind kind, Clock::time_point now,
                                std::optional<Clock::time_point> source_deadline) {
    if (faulted_ || !matches(msg, kind)) return TxAdmission::Rejected;
    TxPacket packet{msg, kind, now + command_ttl};
    if (kind == TxKind::Stop || kind == TxKind::Disable) {
        inhibit();
        if (kind == TxKind::Stop) expiry_fenced_ = false; // explicit owner reconciliation
        auto& slot = kind == TxKind::Stop ? stop_ : disable_;
        const bool replaced = bool(slot);
        slot = std::move(packet);
        return replaced ? TxAdmission::Replaced : TxAdmission::Accepted;
    }
    if (kind == TxKind::Neutral) {
        // A release is a priority zero barrier, not a disarm. The old
        // latest drive is discarded; newer drive may only follow the zero.
        if (!enable_sent_ || (stop_ && stop_->kind==TxKind::Stop) || disable_)
            return TxAdmission::Rejected;
        drive_.reset();
        const bool replaced=bool(stop_);
        stop_=std::move(packet);
        return replaced ? TxAdmission::Replaced : TxAdmission::Accepted;
    }
    if (kind == TxKind::Nonzero || kind == TxKind::Zero) {
        if (!enable_sent_ || (stop_ && stop_->kind==TxKind::Stop) || disable_ ||
            (source_deadline && *source_deadline <= now))
            return TxAdmission::Rejected;
        if (source_deadline) packet.deadline = std::min(packet.deadline, *source_deadline);
        const bool replaced = bool(drive_);
        drive_ = std::move(packet);
        return replaced ? TxAdmission::Replaced : TxAdmission::Accepted;
    }
    if (kind == TxKind::Enable && (expiry_fenced_ || stop_ || disable_)) return TxAdmission::Rejected;
    if (kind == TxKind::Enable && source_deadline) {
        if (*source_deadline <= now) return TxAdmission::Rejected;
        packet.deadline=std::min(packet.deadline,*source_deadline);
    }
    if (normal_.size() >= normal_limit) {
        faulted_ = true;
        inhibit();
        return TxAdmission::Overflow;
    }
    normal_.push_back(std::move(packet));
    return TxAdmission::Accepted;
}
TxDecision TxScheduler::next(Clock::time_point now, bool heartbeat_due) {
    if (faulted_) return {TxAction::TransportFault, {}};
    auto take = [](std::optional<TxPacket>& slot) {
        TxDecision decision{TxAction::Packet, std::move(slot)};
        slot.reset();
        return decision;
    };
    // These are retained protective actions, never gated by the motion TTL.
    if (stop_) return take(stop_);
    if (disable_) return take(disable_);
    if ((active_deadline_ && now >= *active_deadline_) ||
        (drive_ && now >= drive_->deadline)) {
        const bool active=active_deadline_ && now>=*active_deadline_;
        const auto deadline=active ? *active_deadline_ : drive_->deadline;
        inhibit();
        expiry_fenced_ = true;
        active_deadline_.reset();
        return {TxAction::InputExpired, {}, deadline, active?"ACTIVE":"QUEUED"};
    }
    if (heartbeat_due) return {TxAction::Heartbeat, {}};
    if (!normal_.empty()) {
        auto packet = std::move(normal_.front());
        normal_.pop_front();
        if (packet.kind == TxKind::Enable && now >= packet.deadline) {
            inhibit();
            expiry_fenced_ = true;
            active_deadline_.reset();
            return {TxAction::InputExpired, {}, packet.deadline, "ENABLE"};
        }
        return {TxAction::Packet, std::move(packet)};
    }
    if (drive_) return take(drive_);
    return {};
}
void TxScheduler::sent(const TxPacket& packet, Clock::time_point at) {
    if (packet.kind == TxKind::Stop) last_stop_sent_=at;
    if (packet.kind == TxKind::Enable) enable_sent_ = true;
    if (packet.kind == TxKind::Nonzero) active_deadline_ = packet.deadline;
    if (packet.kind == TxKind::Zero || packet.kind == TxKind::Neutral ||
        packet.kind == TxKind::Stop || packet.kind == TxKind::Disable) active_deadline_.reset();
    if (packet.kind == TxKind::Stop || packet.kind == TxKind::Disable) enable_sent_ = false;
}
TxScheduler::Clock::time_point TxScheduler::wakeBy(Clock::time_point heartbeat) const {
    if (active_deadline_) heartbeat = std::min(heartbeat, *active_deadline_);
    if (drive_) heartbeat = std::min(heartbeat, drive_->deadline);
    return heartbeat;
}
}

#pragma once
#include "../../logger/cpp/outbox.hpp"

namespace yorik::ssm {
// Current SSM is deny-only. A changed reason never means clearance of
// propulsion or a confirmed physical response. Record only semantic changes.
enum class RestrictionCause { SdhUnavailable, ObservationsIncomplete, HardwareUnqualified };
class LoggerEvents {
public:
    explicit LoggerEvents(logger::Sink* sink=nullptr) noexcept:sink_(sink){}
    void observe(RestrictionCause cause,bool sch_ack,std::uint64_t now) noexcept {
        if(!sink_||(seen_&&cause==cause_&&sch_ack==ack_))return;
        const char* reason=cause==RestrictionCause::SdhUnavailable?"SDH_UNAVAILABLE":
            cause==RestrictionCause::ObservationsIncomplete?"OBSERVATIONS_INCOMPLETE":"HARDWARE_UNQUALIFIED";
        const bool degraded=cause!=RestrictionCause::HardwareUnqualified;
        if(!seen_||cause!=cause_)sink_->offer({now,degraded?logger::Severity::Critical:logger::Severity::Notice,
            logger::Phase::Observed,logger::Role::System,"SSM_RESTRICTION_REASON",reason});
        if(!seen_||sch_ack!=ack_)sink_->offer({now,sch_ack?logger::Severity::Notice:logger::Severity::Critical,
            sch_ack?logger::Phase::Observed:logger::Phase::Uncertain,logger::Role::System,
            "SSM_RESTRICTION_DELIVERY",sch_ack?"SCH_RESTRICTION_CONFIRMED":"SCH_RESTRICTION_UNCONFIRMED"});
        seen_=true;cause_=cause;ack_=sch_ack;
    }
private:
    logger::Sink* sink_;
    bool seen_=false,ack_=false;
    RestrictionCause cause_=RestrictionCause::SdhUnavailable;
};
} // namespace yorik::ssm

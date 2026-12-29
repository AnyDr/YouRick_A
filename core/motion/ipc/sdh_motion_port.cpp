#include "sdh_motion_port.hpp"
#include "registry.hpp"
#include "sdh_state_v1.pb.h"
#include <utility>

namespace yorik::motion {
namespace sw=sdh::v1;
namespace {
constexpr int timeout=50; // separate telemetry worker, NOT a control-loop budget
void check_grant(const SdhMotionGrant& g) {
    if (!g.access.owner || !g.access.group || !ycl::valid_id(g.generation) ||
        !ycl::valid_id(g.battery_epoch) || !ycl::valid_id(g.velocity_epoch) ||
        g.battery_epoch==g.velocity_epoch || g.generation==g.battery_epoch ||
        g.generation==g.velocity_epoch) throw ycl::Error("MOTION_SDH_GRANT");
}
// Conservative conversion of local steady measurement into same-boot Linux
// monotonic time. No timestamp synthesized for unavailable/stale values.
std::uint64_t measured(Clock::time_point at) {
    const auto ns=ycl::monotonic_ns();const auto after=Clock::now();
    if (!ns || at==Clock::time_point{} || at>after) return 0;
    const auto age=std::chrono::duration_cast<std::chrono::nanoseconds>(after-at).count();
    return age<0 || static_cast<std::uint64_t>(age)>=ns?0:ns-static_cast<std::uint64_t>(age);
}
void sample(sw::Publication& p,const char* id,std::optional<double> value,
            std::uint64_t stamp,sw::Provenance provenance) {
    auto* s=p.add_samples();s->set_id(id);
    if (value && stamp) {
        s->set_validity(sw::VALID);s->set_provenance(provenance);
        s->mutable_value()->set_real(*value);s->set_measurement_monotonic_ns(stamp);
    } else s->set_validity(sw::UNAVAILABLE);
}
class Port final:public TelemetryPort {
    const SdhMotionGrant grant_;
    sdh::Registry registry_;
    ycl::LocalDealer dealer_;
    std::uint64_t battery_seq_=0,velocity_seq_=0;
public:
    explicit Port(SdhMotionGrant grant):grant_(std::move(grant)),
        dealer_(grant_.writer_path,grant_.access) {
        auto check=[&](const char* id,const char* unit,int interval) {
            const auto& d=registry_.at(id);
            if(d.owner!=telemetry::owner || d.type!=sdh::DataType::Float ||
               !d.unit || *d.unit!=unit || d.update_policy!=sdh::UpdatePolicy::Periodic ||
               d.update_interval_ms!=static_cast<std::uint64_t>(interval))
                throw ycl::Error("MOTION_SDH_REGISTRY");
        };
        check(telemetry::battery_id,"%",telemetry::battery_ms);
        check(telemetry::velocity_ids[0],"m/s",telemetry::velocity_ms);
        check(telemetry::velocity_ids[1],"m/s",telemetry::velocity_ms);
        check(telemetry::velocity_ids[2],"°/s",telemetry::velocity_ms);
    }
    void publish(TelemetryGroup group,const MotionTelemetry& value) override {
        const auto t=current_telemetry(value,Clock::now());
        const bool battery=group==TelemetryGroup::Battery;
        auto& seq=battery?battery_seq_:velocity_seq_;
        if(seq>=sdh::max_safe_integer) throw ycl::Error("MOTION_SDH_SEQUENCE");
        sw::Request request;
        *request.mutable_header()=ycl::make_request_header(
            battery?grant_.battery_epoch:grant_.velocity_epoch,timeout,grant_.generation);
        auto* p=request.mutable_publication();p->set_registry_revision(registry_.revision());
        p->set_sequence(++seq);
        if (battery) {
            sample(*p,telemetry::battery_id,t.battery?std::optional<double>(t.battery->value.soc_percent):std::nullopt,
                t.battery?measured(t.battery->measured):0,sw::REPORTED);
        } else {
            const auto stamp=t.velocity?measured(t.velocity->measured):0;
            const auto v=t.velocity?std::optional<Twist>(t.velocity->value):std::nullopt;
            sample(*p,telemetry::velocity_ids[0],v?std::optional<double>(v->vx):std::nullopt,stamp,sw::CALCULATED);
            sample(*p,telemetry::velocity_ids[1],v?std::optional<double>(v->vy):std::nullopt,stamp,sw::CALCULATED);
            sample(*p,telemetry::velocity_ids[2],v?std::optional<double>(v->yaw):std::nullopt,stamp,sw::CALCULATED);
        }
        std::string bytes;
        if(!request.SerializeToString(&bytes)||bytes.size()>ycl::max_message_bytes)
            throw ycl::Error("MOTION_SDH_ENCODING");
        sw::Reply reply;
        if(!reply.ParseFromString(dealer_.exchange(bytes,timeout))||!reply.has_header())
            throw ycl::Error("MOTION_SDH_REPLY");
        ycl::validate_reply_header(reply.header(),request.header());
        if(reply.header().result()!=ycl::v1::OK || !reply.has_receipt() ||
           reply.receipt().skipped_sequences()!=0 || ycl::monotonic_ns()>=request.header().deadline_monotonic_ns())
            throw ycl::Error("MOTION_SDH_PUBLICATION_UNCONFIRMED");
    }
};
}
TelemetryPump::Factory make_sdh_motion_port(SdhMotionGrant grant) {
    check_grant(grant);
    return [grant=std::move(grant)]{return std::make_unique<Port>(grant);};
}
}

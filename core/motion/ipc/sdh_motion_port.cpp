#include "sdh_motion_port.hpp"
#include "registry.hpp"
#include "wire_value.hpp"
#include "telemetry_samples.hpp"
#include "sdh_state_v1.pb.h"
#include <utility>
#include <set>
#include <string_view>

namespace yorik::motion {
namespace sw=sdh::v1;
namespace {
constexpr int timeout=50; // separate telemetry worker, NOT a control-loop budget
void check_grant(const SdhMotionGrant& g) {
    if (!g.access.owner || !g.access.group || !ycl::valid_id(g.generation))
        throw ycl::Error("MOTION_SDH_GRANT");
    std::set<std::string> unique{g.generation};
    for (const auto& epoch:g.epochs)
        if (!ycl::valid_id(epoch) || !unique.insert(epoch).second) throw ycl::Error("MOTION_SDH_GRANT");
}
// Conservative conversion of local steady measurement into same-boot Linux
// monotonic time. No timestamp synthesized for unavailable/stale values.
std::uint64_t measured(Clock::time_point at) {
    const auto ns=ycl::monotonic_ns();const auto after=Clock::now();
    if (!ns || at==Clock::time_point{} || at>after) return 0;
    const auto age=std::chrono::duration_cast<std::chrono::nanoseconds>(after-at).count();
    return age<0 || static_cast<std::uint64_t>(age)>=ns?0:ns-static_cast<std::uint64_t>(age);
}
void sample(sw::Publication& p,const telemetry::PublicationSample& input) {
    auto* s=p.add_samples();s->set_id(input.id);
    const auto stamp=measured(input.measured);
    if (!input.value.absent() && stamp && input.provenance) {
        s->set_validity(sw::VALID);
        s->set_provenance(*input.provenance==sdh::Provenance::Calculated?sw::CALCULATED:sw::REPORTED);
        sdh::encode_wire_value(input.value,s->mutable_value());
        s->set_measurement_monotonic_ns(stamp);
    } else s->set_validity(sw::UNAVAILABLE);
}
class Port final:public TelemetryPort {
    const SdhMotionGrant grant_;
    sdh::Registry registry_;
    ycl::LocalDealer dealer_;
    std::array<std::uint64_t,telemetry::groups.size()> sequences_{};
public:
    explicit Port(SdhMotionGrant grant):grant_(std::move(grant)),
        dealer_(grant_.writer_path,grant_.access) {
        for (const auto& group:telemetry::groups) {
            for (std::size_t i=0;i<group.count;++i) {
                const auto& field=group.fields[i];
                const auto& d=registry_.at(field.id);
                if (d.owner!=telemetry::owner ||
                    d.type!=(field.unit?sdh::DataType::Float:sdh::DataType::Object) ||
                    d.unit!=(field.unit?std::optional<std::string>(field.unit):std::nullopt) ||
                    d.update_policy!=sdh::UpdatePolicy::Periodic ||
                    d.update_interval_ms!=static_cast<std::uint64_t>(group.interval_ms) ||
                    d.freshness_limit_ms!=static_cast<std::uint64_t>(group.interval_ms*3))
                    throw ycl::Error("MOTION_SDH_REGISTRY");
            }
        }
    }
    void publish(TelemetryGroup group,const MotionTelemetry& value) override {
        const auto t=current_telemetry(value,Clock::now());
        const auto index=static_cast<std::size_t>(group);
        if (index>=telemetry::groups.size() || telemetry::groups[index].kind!=group)
            throw ycl::Error("MOTION_SDH_GROUP");
        auto& seq=sequences_[index];
        if(seq>=sdh::max_safe_integer) throw ycl::Error("MOTION_SDH_SEQUENCE");
        sw::Request request;
        *request.mutable_header()=ycl::make_request_header(
            grant_.epochs[index],timeout,grant_.generation);
        auto* p=request.mutable_publication();p->set_registry_revision(registry_.revision());
        p->set_sequence(++seq);
        const auto samples=telemetry::group_samples(group,t);
        const auto& spec=telemetry::groups[index];
        if (samples.size()!=spec.count) throw ycl::Error("MOTION_SDH_GROUP");
        for (std::size_t i=0;i<samples.size();++i) {
            if (std::string_view(samples[i].id)!=spec.fields[i].id) throw ycl::Error("MOTION_SDH_GROUP");
            sample(*p,samples[i]);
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

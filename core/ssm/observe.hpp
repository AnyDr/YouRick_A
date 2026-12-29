#pragma once
#include "assessment.hpp"
#include "protocol.hpp"
#include "sdh_state_v1.pb.h"

namespace yorik::ssm {
using ObservationKey = std::map<std::string,std::string>;
struct Observation {
    Assessment result;
    std::string generation;
    std::uint64_t version;
    ObservationKey key;
};
// Only evidence actually used by this assessment can wake it. Keep epoch,
// validity, sample sequence, value and timestamps, but not derived ages which
// advance on every snapshot. SDH freshness expiry changes record validity.
inline ObservationKey observation_key(const sdh::v1::Snapshot& snapshot,
                                      const std::map<std::string,std::string>& sources) {
    ObservationKey key;
    for (const auto& r : snapshot.records()) {
        if (!sources.count(r.id())) continue;
        auto evidence=r;
        evidence.clear_age_ms();
        evidence.clear_received_age_ms();
        if (!key.emplace(r.id(),evidence.SerializeAsString()).second)
            throw ycl::Error("SSM_DUPLICATE_OBSERVATION");
    }
    if (key.size()!=sources.size()) throw ycl::Error("SSM_INCOMPLETE_OBSERVATIONS");
    return key;
}
inline Observation read_assessment(const sdh::Registry& registry, ycl::LocalDealer& reader,
                                    int timeout_ms, std::optional<std::string> expected = std::nullopt) {
    namespace wire = sdh::v1;
        wire::Request request;
        *request.mutable_header() = ycl::make_request_header(ycl::uuid4(), timeout_ms, expected);
        request.mutable_snapshot()->set_registry_revision(registry.revision());
        std::string bytes;
        if (!request.SerializeToString(&bytes)) throw ycl::Error("REQUEST_ENCODING");
        wire::Reply reply;
        if (!reply.ParseFromString(reader.exchange(bytes,timeout_ms)) || !reply.has_header())
            throw ycl::Error("INVALID_SNAPSHOT_REPLY");
        ycl::validate_reply_header(reply.header(),request.header());
        if (ycl::monotonic_ns() > request.header().deadline_monotonic_ns() ||
            reply.header().result() != ycl::v1::OK || !reply.has_snapshot())
            throw ycl::Error("SNAPSHOT_UNCONFIRMED");
        const auto& snapshot = reply.snapshot();
        if (snapshot.schema_version() != 1 || snapshot.generation() != reply.header().worker_generation() ||
            !ycl::valid_id(snapshot.generation())) throw ycl::Error("SNAPSHOT_IDENTITY");
        std::vector<ssm::Evidence> evidence;
        for (const auto& r : snapshot.records()) {
            ssm::Evidence e;
            e.id = r.id(); e.producer = r.producer();
            e.valid_live_observation = r.validity() == wire::VALID && r.source() == wire::LIVE &&
                (r.provenance() == wire::MEASURED || r.provenance() == wire::CALCULATED ||
                 r.provenance() == wire::REPORTED) && r.has_value() &&
                r.value().kind_case() != wire::Value::KIND_NOT_SET &&
                r.value().kind_case() != wire::Value::kNullValue &&
                ycl::valid_id(r.producer_generation()) && r.has_producer_sequence() &&
                r.producer_sequence() > 0 && r.has_received_utc_ns() &&
                (e.id!="motion.propulsion.status" || r.provenance()==wire::REPORTED);
            if (r.has_received_age_ms()) e.received_age_ms = r.received_age_ms();
            if (r.has_age_ms()) e.measurement_age_ms = r.age_ms();
            if (e.valid_live_observation && (e.id=="camera.cam01.status" || e.id=="storage.service.status" ||
                    e.id=="motion.propulsion.status")) {
                // Only the fields used for this target assessment; SDH has
                // already validated the complete published object.
                if (r.value().has_object()) {
                    sdh::Value::Object fields;
                    bool valid=true;
                    for (const auto& entry : r.value().object().entries()) {
                        const auto& v=entry.value();
                        sdh::Value value;
                        if (v.has_text()) value.data=v.text();
                        else if (v.has_boolean()) value.data=v.boolean();
                        else if (v.has_integer()) value.data=static_cast<std::int64_t>(v.integer());
                        else if (!(v.has_null_value() && v.null_value())) {
                            if (entry.key()=="state" || entry.key()=="error_code" || entry.key()=="owns_device" ||
                                entry.key()=="writer_ready" || entry.key()=="writable" || entry.key()=="unresolved_count" ||
                                entry.key()=="phase" || entry.key()=="fault" || entry.key()=="running" ||
                                entry.key()=="feedback_ready" || entry.key()=="esc_fresh" ||
                                entry.key()=="battery_fresh" || entry.key()=="encoder_valid") valid=false;
                            continue;
                        }
                        if (!fields.emplace(entry.key(),std::move(value)).second) valid=false;
                    }
                    e.diagnostic_ready=valid && ssm::diagnostic_ready(e.id,sdh::Value{fields});
                    e.storage_settled=valid && e.id=="storage.service.status" && ssm::storage_settled(sdh::Value{fields});
                }
            }
            evidence.push_back(std::move(e));
        }
        auto result = ssm::assess(registry,snapshot.store_mode()==wire::LIVE,
            snapshot.registry_revision(),snapshot.publication_monotonic_ns(),
            ycl::monotonic_ns(),evidence);
        return {result,snapshot.generation(),snapshot.version(),
                observation_key(snapshot,relevant_sources(registry))};
}
}

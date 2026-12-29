#include "assessment.hpp"
#include "groups.hpp"
#include <iostream>
#include <stdexcept>

int main() {
    using namespace yorik;
    using ssm::Coverage;
    const sdh::Registry registry;
    std::vector<ssm::Evidence> rows;
    for (const auto& group : system_monitor::groups(registry)) {
        if (group.kind==system_monitor::Group::Profile) continue;
        for (const auto& id : group.ids) rows.push_back({id,group.producer,true,0,std::nullopt});
    }
    const std::uint64_t publication=1000000000;
    auto check = [](bool pass) { if (!pass) throw std::runtime_error("SSM invariant violated"); };
    auto evaluate = [&](const auto& evidence, bool live=true, std::uint64_t delay=0) {
        auto result=ssm::assess(registry,live,registry.revision(),publication,publication+delay,evidence);
        check(!result.physical_execution_allowed());
        return result;
    };
    auto a=evaluate(rows);
    check(a.coverage==Coverage::Current && a.current==rows.size() &&
          a.unknown_measurement_age==rows.size());
    check(rows.size()==15 && ssm::observation_sources(registry).size()==rows.size());
    check(!ssm::observation_sources(registry).count("network.profile"));
    auto with_profile=rows; with_profile.push_back({"network.profile","network.management.profile",false,0,std::nullopt});
    check(ssm::same_coverage(a,evaluate(with_profile)));
    check(!ssm::observation_sources(registry).count("system.safety.status"));
    check(!ssm::observation_sources(registry).count("robot.program.status"));
    check(ssm::same_coverage(a,evaluate(rows)));
    auto known=rows;
    known.front().measurement_age_ms=0;
    check(!ssm::same_coverage(a,evaluate(known)));
    check(evaluate(rows,false).coverage==Coverage::Unknown);
    check(evaluate(std::vector<ssm::Evidence>{}).coverage==Coverage::Unknown);
    auto invalid=rows; invalid.front().valid_live_observation=false;
    check(evaluate(invalid).coverage==Coverage::Partial);
    invalid=rows; invalid.front().producer="wrong";
    check(evaluate(invalid).coverage==Coverage::Partial);
    invalid=rows; invalid.front().received_age_ms.reset();
    check(evaluate(invalid).coverage==Coverage::Partial);
    invalid=rows; invalid.front().measurement_age_ms=1000000;
    check(evaluate(invalid).coverage==Coverage::Partial);
    invalid=rows; invalid.push_back(rows.front());
    check(evaluate(invalid).coverage==Coverage::Unknown);
    check(evaluate(rows,true,1000000000000ULL).coverage==Coverage::Unknown);
    check(ssm::assess(registry,true,registry.revision()+1,publication,publication,rows).coverage==Coverage::Unknown);
    check(ssm::assess(registry,true,registry.revision(),publication,publication-1,rows).coverage==Coverage::Unknown);
    using sdh::Value;
    const auto camera=Value{Value::Object{{"state",Value{std::string("READY")}},
        {"owns_device",Value{true}},{"capture_ready",Value{false}},{"error_code",Value{}}}};
    const auto storage=Value{Value::Object{{"state",Value{std::string("READY")}},
        {"writer_ready",Value{true}},{"writable",Value{true}},{"error_code",Value{}}}};
    check(ssm::diagnostic_ready("camera.cam01.status",camera));
    check(ssm::diagnostic_ready("storage.service.status",storage));
    check(!ssm::storage_settled(storage)); // N/A is not zero
    auto settled=storage;
    auto& fields=std::get<Value::Object>(settled.data);
    fields["unresolved_count"]=Value{std::int64_t(0)};
    check(ssm::storage_settled(settled));
    fields["unresolved_count"]=Value{std::int64_t(1)};
    check(!ssm::storage_settled(settled));
    fields["unresolved_count"]=Value{true};
    check(!ssm::storage_settled(settled));
    check(!ssm::diagnostic_ready("camera.cam02.status",camera));
    auto bad=storage; std::get<Value::Object>(bad.data)["writable"]=Value{};
    check(!ssm::diagnostic_ready("storage.service.status",bad));
    bad=camera; std::get<Value::Object>(bad.data)["error_code"]=Value{std::string("AF_FAILED")};
    check(!ssm::diagnostic_ready("camera.cam01.status",bad));
    if (registry.entries().count("camera.cam01.status")) {
        check(ssm::relevant_sources(registry).size()==rows.size()+2+registry.entries().count("motion.propulsion.status"));
        // No unrelated OS coverage requirement; the scoped decision must not
        // change the original coverage or global physical restriction.
        std::vector<ssm::Evidence> peripherals{
            {"camera.cam01.status","vision.camera.cam01",true,10,20,true},
            {"storage.service.status","storage.service.status",true,10,100,true}};
        peripherals[1].storage_settled=true;
        auto scoped=evaluate(peripherals);
        check(scoped.storage_settled_observation==publication-101000000ULL && scoped.storage_settled_until==publication+2899000000ULL);
        check(!evaluate(peripherals,true,2900000000ULL).storage_settled_until);
        check(scoped.coverage==Coverage::Unknown && scoped.capture_evidence_until==publication+2899000000ULL);
        check(!evaluate(peripherals,false).capture_evidence_until);
        check(!evaluate(peripherals,true,2900000000ULL).capture_evidence_until);
        auto denied=peripherals; denied[0].measurement_age_ms.reset();
        check(!evaluate(denied).capture_evidence_until);
        denied=peripherals; denied[1].producer="wrong";
        check(!evaluate(denied).capture_evidence_until);
        denied=peripherals; denied[0].diagnostic_ready=false;
        check(!evaluate(denied).capture_evidence_until);
        denied=peripherals; denied.push_back(denied[0]);
        check(!evaluate(denied).capture_evidence_until);
        check(!ssm::same_coverage(scoped,evaluate(denied)));
    }
    if (registry.entries().count("motion.propulsion.status")) {
        const std::string id="motion.propulsion.status";
        Value status{Value::Object{
            {"phase",Value{std::string("IDLE")}}, {"fault",Value{std::string("NONE")}},
            {"running",Value{true}}, {"feedback_ready",Value{true}},
            {"esc_fresh",Value{true}}, {"battery_fresh",Value{true}},
            {"encoder_valid",Value{true}}, {"stop_observed",Value{false}}}};
        check(ssm::relevant_sources(registry).at(id)=="motion.propulsion.diagnostics");
        check(!ssm::observation_sources(registry).count(id));
        for (auto phase : {"IDLE","ENABLING","ARMED","FAULT","OFFLINE","WAITING_FEEDBACK","STOPPING","CLOSED","UNKNOWN"}) {
            auto copy=status;
            std::get<Value::Object>(copy.data)["phase"]=Value{std::string(phase)};
            const std::string p=phase;
            check(ssm::diagnostic_ready(id,copy)==(p=="IDLE"||p=="ENABLING"||p=="ARMED"));
        }
        for (auto field : {"running","feedback_ready","esc_fresh","battery_fresh","encoder_valid"}) {
            auto copy=status;
            auto& obj=std::get<Value::Object>(copy.data);
            obj[field]=Value{false}; check(!ssm::diagnostic_ready(id,copy));
            obj[field]=Value{std::int64_t(1)}; check(!ssm::diagnostic_ready(id,copy));
            obj.erase(field); check(!ssm::diagnostic_ready(id,copy));
        }
        auto failed=status;
        std::get<Value::Object>(failed.data)["fault"]=Value{std::string("TRANSPORT")};
        check(!ssm::diagnostic_ready(id,failed));
        std::vector<ssm::Evidence> motion{{id,"motion.propulsion.diagnostics",true,10,100,ssm::diagnostic_ready(id,status)}};
        auto scoped=evaluate(motion);
        const auto deadline=publication+2899000000ULL;
        check(scoped.coverage==Coverage::Unknown && scoped.motion_evidence_until==deadline);
        check(!scoped.capture_evidence_until && !scoped.storage_settled_until);
        check(evaluate(motion,true,2898000000ULL).motion_evidence_until==deadline);
        check(!evaluate(motion,true,2899000000ULL).motion_evidence_until);
        check(!evaluate(motion,false).motion_evidence_until);
        auto denied=motion; denied[0].producer="wrong";
        check(!evaluate(denied).motion_evidence_until);
        denied=motion; denied[0].measurement_age_ms.reset();
        check(!evaluate(denied).motion_evidence_until);
        denied=motion; denied[0].received_age_ms.reset();
        check(!evaluate(denied).motion_evidence_until);
        denied=motion; denied[0].received_age_ms=3000;
        check(!evaluate(denied).motion_evidence_until);
        denied=motion; denied[0].valid_live_observation=false;
        check(!evaluate(denied).motion_evidence_until);
        denied=motion; denied[0].diagnostic_ready=false;
        check(!evaluate(denied).motion_evidence_until);
        check(!ssm::same_coverage(scoped,evaluate(denied)));
        denied=motion; denied.push_back(motion[0]);
        check(!evaluate(denied).motion_evidence_until);
        std::cout << "SSM_SCOPED_MOTION_EVIDENCE PASS\n";
    }
    std::cout << "SSM_OBSERVATION_COVERAGE_FAIL_CLOSED PASS\n";
}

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
    std::cout << "SSM_OBSERVATION_COVERAGE_FAIL_CLOSED PASS\n";
}

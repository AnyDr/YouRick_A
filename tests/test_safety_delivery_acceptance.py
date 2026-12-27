"""Nonprivileged measurement/acceptance rules. No native or WSS PASS inferred."""
from copy import deepcopy
from types import SimpleNamespace
import unittest

from deployment.sch import accept_safety_delivery as test


CURRENT = {"health":"UNKNOWN","coverage":"CURRENT","reason":"HARDWARE_UNQUALIFIED",
           "current":13,"expected":13,"unknown_measurement_age":13,
           "physical_execution_allowed":False,"sch_ack":True}
LOST = test.lost_observations(CURRENT)


def fixture(value, start):
    rows = {}
    events = []
    for i in range(5):
        key = f"receipt-{i}"
        receipt = start + 10_000_000 + i*1_000_000_000
        rows[key] = {"key":key,"seq":i+1,"earliest_ns":receipt-999_999,
                     "latest_ns":receipt,"value":value}
        record = {"received_time":key}
        if i==0:
            record["value"] = value
        events.append({"kind":"state.delta" if i==0 else "state.event",
                       "ns":receipt+10_000_000,"record":record})
    phase = {"start_ns":start,"end_ns":start+4_600_000_000,"target":"receipt-0","native":rows}
    return phase,events


def five_peer_fixture():
    loss,le = fixture(LOST,10_000_000_000)
    recovery,re = fixture(CURRENT,20_000_000_000)
    other = [(loss["start_ns"]+1,"computing")]
    other += [(recovery["start_ns"]+n*1_000_000,"computing") for n in (1,2)]
    other += [(phase["start_ns"]+n*1_000_000_000,"program") for phase in (loss,recovery) for n in (1,2,3)]
    report = {r:deepcopy({"events":le+re,
                         "other":[(stamp,group) for stamp,group in other
                                  if group!="program" or test.program_allowed(r)],
                         "initial":CURRENT}) for r in test.ROLES}
    return report,{"loss":loss,"recovery":recovery}


class SafetyAcceptanceTests(unittest.TestCase):
    def test_native_receipt_floor_and_identity(self):
        class Value:
            def __init__(self,key,value):
                self.key,self.value = key,value
                self.kind = {str:"text",bool:"boolean",int:"integer"}[type(value)]
                setattr(self,self.kind,value)
            def WhichOneof(self,_):
                return self.kind
        wire = SimpleNamespace(LIVE=1,VALID=2,CALCULATED=3)
        obj = SimpleNamespace(entries=[SimpleNamespace(key=k,value=Value(k,v)) for k,v in CURRENT.items()])
        record = SimpleNamespace(id=test.SAFETY,source=1,validity=2,provenance=3,
            producer="system.safety.monitor",producer_generation="ssm",producer_sequence=7,
            received_utc_ns=1_000_000_000,received_age_ms=12,age_ms=13,
            HasField=lambda _:True,value=SimpleNamespace(WhichOneof=lambda _:"object",object=obj))
        snapshot = SimpleNamespace(generation="sdh",records=[record],publication_monotonic_ns=5_000_000_000)
        row = test.native_sample(snapshot,"sdh","ssm",wire)
        self.assertEqual(row["latest_ns"],4_988_000_000)
        self.assertEqual(row["earliest_ns"],4_987_000_001)
        self.assertEqual(row["key"],"1970-01-01T00:00:01+00:00")
        self.assertEqual(row["value"],CURRENT)
        with self.assertRaisesRegex(RuntimeError,"generation changed"):
            test.native_sample(snapshot,"other","ssm",wire)
        with self.assertRaisesRegex(RuntimeError,"epoch/freshness"):
            test.native_sample(snapshot,"sdh","other",wire)
        record.received_age_ms=3000
        with self.assertRaisesRegex(RuntimeError,"epoch/freshness"):
            test.native_sample(snapshot,"sdh","ssm",wire)

    def test_no_physical_permission_or_fake_coverage(self):
        for changed in ({"physical_execution_allowed":True},{"sch_ack":False},
                        {"coverage":"PARTIAL"},{"reason":"SDH_UNAVAILABLE"}):
            with self.assertRaises(RuntimeError):
                test.safety_value({**CURRENT,**changed})
        with self.assertRaisesRegex(RuntimeError,"No live observation"):
            test.lost_observations(LOST)

    def test_five_peer_loss_and_recovery(self):
        report,phases = five_peer_fixture()
        result = test.verify_results(report,phases,CURRENT)
        self.assertEqual(result["samples"],10)
        self.assertAlmostEqual(result["p99_ms_upper"],11.0,places=3)
        self.assertTrue(result["within_proposed_100ms"])
        self.assertEqual(len(result["phases"]["loss"]),5)

    def test_program_state_role_scope(self):
        self.assertEqual({r for r in test.ROLES if test.program_allowed(r)}, {"Inspector","Developer"})
        with self.assertRaisesRegex(RuntimeError,"Unknown acceptance peer"):
            test.program_allowed("unknown")

    def test_observer_program_leak_and_controller_missing_traffic_rejected(self):
        report,phases = five_peer_fixture()
        report["Observer1"]["other"].append((phases["loss"]["start_ns"]+1,"program"))
        with self.assertRaisesRegex(RuntimeError,"forbidden Program traffic"):
            test.verify_results(report,phases,CURRENT)
        report,phases=five_peer_fixture()
        report["Developer"]["other"]=[(stamp,group) for stamp,group in report["Developer"]["other"]
                                      if group!="program"]
        with self.assertRaisesRegex(RuntimeError,"missing concurrent Program"):
            test.verify_results(report,phases,CURRENT)

    def test_later_equal_value_not_original_delta(self):
        report,phases = five_peer_fixture()
        report["Observer2"]["events"][0]["record"]["received_time"]="receipt-1"
        with self.assertRaisesRegex(RuntimeError,"not correlated"):
            test.verify_results(report,phases,CURRENT)

    def test_duplicate_freshness_not_accepted(self):
        report,phases = five_peer_fixture()
        report["Observer1"]["events"][2]["record"]["received_time"]="receipt-1"
        with self.assertRaisesRegex(RuntimeError,"repeated/old"):
            test.verify_results(report,phases,CURRENT)

    def test_missing_freshness_and_traffic_not_accepted(self):
        report,phases = five_peer_fixture()
        report["Inspector"]["events"] = report["Inspector"]["events"][:2]+report["Inspector"]["events"][5:]
        with self.assertRaisesRegex(RuntimeError,"insufficient independent"):
            test.verify_results(report,phases,CURRENT)
        report,phases = five_peer_fixture()
        report["Developer"]["other"] = []
        with self.assertRaisesRegex(RuntimeError,"missing concurrent"):
            test.verify_results(report,phases,CURRENT)

    def test_late_delivery_requires_timing_review(self):
        report,phases = five_peer_fixture()
        report["Observer3"]["events"][0]["ns"] += 200_000_000
        result=test.verify_results(report,phases,CURRENT)
        self.assertFalse(result["within_proposed_100ms"])
        self.assertGreater(result["p99_ms_upper"],100)

    def test_stale_gap_and_false_semantic_delta(self):
        phase,events = fixture(LOST,10_000_000_000)
        phase["end_ns"] += 3_000_000_000
        with self.assertRaisesRegex(RuntimeError,"freshness deadline"):
            test.phase_result(events,phase,"Inspector")
        phase,events=fixture(LOST,10_000_000_000)
        events[2]["kind"]="state.delta"
        events[2]["record"]["value"]=CURRENT
        with self.assertRaisesRegex(RuntimeError,"unexpected semantic delta"):
            test.phase_result(events,phase,"Inspector")


if __name__=="__main__":
    unittest.main()

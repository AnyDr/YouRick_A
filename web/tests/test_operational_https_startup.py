"""Registry 8 operational acceptance contract, without devices/services/PINs."""
from io import BytesIO
import json
import unittest

from deployment.sch.accept_https import http_startup_ready, required_record


def snapshot(group, records, generation="current"):
    return {"group":group,"registry_revision":8,"preview_generation":generation,"records":records}


class FakeClient:
    def __init__(self):
        self.calls = []
        self.bodies = {
            "computing":snapshot("computing",[{"id":"system.cpu.utilization", "source":"LIVE",
                                             "validity":"VALID","value":12.5}]),
            "safety":snapshot("safety",[{"id":"system.safety.status","source":"LIVE",
                                        "validity":"VALID","producer":"system.safety.monitor",
                                        "value":{"health":"UNKNOWN","physical_execution_allowed":False,
                                                 "sch_ack":True}}]),
        }
        self.status = {}

    def open(self, path):
        prefix = "/api/v1/development/data/snapshot/"
        assert path.startswith(prefix)
        group = path.removeprefix(prefix)
        self.calls.append(group)
        response = BytesIO(json.dumps(self.bodies[group]).encode())
        response.code = self.status.get(group, 200)
        return response


class OperationalStartupTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_contract_separate_groups(self):
        client = FakeClient()
        self.assertTrue(await http_startup_ready(client))
        self.assertEqual(client.calls,["computing","safety"])

    async def test_unavailable_safety_does_not_confirm_readiness(self):
        client = FakeClient()
        client.status["safety"] = 503
        self.assertFalse(await http_startup_ready(client))
        client.status["safety"] = 200
        client.bodies["safety"]["records"][0]["validity"] = "STALE"
        self.assertFalse(await http_startup_ready(client))

    async def test_missing_safety_is_explicit_contract_failure(self):
        client = FakeClient()
        client.bodies["safety"]["records"].clear()
        with self.assertRaisesRegex(AssertionError,"safety/system.safety.status record; got 0"):
            await http_startup_ready(client)

    async def test_mixed_generations_fail_closed(self):
        client = FakeClient()
        client.bodies["safety"]["preview_generation"] = "different"
        with self.assertRaisesRegex(AssertionError,"Web generation changed"):
            await http_startup_ready(client)

    def test_duplicate_record_fails_with_exact_group_and_id(self):
        data = {"id":"network.profile"}
        with self.assertRaisesRegex(AssertionError,"network_profile/network.profile record; got 2"):
            required_record([snapshot("network_profile",[data,data])],"network_profile","network.profile")


if __name__ == "__main__":
    unittest.main()

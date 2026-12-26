"""No target systemd or persistent changes in these operational endpoint checks."""
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"deployment/sch"))
from common import endpoint_env
from runtime import Endpoint


class CutoverTests(unittest.TestCase):
    def test_only_verified_endpoint_accepted(self):
        values={"YORIK_PREVIEW_HOST":"192.168.10.1","YORIK_PREVIEW_ORIGIN":"https://192.168.10.1:8000",
                "YORIK_PREVIEW_NETWORK":"192.168.10.0/24"}
        raw="".join(f"{key}={value}\n" for key,value in values.items())
        self.assertEqual(endpoint_env(raw), values)
        for extra in ("YORIK_UNKNOWN=1\n","YORIK_PREVIEW_HOST=192.168.10.1\n",
                      "YORIK_MEDIA_ROOT=/home/yorick/bench\n",
                      "YORIK_PREVIEW_ISOLATED_POWER=1\n",
                      'YORIK_PREVIEW_SOCKET="ambiguous"\n'):
            with self.subTest(extra=extra),self.assertRaises(RuntimeError):
                endpoint_env(raw+extra)

    def test_exact_private_nonloopback_origin(self):
        values={"YORIK_PREVIEW_HOST":"192.168.10.1","YORIK_PREVIEW_ORIGIN":"https://192.168.10.1:8000",
                "YORIK_PREVIEW_NETWORK":"192.168.10.0/24"}
        for update in ({"YORIK_PREVIEW_ORIGIN":"https://192.168.10.1:18443"},
                       {"YORIK_PREVIEW_NETWORK":"192.168.11.0/24"},
                       {"YORIK_PREVIEW_HOST":"127.0.0.1","YORIK_PREVIEW_ORIGIN":"https://127.0.0.1:8000",
                        "YORIK_PREVIEW_NETWORK":"127.0.0.0/8"},
                       {"YORIK_PREVIEW_HOST":"8.8.8.8","YORIK_PREVIEW_ORIGIN":"https://8.8.8.8:8000",
                        "YORIK_PREVIEW_NETWORK":"8.8.8.0/24"}):
            with self.subTest(update=update),self.assertRaises(RuntimeError):
                Endpoint.parse(values|update)

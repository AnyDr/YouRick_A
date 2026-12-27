"""C6 local contract checks; no device access or system mutation."""
from pathlib import Path
from types import SimpleNamespace
import os
import stat
from unittest import TestCase
from unittest.mock import patch, Mock

from deployment.core.peripheral_runtime import (StorageConfig, Watchdog, vision_config,
                                               RESERVE, SPOOL_BUDGET)
from storage.service import SpoolAccess


class PeripheralConfigTests(TestCase):
    def setUp(self):
        self.body = {"data":"/srv/yorik-data", "spool":"/srv/yorik-spool",
                     "device":"/dev/disk/by-id/nvme-test-part2",
                     "filesystem_uuid":"aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
                     "reserve_bytes":RESERVE, "max_unsettled":2, "spool_budget_bytes":SPOOL_BUDGET}

    def test_only_pinned_nvme_and_separate_roots(self):
        self.assertEqual(StorageConfig.parse(self.body).data, Path(self.body["data"]))
        for key, value in (("device","/dev/disk/by-uuid/"+self.body["filesystem_uuid"]),
                           ("device","/dev/nvme0n1p2"), ("device","/dev/disk/by-id/usb-other-part2"),
                           ("data","/home/other"), ("spool", self.body["data"]+"/spool"),
                           ("spool","/srv/test/../other"), ("reserve_bytes",RESERVE-1),
                           ("max_unsettled",3), ("max_unsettled",True),
                           ("spool_budget_bytes",SPOOL_BUDGET+1)):
            with self.subTest(key=key, value=value), self.assertRaises(RuntimeError):
                StorageConfig.parse(dict(self.body, **{key:value}))

    def test_per_device_uuid_not_ambiguous_uuid_symlink(self):
        cfg = StorageConfig.parse(self.body)
        node = (Path("/dev/nvme0n1p2"), 123)
        props = f"ID_FS_UUID={cfg.filesystem_uuid}\nID_FS_TYPE=ext4\n"
        with patch.object(StorageConfig,"device_identity",return_value=node), \
             patch("deployment.core.peripheral_runtime.subprocess.run",return_value=SimpleNamespace(stdout=props)) as query:
            self.assertEqual(cfg.verify_uuid(),123)
            self.assertEqual(query.call_args.args[0][-1],str(node[0]))
            query.return_value.stdout = props.replace("ext4","vfat")
            with self.assertRaisesRegex(RuntimeError,"Wrong NVMe filesystem"):
                cfg.verify_uuid()

    def test_matching_uuid_does_not_authorize_wrong_mounted_device(self):
        cfg = StorageConfig.parse(self.body)
        def lstat(path):
            return SimpleNamespace(st_mode=stat.S_IFDIR|0o700, st_dev=999 if path==cfg.data else 123)
        with patch.object(StorageConfig,"device_identity",return_value=(Path("/dev/nvme0n1p2"),123)), \
             patch("deployment.core.peripheral_runtime.trusted_directory"), \
             patch.object(Path,"lstat",lstat), patch.object(Path,"resolve",lambda self,strict: self):
            with self.assertRaisesRegex(RuntimeError,"Wrong backing filesystem"):
                cfg.verify_volume()

    def test_readonly_spool_in_diagnostic_namespace_is_expected(self):
        cfg = StorageConfig.parse(self.body)
        with patch.object(StorageConfig,"device_identity",return_value=(Path("/dev/nvme0n1p2"),123)), \
             patch("deployment.core.peripheral_runtime.trusted_directory"), \
             patch.object(Path,"lstat",return_value=SimpleNamespace(st_mode=stat.S_IFDIR|0o700,st_dev=123)), \
             patch.object(Path,"resolve",lambda self,strict: self), \
             patch("deployment.core.peripheral_runtime.os.statvfs",return_value=SimpleNamespace(f_flag=os.ST_RDONLY)):
            cfg.verify_volume(spool_only=True)
            with self.assertRaisesRegex(RuntimeError,"read-only"):
                cfg.verify_volume()

    def test_camera_exact_binding(self):
        body = {"camera_id":"CAM01","provider_id":"picamera2","device_id":"/base/native"}
        self.assertEqual(vision_config(body),body)
        for key,value in (("camera_id","CAM05"),("provider_id","other"),("device_id","0")):
            with self.assertRaises(RuntimeError):
                vision_config(dict(body,**{key:value}))

    def test_spool_mode_and_distinct_uid_gid(self):
        access = SpoolAccess(101,102)
        self.assertTrue(access.file(SimpleNamespace(st_uid=101,st_gid=102,st_mode=stat.S_IFREG|0o640)))
        for uid,gid,mode in ((0,102,0o640),(101,0,0o640),(101,102,0o660),(101,102,0o644)):
            self.assertFalse(access.file(SimpleNamespace(st_uid=uid,st_gid=gid,st_mode=stat.S_IFREG|mode)))


class WatchdogTests(TestCase):
    def test_only_fresh_owner_observation_can_feed(self):
        with patch.dict(os.environ,{"NOTIFY_SOCKET":"@test","WATCHDOG_USEC":"15000000"}), \
             patch("deployment.core.peripheral_runtime.time.monotonic_ns",return_value=20_000_000_000) as now, \
             patch("deployment.core.peripheral_runtime.socket.socket") as sock:
            dog=Watchdog()
            send=sock.return_value.__enter__.return_value.sendto
            dog.progress(None,3_000_000_000)
            dog.progress(15_000_000_000,3_000_000_000)
            dog.progress(21_000_000_000,3_000_000_000)
            send.assert_not_called()
            dog.progress(19_000_000_000,3_000_000_000)
            dog.progress(20_000_000_000,3_000_000_000)
            send.assert_called_once_with(b"WATCHDOG=1","\0test")
            now.return_value=28_000_000_000
            dog.progress(27_000_000_000,3_000_000_000)
            self.assertEqual(send.call_count,2)

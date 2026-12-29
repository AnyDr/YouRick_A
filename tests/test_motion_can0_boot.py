"""No CAN I/O: test boot configuration against synthetic netlink snapshots."""
import importlib.util
from pathlib import Path
from unittest import TestCase, main, mock

spec = importlib.util.spec_from_file_location("can0_boot", Path(__file__).resolve().parents[1] / "deployment/motion/can0_boot.py")
boot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(boot)


def snapshot(up, configured):
    row = {"flags": ["UP"] if up else [], "mtu": 16, "txqlen": 128 if configured else 10}
    data = {"restart_ms": 1000 if configured else 0,
            "bittiming": {"bitrate": 1000000, "sample_point": "0.750", "sjw": 5} if configured else {}}
    return row, data


class BootTests(TestCase):
    def test_down_configure_and_verify(self):
        with mock.patch.object(boot, "inspect", side_effect=[snapshot(False, False), snapshot(False, True), snapshot(True, True)]), mock.patch.object(boot, "run") as run:
            boot.configure()
            self.assertEqual(run.call_count, 3)
            self.assertEqual(run.call_args.args, ("link", "set", "dev", "can0", "up"))

    def test_up_preserve_or_reject_without_reset(self):
        for correct in (True, False):
            with mock.patch.object(boot, "inspect", return_value=snapshot(True, correct)), mock.patch.object(boot, "run") as run:
                if correct:
                    boot.configure()
                else:
                    with self.assertRaises(RuntimeError):
                        boot.configure()
                run.assert_not_called()

    def test_failed_configuration_never_raises_link(self):
        with mock.patch.object(boot, "inspect", side_effect=[snapshot(False, False), snapshot(False, False)]), mock.patch.object(boot, "run") as run:
            with self.assertRaises(RuntimeError):
                boot.configure()
            self.assertEqual(run.call_count, 2)

    def test_wrong_device(self):
        with mock.patch.object(boot, "run", return_value='[{"ifname":"can0","parentdev":"spi1.0"}]'):
            with self.assertRaises(RuntimeError):
                boot.inspect()


if __name__ == "__main__":
    main()

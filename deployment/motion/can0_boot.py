"""One-shot root provisioning of the qualified MCP2518FD channel.

Never reset an already-UP interface, change CAN1, or transmit a CAN frame.
A mismatch is a diagnostic failure; an absent DJI peer is not a boot failure.
"""
import json
import subprocess
import time

IP = "/usr/sbin/ip"


def run(*args):
    return subprocess.check_output((IP, *args), text=True, timeout=3)


def inspect():
    rows = json.loads(run("-j", "-details", "link", "show", "dev", "can0"))
    if len(rows) != 1:
        raise RuntimeError("Unexpected CAN0 inventory")
    row = rows[0]
    info = row.get("linkinfo", {})
    data = info.get("info_data", {})
    if (row.get("ifname") != "can0" or row.get("parentbus") != "spi"
            or row.get("parentdev") != "spi0.0" or info.get("info_kind") != "can"
            or data.get("bittiming_const", {}).get("name") != "mcp251xfd"
            or data.get("clock") != 40000000):
        raise RuntimeError("Unexpected CAN0 device identity")
    return row, data


def matches(row, data):
    timing = data.get("bittiming", {})
    return (row.get("mtu") == 16 and row.get("txqlen") == 128
            and timing.get("bitrate") == 1000000
            and float(timing.get("sample_point", 0)) == 0.750
            and timing.get("sjw") == 5 and data.get("restart_ms") == 1000
            and not data.get("ctrlmode"))


def configure():
    # Bound device enumeration wait; independent of DJI power.
    for attempt in range(10):
        try:
            row, data = inspect()
            break
        except subprocess.CalledProcessError:
            if attempt == 9:
                raise
            time.sleep(.25)
    if "UP" not in row.get("flags", ()):
        run("link", "set", "dev", "can0", "type", "can", "bitrate", "1000000",
            "sample-point", "0.750", "sjw", "5", "restart-ms", "1000",
            "listen-only", "off", "loopback", "off", "fd", "off")
        run("link", "set", "dev", "can0", "txqueuelen", "128")
        row, data = inspect()
        if not matches(row, data):
            raise RuntimeError("CAN0 configuration verification failed before UP")
        run("link", "set", "dev", "can0", "up")
        row, data = inspect()
    if "UP" not in row.get("flags", ()) or not matches(row, data):
        raise RuntimeError("CAN0 UP configuration mismatch; not resetting live bus")
    print("MOTION_CAN0_CONFIGURED (peer availability independent)", flush=True)


if __name__ == "__main__":
    configure()

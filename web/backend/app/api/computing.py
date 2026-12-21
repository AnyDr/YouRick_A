"""Read-only development OS metrics. Not SDH telemetry or safety status."""
from datetime import datetime, timezone
from pathlib import Path
import os
import shutil


def read_text(path: Path):
    try:
        return path.read_text().strip().strip("\x00")
    except (OSError, UnicodeError):
        return None


def number(path: Path, scale=1):
    try:
        value = float(read_text(path)) / scale
        return value if value >= 0 else None
    except (ValueError, TypeError):
        return None


def cpu_times():
    raw = read_text(Path("/proc/stat"))
    result = {}
    for line in (raw or "").splitlines():
        fields = line.split()
        if not fields or not (fields[0] == "cpu" or (fields[0].startswith("cpu") and fields[0][3:].isdigit())):
            continue
        try:
            values = [int(x) for x in fields[1:9]]
            if len(values) >= 5:
                result[fields[0]] = {"total": sum(values), "idle": values[3] + values[4]}
        except ValueError:
            continue
    return result


def memory():
    values = {}
    for line in (read_text(Path("/proc/meminfo")) or "").splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[2] == "kB":
            try:
                values[parts[0].rstrip(":")] = int(parts[1]) * 1024
            except ValueError:
                continue
    return {key: values.get(field) for key, field in (
        ("total_bytes", "MemTotal"), ("available_bytes", "MemAvailable"),
        ("swap_total_bytes", "SwapTotal"), ("swap_free_bytes", "SwapFree"),
    )}


def cpu_temp():
    for zone in sorted(Path("/sys/class/thermal").glob("thermal_zone*")):
        if read_text(zone / "type") in ("cpu-thermal", "cpu_thermal", "x86_pkg_temp"):
            return number(zone / "temp", 1000)
    return None


def fan_rpm():
    for hwmon in sorted(Path("/sys/class/hwmon").glob("hwmon*")):
        if read_text(hwmon / "name") in ("pwmfan", "rpi_fan", "pwm_fan"):
            return number(hwmon / "fan1_input")
    return None


def root_storage():
    try:
        usage = shutil.disk_usage("/")
        return {"total_bytes": usage.total, "free_bytes": usage.free, "used_bytes": usage.used}
    except OSError:
        return None


def snapshot(*, include_storage=True):
    uptime = read_text(Path("/proc/uptime"))
    try:
        uptime_seconds = float(uptime.split()[0])
    except (AttributeError, IndexError, ValueError):
        uptime_seconds = None
    try:
        load = list(os.getloadavg())
    except OSError:
        load = None
    return {
        "source": "LIVE_OS_DEVELOPMENT",
        "sample_time": datetime.now(timezone.utc).isoformat(),
        "model": read_text(Path("/proc/device-tree/model")),
        "uptime_seconds": uptime_seconds,
        "cpu_times": cpu_times(),
        "load_average": load,
        "temperature_c": cpu_temp(),
        "fan_rpm": fan_rpm(),
        "memory": memory(),
        "system_storage": root_storage() if include_storage else None,
    }

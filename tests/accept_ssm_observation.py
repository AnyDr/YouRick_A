"""Isolated native SDH/Monitor/SSM acceptance; no hardware commands."""
import argparse
from contextlib import ExitStack
from pathlib import Path
import subprocess
import tempfile
import time
from uuid import uuid4


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("ssm", "sdh", "monitor"):
        parser.add_argument("--"+name, type=Path, required=True)
    args = parser.parse_args()
    binaries = {name: str(getattr(args,name).resolve(strict=True))
                for name in ("ssm","sdh","monitor")}
    def stop(process):
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
                raise
        if process.returncode:
            raise RuntimeError(f"Child failed: {process.args[0]} rc={process.returncode}")
    with tempfile.TemporaryDirectory(prefix="yr-ssm-") as root, ExitStack() as stack:
        def spawn(name, *extra):
            p = subprocess.Popen([binaries[name],"--isolated-bench",root,*extra])
            stack.callback(stop,p)
            return p
        def read():
            p = subprocess.run([binaries["ssm"],"--isolated-bench",root],
                               capture_output=True,text=True,timeout=3)
            if p.returncode:
                if "physical_execution_allowed=false" not in p.stderr:
                    raise RuntimeError(p.stderr)
                return None
            line = p.stdout.strip().split()
            if line[:1] != ["SSM_OBSERVATION"] or line[-1] != "physical_execution_allowed=false":
                raise RuntimeError(p.stdout)
            return line[1], dict(item.split("=",1) for item in line[2:])
        def wait(predicate, seconds=8):
            end = time.monotonic()+seconds
            while time.monotonic()<end:
                sample = read()
                if sample is not None and predicate(sample):
                    return sample
                time.sleep(.2)
            raise RuntimeError("SSM observation deadline")
        def empty(sample):
            return sample[0]=="UNKNOWN" and sample[1]["current"]=="0"
        epochs = [str(uuid4()) for _ in range(3)]
        sdh = spawn("sdh",*epochs)
        first = wait(empty)[1]["generation"]
        print("SSM_COLD_START_NO_AUTHORITY PASS",flush=True)
        monitor = spawn("monitor",first,*epochs)
        observed = wait(lambda s: s[0] in ("PARTIAL","CURRENT") and int(s[1]["current"])>0)
        if observed[1]["generation"] != first or int(observed[1]["unknown_measurement_age"]) == 0:
            raise RuntimeError("Unexpected observation identity or age")
        print("SSM_LIVE_OBSERVATIONS_NO_PHYSICAL_AUTHORITY PASS",flush=True)
        stop(monitor)
        wait(empty,22)
        print("SSM_SILENCE_EXPIRES PASS",flush=True)
        stop(sdh)
        if read() is not None:
            raise RuntimeError("SSM retained data on endpoint loss")
        print("SSM_LOSS_FAIL_CLOSED PASS",flush=True)
        spawn("sdh",*(str(uuid4()) for _ in range(3)))
        wait(lambda s: empty(s) and s[1]["generation"]!=first)
        print("SSM_NEW_GENERATION_EMPTY PASS",flush=True)
    print("SSM_ISOLATED_OBSERVATION_PASS",flush=True)


if __name__=="__main__":
    main()

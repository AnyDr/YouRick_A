"""Installed only in the root-owned immutable Logger code directory."""
from pathlib import Path
import sys

root = Path("/usr/local/libexec/yorik-logger")
if Path(__file__).resolve() != root / "launch.py":
    raise SystemExit("installed Logger launcher required")
sys.path[:0] = [str(root), str(root / "generated")]
from logger.live import main
main(sys.argv[1:])

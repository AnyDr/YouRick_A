"""Generate C++ registry metadata from the canonical JSON using its existing pure validator."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
# Build-time reuse only. The validator uses Python stdlib, no FastAPI or Web runtime.
sys.path.insert(0, str(ROOT / "web" / "backend"))
from app.data_registry import load_registry  # noqa: E402

TYPES = {name.lower(): name for name in ("Boolean", "Integer", "Float", "String", "Enum", "Object")}
POLICIES = {"PERIODIC": "Periodic", "ON_CHANGE": "OnChange", "ON_DELTA": "OnDelta",
            "ON_EVENT": "OnEvent", "DISABLED": "Disabled"}


def literal(value):
    # Fixed-width octal escapes encode every UTF-8 byte; no compiler/source
    # encoding ambiguity, injection, hex-escape continuation or truncation at NUL.
    raw = value.encode("utf-8")
    escaped = "".join(f"\\{byte:03o}" for byte in raw)
    return f'std::string("{escaped}", {len(raw)})'


def optional_text(value):
    return "std::nullopt" if value is None else literal(value)


def optional_number(value):
    return "std::nullopt" if value is None else f"{value}ULL"


def render(path):
    r = load_registry(path)
    lines = ["// Generated from contracts/data_registry.json; do not edit.",
             "#pragma once", '#include "registry.hpp"',
             "namespace yorik::sdh::generated {",
             f"inline constexpr std::uint64_t revision = {r.revision}ULL;",
             "inline std::vector<Definition> definitions() {", "    return {"]
    for e in r.entries.values():
        members = [
            literal(e["id"]), literal(e["owner"]), f'DataType::{TYPES[e["type"]]}',
            optional_text(e["unit"]), f'UpdatePolicy::{POLICIES[e["update_policy"]]}',
            optional_number(e["update_interval_ms"]), optional_number(e["freshness_limit_ms"]),
            literal(e["access_policy"]), f'{e["schema_version"]}ULL',
            "{" + ", ".join(literal(v) for v in e.get("enum_values", ())) + "}",
        ]
        lines.append("        {" + ", ".join(members) + "},")
    lines += ["    };", "}", "}  // namespace yorik::sdh::generated", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    content = render(args.registry)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    # No generated registry is committed and an invalid source never emits one.
    args.output.write_text(content, encoding="utf-8")


if __name__ == "__main__":
    main()

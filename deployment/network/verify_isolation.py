"""N05.A: fail closed unless the live dedicated nftables forward guard matches."""
import json
import subprocess
import sys

FAMILY = "inet"
TABLE = "yorik_operator_isolation"
CHAIN = "operator_forward"
INTERFACE = "wlan0"


def require_isolation(document):
    entries = document["nftables"]
    if not isinstance(entries, list):
        raise ValueError("Invalid nftables document")
    objects = {"table": [], "chain": [], "rule": []}
    for entry in entries:
        if not isinstance(entry, dict) or len(entry) != 1:
            raise ValueError("Invalid nftables object")
        name, value = next(iter(entry.items()))
        if name == "metainfo":
            continue
        if name not in objects or not isinstance(value, dict):
            raise ValueError("Unexpected object in dedicated isolation table")
        objects[name].append(value)
    if (len(objects["table"]), len(objects["chain"]), len(objects["rule"])) != (1, 1, 2):
        raise ValueError("Expected one isolated base chain with exactly two rules")
    table = objects["table"][0]
    if (table.get("family"), table.get("name")) != (FAMILY, TABLE) or table.get("flags"):
        raise ValueError("Isolation table missing, dormant or not in expected state")
    chain = objects["chain"][0]
    expected = {"family": FAMILY, "table": TABLE, "name": CHAIN, "type": "filter",
                "hook": "forward", "prio": -10, "policy": "accept"}
    if any(chain.get(k) != v for k, v in expected.items()):
        raise ValueError("Isolation base chain does not match expected hook and priority")
    for rule, direction in zip(objects["rule"], ("iifname", "oifname")):
        if (rule.get("family"), rule.get("table"), rule.get("chain")) != (FAMILY, TABLE, CHAIN):
            raise ValueError("Unexpected rule location")
        expr = rule.get("expr")
        match = {"match": {"op": "==", "left": {"meta": {"key": direction}}, "right": INTERFACE}}
        if (not isinstance(expr, list) or len(expr) != 3 or expr[0] != match
                or not isinstance(expr[1], dict) or set(expr[1]) != {"counter"}
                or not isinstance(expr[1]["counter"], dict) or expr[2] != {"drop": None}):
            raise ValueError(f"Missing exact {direction} drop rule")
    return True


def verify_live():
    result = subprocess.run(
        ["/usr/sbin/nft", "--json", "list", "table", FAMILY, TABLE],
        check=True, capture_output=True, text=True, timeout=5,
    )
    require_isolation(json.loads(result.stdout))


if __name__ == "__main__":
    try:
        verify_live()
        print("Operator isolation: VERIFIED (live IPv4/IPv6 forward-drop rules for wlan0)")
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        print(f"Operator isolation: NOT VERIFIED ({exc if isinstance(exc, ValueError) else type(exc).__name__})",
              file=sys.stderr)
        sys.exit(1)

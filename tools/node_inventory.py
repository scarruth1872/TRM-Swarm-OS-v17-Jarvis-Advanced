"""Classify what each federation node ACTUALLY offers.

A 200 is not a capability. Measured 2026-12-07: NODE-002 answers 200 {"status":"ok"} to ANY path, including one
that cannot exist, so a status-code sweep reports it offering every route in the catalogue. This classifies by
BODY SHAPE and version, and records the evidence per node.

  REAL      200 with a payload of its own
  CATCH_ALL 200 with a single {"status":"ok"} body - the server was not asked a question it understands
  404/405    not offered (405 = offered, wrong method)
  TIMEOUT/unreachable

Usage: python tools/node_inventory.py [--json OUT]
"""
import argparse
import json
import urllib.error
import urllib.request
from pathlib import Path

TOK = Path("C:/ProgramData/trm/council_token.txt").read_text().strip()
NODES = {
    "NODE-001-desktop": "http://127.0.0.1:8022",
    "NODE-002-mac":     "http://100.76.102.6:8022",
    "NODE-003-station": "http://100.82.16.43:8022",
    "NODE-004-laptop":  "http://100.123.215.119:8022",
}
# Read-only introspection only. Nothing here mutates a node.
PROBES = [
    "/health", "/system", "/selfcheck/routes", "/kernel/modules", "/system/modules", "/capabilities",
    "/models", "/model/status", "/tiers/admission", "/tier2/state", "/agentq/status", "/agentq/modules",
    "/k3/status", "/k3/retrieve?q=voltage", "/k3/verdict", "/k3/shard/status?anchor=0x4D4F4E4144000001",
    "/federation", "/federation/peers", "/storage/admission?need_mb=1", "/hardware/pinning",
    "/monad/purpose", "/monad/experience?limit=1", "/artifacts/stats", "/council/status", "/council/motions",
    "/ddr/stats", "/brain/status", "/agents/584/status", "/cadence/evidence", "/system/resources",
]


def fetch(url, timeout=8):
    req = urllib.request.Request(url, headers={"X-Council-Token": TOK})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b""
    except Exception as e:
        return 0, str(e).encode()[:80]


def classify(code, body):
    if code == 0:
        return "UNREACHABLE", None
    if code in (404, 405, 501):
        return f"NOT_OFFERED({code})", None
    try:
        d = json.loads(body)
    except Exception:
        return "NON_JSON", None
    if code == 200 and isinstance(d, dict) and d == {"status": "ok"}:
        return "CATCH_ALL", d
    return ("REAL" if code == 200 else f"HTTP_{code}"), d


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="data/node_inventory.json")
    args = ap.parse_args()
    out = {}
    for name, base in NODES.items():
        rec = {"base": base, "endpoints": {}, "identity": {}}
        for p in ["/health", "/system"]:
            code, body = fetch(base + p)
            if code == 200:
                try:
                    rec["identity"][p] = json.loads(body)
                except Exception:
                    pass
        for p in PROBES:
            code, body = fetch(base + p)
            verdict, payload = classify(code, body)
            rec["endpoints"][p] = {"verdict": verdict, "keys": sorted(payload)[:8] if isinstance(payload, dict) else None}
        real = [p for p, e in rec["endpoints"].items() if e["verdict"] == "REAL"]
        catch = [p for p, e in rec["endpoints"].items() if e["verdict"] == "CATCH_ALL"]
        rec["summary"] = {"real": len(real), "catch_all": len(catch),
                          "not_offered": sum(1 for e in rec["endpoints"].values() if e["verdict"].startswith("NOT_")),
                          "real_paths": real, "catch_all_paths": catch}
        out[name] = rec
        ident = rec["identity"].get("/health", {})
        print(f"--- {name}  {ident.get('kernel', 'unreachable')[:64]}")
        print(f"    real {len(real):>2} | catch-all {len(catch):>2} | not offered {rec['summary']['not_offered']:>2}")
        print("    real:", ", ".join(real) if real else "-")
    Path(args.json).write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"\nwritten {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

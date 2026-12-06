"""Probe every major live surface on :8022 and record a body MARKER, not just a status code.

A 200 is not evidence a route works: the platform has already shipped a route that answered 200 with a
canned payload, and a status-only sweep would have called it healthy. Each probe records the key whose
presence proves the handler ran, plus one observed value, so the audit can be re-run and diffed.

Writes data/platform_probe_2026-12-05.json and prints a table.
"""
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:8022"
REPO = Path(__file__).resolve().parent.parent
TOK = Path(r"C:\ProgramData\trm\council_token.txt").read_text().strip()

# (method, path, body, marker key that proves the handler ran, field to quote)
PROBES = [
    ("GET", "/health", None, "kernel", "build_commit"),
    ("GET", "/system", None, "build_commit", "evidence_index.index_file"),
    ("GET", "/council/status", None, "members", "stats"),
    ("GET", "/council/ledger", None, "count", "count"),
    ("GET", "/ledger/integrity", None, "available", "verified_here"),
    ("GET", "/agents/584/status", None, "agent_count", "eval_count"),
    ("GET", "/agents/584/bench", None, "route", "elapsed_ns"),
    ("GET", "/platform/cadence", None, "workers", "running"),
    ("GET", "/platform/facts", None, "axioms", "routes"),
    ("GET", "/ddr/taxonomy", None, "total_antibodies", "scans_performed"),
    ("POST", "/kv/report", {"path": "docs/PLATFORM-AT-WORK-2026-12-03.md"}, "rows", "totals"),
    ("GET", "/gpu", None, "backend", "backend"),
    ("GET", "/adopt/probe", None, "spawn.len", "spawn.find_miss"),
    ("GET", "/amr/deployment", None, "verdict", "verdict"),
    ("POST", "/reading/claim", {"claim": "The council server listens on port 8022."}, "verdict", "verdict"),
    ("POST", "/kv/factcheck", {"claim": "The council server listens on port 8022."}, "verdict", "confidence"),
]


def dig(obj, dotted):
    # Exact key first: this platform has keys that CONTAIN dots ("spawn.len"), so splitting naively reports a
    # present value as missing - which is how a probe publishes a healthy endpoint as broken.
    if isinstance(obj, dict) and dotted in obj:
        return obj[dotted]
    cur = obj
    for part in dotted.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def probe(method, path, body):
    url = BASE + path
    data = json.dumps(body).encode() if body else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json", "X-Council-Token": TOK})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            raw = r.read().decode(errors="replace")
            return r.status, raw, (time.perf_counter() - t0) * 1000
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace"), (time.perf_counter() - t0) * 1000
    except Exception as e:
        return 0, json.dumps({"error": str(e)}), (time.perf_counter() - t0) * 1000


rows = []
for method, path, body, marker, quote in PROBES:
    code, raw, ms = probe(method, path, body)
    try:
        parsed = json.loads(raw)
    except Exception:
        parsed = None
    has_marker = parsed is not None and dig(parsed, marker) is not None
    observed = dig(parsed, quote) if parsed is not None else None
    if isinstance(observed, (list, dict)):
        observed = f"<{type(observed).__name__} len {len(observed)}>"
    rows.append({
        "method": method, "path": path, "http": code, "marker_key": marker,
        "marker_present": bool(has_marker), "observed": observed, "ms": round(ms, 1),
        "error": None if parsed is not None else raw[:160],
    })

ok = sum(1 for r in rows if r["http"] == 200 and r["marker_present"])
print(f"{'endpoint':52} {'http':>4} {'marker':>7} {'ms':>8}  observed")
for r in rows:
    print(f"{r['path'][:52]:52} {r['http']:>4} {str(r['marker_present']):>7} {r['ms']:>8.0f}  {str(r['observed'])[:40]}")
print(f"\n{ok}/{len(rows)} answered 200 WITH the expected marker")

out = REPO / "data" / "platform_probe_2026-12-05.json"
out.write_text(json.dumps({"when": "2026-12-05", "base": BASE, "ok": ok, "total": len(rows),
                           "rows": rows}, indent=2), encoding="utf-8")
print("written:", out.relative_to(REPO))

#!/usr/bin/env python3
"""600 — comprehensive verification report, with a harness that tests both directions.

The report aggregates review findings, retraction counts and missing-artifact references across documents. Two things
have to be true for it to be worth anything:

  FIRES   a document asserting a result with no provenance must be reported as BLOCKING. A reviewer that only ever
          reads documents written to pass it is not being tested.
  PASSES  a document whose claims all carry a path must come back with zero blocking findings.

The first case is written here, used, and deleted; the second uses a document already in the repo. If only the second
were checked, a reviewer that always returns zero would pass.
"""
import json, sys, urllib.request, urllib.error
from pathlib import Path

TOK = Path("C:/ProgramData/trm/council_token.txt").read_text().strip()
ROOT = Path(__file__).resolve().parent.parent
SELFTEST = ROOT / "evidence" / "_kv_report_selftest.md"
CLEAN_DOC = "docs/SUBSTRATE-AND-SIX-FILES-2026-11-30.md"


def post(payload):
    req = urllib.request.Request("http://127.0.0.1:8022/kv/report", data=json.dumps(payload).encode(),
                                 method="POST", headers={"Content-Type": "application/json", "X-Council-Token": TOK})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode(errors="replace") or "{}")


checks = []

# 1. FIRE: an assertion with no path on the line must be BLOCKING
SELFTEST.write_text(
    "# self-test\n\n"
    "The retriever was verified end to end with a fresh corpus after the rebuild.\n",
    encoding="utf-8")
try:
    code, b = post({"paths": ["evidence/_kv_report_selftest.md"]})
    row = (b.get("rows") or [{}])[0]
    fired = code == 200 and row.get("blocking", 0) >= 1 and row.get("passes_review") is False
    checks.append(("FIRES", fired, f"blocking={row.get('blocking')} passes_review={row.get('passes_review')}"))
finally:
    if SELFTEST.exists():
        SELFTEST.unlink()

# 2. PASS: a document whose claims carry provenance must have no blocking findings
code, b = post({"paths": [CLEAN_DOC]})
row = (b.get("rows") or [{}])[0]
clean = code == 200 and row.get("blocking", -1) == 0 and row.get("passes_review") is True
checks.append(("PASSES", clean,
               f"blocking={row.get('blocking')} missing={row.get('missing_artifacts')}/{row.get('referenced_artifacts')}"))

# 3. The aggregate fields the endpoint advertises must actually be present
code, b = post({"paths": [CLEAN_DOC]})
shape = code == 200 and all(k in b for k in ("documents", "rows", "totals", "verdict")) \
    and b.get("verdict") in ("CLEAN", "FINDINGS")
checks.append(("SHAPE", shape, f"keys={sorted(b) if isinstance(b, dict) else b} verdict={b.get('verdict')}"))

print("600 — comprehensive verification report")
for name, ok, detail in checks:
    print(f"  {name:<7} {'PASS' if ok else 'FAIL'}  {detail}")
fails = sum(1 for _, ok, _ in checks if not ok)
print(f"\nRESULT: {'PASS' if fails == 0 else 'FAIL'} ({len(checks) - fails}/{len(checks)})")
sys.exit(0 if fails == 0 else 1)

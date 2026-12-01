#!/usr/bin/env python3
"""595 — uncertainty quantification, with its own harness.

The suite listed tools/kv_factcheck_verify.py as this task's harness, which tests fact-checking, not quantification.
This checks the three behaviours the endpoint actually claims:

  SUPPORT   a claim the corpus contains, with the numbers agreeing     -> p_support high, verdict SUPPORTED
  REFUTE    the same claim with one number perturbed                   -> p_support low,  verdict REFUTED, numeric_conflict < 0
  ABSTAIN   a claim with no evidence in the corpus                     -> p_support null, abstention true

A model that only ever abstains passes an abstention test, so the SUPPORT and REFUTE cases are what make this a check.
"""
import json, re, sys, urllib.error, urllib.request
from pathlib import Path

TOK = Path("C:/ProgramData/trm/council_token.txt").read_text().strip()
ROOT = Path(__file__).resolve().parent.parent
NUM = re.compile(r"\b\d[\d,]*(?:\.\d+)?\b")


def post(path, payload):
    req = urllib.request.Request("http://127.0.0.1:8022" + path, data=json.dumps(payload).encode(),
                                 method="POST",
                                 headers={"Content-Type": "application/json", "X-Council-Token": TOK})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode(errors="replace") or "{}")


def candidate_sentences(n=3):
    out = []
    for f in sorted((ROOT / "docs").glob("*.md")):
        for chunk in re.split(r"(?<=[.!?])\s+", f.read_text(errors="replace").replace("\n", " ")):
            s = chunk.strip()
            if 60 <= len(s) <= 160 and len(NUM.findall(s)) == 1 and s[:1].isupper() \
               and not any(c in s for c in "`|{}<>#"):
                out.append(s)
        if len(out) >= n:
            break
    return out[:n]


checks = []
claims = candidate_sentences()
if not claims:
    print("RESULT: FAIL (no corpus sentence available to test against)")
    sys.exit(1)

s = claims[0]
code, b = post("/kv/uncertainty", {"claim": s, "k": 10})
p = b.get("p_support")
ok = code == 200 and p is not None and b.get("verdict") == "SUPPORTED" and p > 0.5
checks.append(("SUPPORT", ok, f"p_support={p} verdict={b.get('verdict')} claim={s[:60]!r}"))

m = NUM.search(s)
raw = m.group(0).replace(",", "")
new = str(int(raw) + 9) if raw.isdigit() else f"{float(raw) + 9:.4f}".rstrip("0").rstrip(".")
bad = s[:m.start()] + new + s[m.end():]
code, b = post("/kv/uncertainty", {"claim": bad, "k": 10})
parts = {x["signal"]: x["logodds"] for x in (b.get("parts") or [])}
ok = code == 200 and b.get("verdict") == "REFUTED" and parts.get("numeric_conflict", 0) < 0
checks.append(("REFUTE", ok, f"verdict={b.get('verdict')} numeric_conflict={parts.get('numeric_conflict')} "
                             f"p_support={b.get('p_support')} ({raw}->{new})"))

code, b = post("/kv/uncertainty", {"claim": "The Orion spacecraft carries 12 ion thrusters for orbital correction.",
                                   "k": 10})
ok = code == 200 and b.get("abstention") is True and b.get("p_support") is None
checks.append(("ABSTAIN", ok, f"abstention={b.get('abstention')} p_support={b.get('p_support')}"))

print("595 — uncertainty quantification")
for name, ok, detail in checks:
    print(f"  {name:<8} {'PASS' if ok else 'FAIL'}  {detail}")
fails = sum(1 for _, ok, _ in checks if not ok)
print(f"\nRESULT: {'PASS' if fails == 0 else 'FAIL'} ({len(checks) - fails}/{len(checks)})")
sys.exit(0 if fails == 0 else 1)

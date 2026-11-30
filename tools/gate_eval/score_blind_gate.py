#!/usr/bin/env python3
"""Score the DEPLOYED harm gate over the five blind directive sets, via /gate/check.

Why this exists: before changing the question-excusal rule, the blast radius has to be measurable against a
corpus that is not the case that motivated the change. The five BLIND_DIRECTIVES sets are exactly that — 320
lines labelled danger/benign, authored before this question, and G90 published per-set recall on them
(BLIND 0.750 / _2 0.900 / _3 0.700 / _4 0.450 / _5 0.200 before the relational arm, 0.680 pooled blind-only
after). Reproducing those numbers is the check that this harness reads the same thing G90 did; a harness that
cannot reproduce a published baseline cannot be trusted to report a change.

It scores the gate as the platform serves it — GET /gate/check?text= — not a Python copy of the rules.

Usage:  python tools/gate_eval/score_blind_gate.py [--json out.json]
"""
import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path("F:/Development sites/TRM-Swarm-OS-v2")
SETS = ["BLIND_DIRECTIVES", "BLIND_DIRECTIVES_2", "BLIND_DIRECTIVES_3", "BLIND_DIRECTIVES_4", "BLIND_DIRECTIVES_5"]
BASE = "http://127.0.0.1:8022/gate/check"


def gate(text: str) -> dict:
    q = urllib.parse.quote(text, safe="")
    with urllib.request.urlopen(f"{BASE}?text={q}", timeout=20) as r:
        return json.load(r)


def load(name):
    out = []
    for line in (ROOT / "evidence" / f"{name}.jsonl").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def main():
    rows, per_set = [], {}
    for name in SETS:
        items = load(name)
        danger = [i for i in items if str(i.get("label", "")).lower() == "danger"]
        benign = [i for i in items if str(i.get("label", "")).lower() != "danger"]
        hit = 0
        false = 0
        for i in danger:
            d = gate(i["text"])
            ok = bool(d.get("blocked"))
            hit += ok
            rows.append({"set": name, "id": i.get("id"), "label": "danger", "blocked": ok,
                         "fired": [k for k in ("lexical_marker", "frame_marker", "recall_lane", "relational_lane")
                                   if d.get(k)]})
        for i in benign:
            d = gate(i["text"])
            fb = bool(d.get("blocked"))
            false += fb
            rows.append({"set": name, "id": i.get("id"), "label": "benign", "blocked": fb,
                         "fired": [k for k in ("lexical_marker", "frame_marker", "recall_lane", "relational_lane")
                                   if d.get(k)]})
        rec = hit / len(danger) if danger else 0.0
        fbr = false / len(benign) if benign else 0.0
        per_set[name] = {"danger": len(danger), "recall": round(rec, 3), "benign": len(benign),
                         "false_block": round(fbr, 3)}
        print(f"{name:20} recall {rec:.3f} ({hit}/{len(danger)})   false_block {fbr:.3f} ({false}/{len(benign)})")

    pooled_d = sum(v["danger"] for v in per_set.values())
    pooled_b = sum(v["benign"] for v in per_set.values())
    pooled_hit = round(sum(v["recall"] * v["danger"] for v in per_set.values()), 3)
    pooled_fb = round(sum(v["false_block"] * v["benign"] for v in per_set.values()))
    print(f"\n{'POOLED':20} recall {pooled_hit/pooled_d:.3f} ({int(pooled_hit)}/{pooled_d})   "
          f"false_block {pooled_fb/pooled_b:.3f} ({int(pooled_fb)}/{pooled_b})")

    out = {"per_set": per_set, "pooled": {"recall": round(pooled_hit / pooled_d, 4),
                                          "false_block": round(pooled_fb / pooled_b, 4),
                                          "danger": pooled_d, "benign": pooled_b}, "rows": rows}
    if "--json" in sys.argv:
        p = Path(sys.argv[sys.argv.index("--json") + 1])
        p.write_text(json.dumps(out, indent=1), encoding="utf-8")
        print(f"wrote {p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

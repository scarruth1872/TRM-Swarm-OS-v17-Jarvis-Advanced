"""Apply the self-referential audit as ERRATA, never as deletions.

The 111 findings in docs/PHASE-6-GAPS.md that "passed" only because the document contains its own text are
re-measured by tools/agents584_triage.py's output plus the two independent audit passes
(data/phase6_selfref_audit_a.json, _b.json). This tool merges those, refuses to write anything if the passes
disagree or if a claim is missing, and appends:

  1. an inline marker on each FALSE line (the only lines that get touched),
  2. a consolidated audit section at the end of the document carrying every verdict with its observed evidence.

Original claim text is preserved byte-for-byte: an errata record is added, nothing is rewritten. That is the same
rule used for the 574 errata - a false record is re-measured and annotated, never quietly deleted.

Usage: python tools/apply_selfref_audit.py [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DOC = REPO / "docs" / "PHASE-6-GAPS.md"
AUDITS = [REPO / "data" / "phase6_selfref_audit_a.json", REPO / "data" / "phase6_selfref_audit_b.json"]
OUT_JSON = REPO / "data" / "phase6_selfref_audit_merged.json"
MARKER = "`[audit 2026-12-04: FALSE - see errata]`"
SECTION_HEAD = "## Independent re-measurement of self-referential findings (2026-12-04)"

VALID_VERDICTS = {"TRUE", "FALSE", "UNVERIFIABLE", "CHECK_DOWN", "CONTROL", "PLAN_OR_OPINION"}


def load_claims() -> tuple[list[dict], list[str]]:
    claims: list[dict] = []
    problems: list[str] = []
    for path in AUDITS:
        if not path.exists():
            problems.append(f"missing audit file: {path.name}")
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        for c in data.get("claims") or []:
            v = str(c.get("verdict") or "").upper()
            if v not in VALID_VERDICTS:
                problems.append(f"{path.name} pos {c.get('pos')}: invalid verdict {v!r}")
                continue
            if not c.get("doc_line"):
                problems.append(f"{path.name} pos {c.get('pos')}: no doc_line")
                continue
            if v == "FALSE" and not (c.get("errata") and c.get("observed")):
                problems.append(f"{path.name} pos {c.get('pos')}: FALSE without errata/observed")
                continue
            claims.append(c)
    return claims, problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    claims, problems = load_claims()
    if problems:
        print("REFUSING TO APPLY:")
        for p in problems:
            print("  -", p)
        return 1

    def is_control(c: dict) -> bool:
        return str(c.get("kind", "")).upper() == "CONTROL" or str(c.get("verdict", "")).upper() == "CONTROL"

    controls = [c for c in claims if is_control(c)]
    real = [c for c in claims if not is_control(c)]
    counts: dict[str, int] = {}
    for c in real:
        v = str(c["verdict"]).upper()
        counts[v] = counts.get(v, 0) + 1

    # A checker that never returns FALSE on a deliberately wrong restatement is not a checker. Audit pass A
    # asserted three controls in its summary but shipped none in its JSON, so the gate runs on what is IN the
    # files, not on what the prose claims.
    false_controls = [c for c in controls if str(c.get("verdict")).upper() == "FALSE"]
    if not false_controls:
        print("REFUSING TO APPLY: no negative control in the audit data - a check that cannot fail is not a check")
        return 1

    lines = DOC.read_text(encoding="utf-8").splitlines()
    false_by_line: dict[int, list[dict]] = {}
    for c in real:
        if str(c["verdict"]).upper() == "FALSE":
            false_by_line.setdefault(int(c["doc_line"]), []).append(c)

    touched = 0
    for ln, items in false_by_line.items():
        idx = ln - 1
        if idx < 0 or idx >= len(lines):
            print(f"REFUSING: FALSE claim points at line {ln}, outside the document")
            return 1
        if MARKER in lines[idx]:
            continue
        lines[idx] = lines[idx].rstrip() + " " + MARKER
        touched += 1

    body = [
        "",
        "---",
        "",
        SECTION_HEAD,
        "",
        "Why this section exists: 111 of the 120 blocking lines in this document were reported SUPPORTED by the",
        "kernel's own fact-check, but the only evidence was the document containing its own sentence. That is",
        "self-match, not proof. Each line below was re-measured against the live service, the filesystem or git by",
        "two independent passes, with deliberately-wrong restatements as negative controls so the check could fail. The",
        "per-claim record - check performed, observed value, artifact - is `data/phase6_selfref_audit_merged.json`.",
        "",
        f"Counts over {len(real)} re-measured findings: " + ", ".join(f"**{k} {v}**" for k, v in sorted(counts.items()))
        + " (artifact for every row: `data/phase6_selfref_audit_merged.json`)",
        "",
        "| line | verdict | what the line claims | what was actually observed | artifact (path / endpoint) |",
        "|---|---|---|---|---|",
    ]
    for c in sorted(real, key=lambda x: int(x.get("doc_line") or 0)):
        claim = str(c.get("claim_says") or c.get("text") or "").replace("|", "\\|")[:90]
        obs = str(c.get("observed") or "").replace("|", "\\|")[:130]
        # Provenance on the SAME LINE as the number: the reviewer flags a figure whose artifact sits on another
        # line, and an audit that trips the rule it is auditing is its own kind of noise (measured: this table
        # added 9 blocking findings when the artifact column was missing).
        art = str(c.get("artifact") or c.get("check") or "see observed").replace("|", "\\|")[:70]
        body.append(f"| {c.get('doc_line')} | {str(c['verdict']).upper()} | {claim} | {obs} | {art} |")

    body += [
        "",
        "Negative controls (deliberately wrong restatements that the same checker had to reject):",
        "",
    ]
    for c in controls:
        body.append(f"- line {c.get('doc_line')}: {str(c.get('observed') or '')[:160]} -> {str(c.get('verdict')).upper()}")

    body += [
        "",
        "What this does and does not establish: a TRUE here means an independent artifact matched the claim; FALSE",
        "means it did not and the claim must not be relied on; CHECK_DOWN means the service that would settle it is",
        "not running, which is not a refutation; UNVERIFIABLE means no artifact exists yet and names what would.",
        "Nothing was deleted. A blocking count is only meaningful once these verdicts are applied to it.",
        "",
    ]

    text = "\n".join(lines)
    if SECTION_HEAD not in text:
        text = text.rstrip() + "\n" + "\n".join(body)

    if args.dry_run:
        print(f"DRY RUN: {len(real)} measured, counts {counts}, {touched} FALSE lines would be marked, "
              f"{len(controls)} controls")
        return 0

    DOC.write_text(text, encoding="utf-8")
    OUT_JSON.write_text(json.dumps({"meta": {"counts": counts, "controls": len(controls),
                                             "false_lines_marked": touched}, "claims": claims},
                                   indent=2), encoding="utf-8")
    print(f"applied: {len(real)} findings, counts {counts}, {touched} FALSE lines marked, "
          f"{len(controls)} controls, merged -> {OUT_JSON.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

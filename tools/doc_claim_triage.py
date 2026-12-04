#!/usr/bin/env python3
"""Triage a document's review findings by asking the platform whether the corpus supports each claim.

The reviewer says a line asserts something without a path. That is a *citation* complaint. The question an operator
actually has is different: is the claim TRUE? The platform's own fact-checker can answer that from its own corpus, so
this tool makes the platform do the adjudication instead of leaving 402 findings unread.

For each blocking line:
  - extract the sentence that carries the assertion
  - POST /kv/factcheck with k=10
  - record verdict, confidence, coverage, retrieval and the evidence sentence
Then bucket:
  CORPUS_SUPPORTS     the corpus states it (verdict SUPPORTED) - the fix is a citation, not a correction
  CORPUS_CONTRADICTS  the corpus refutes it (REFUTED) - the document is wrong and must be corrected
  NO_EVIDENCE         the corpus says nothing (UNKNOWN) - unverifiable here, needs a measurement or an UNVERIFIED mark
"""
import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOKEN = Path("C:/ProgramData/trm/council_token.txt").read_text().strip()
BASE = "http://127.0.0.1:8022"

SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")


def post(path, payload, timeout=120):
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "X-Council-Token": TOKEN},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def findings_for(doc):
    """Per-line findings. `/kv/report` returns only counts; `/kv/peerreview` carries the lines, and the line number is
    what makes the quoted claim exact instead of a re-parse of truncated text."""
    r = post("/kv/peerreview", {"path": doc})
    # A WARNING is "a number appears on this line". Only BLOCKING is an assertion without provenance, and only that
    # is worth adjudicating.
    return [f for f in (r.get("findings") or []) if str(f.get("severity", "")).upper() == "BLOCKING"], r


def claim_from(detail, doc_text, line_text=None):
    """Prefer the flagged line itself; the detail quote is truncated for display."""
    line = (line_text or "").strip()
    if not line:
        m = re.search(r":\s*(.+)$", detail or "")
        line = (m.group(1) if m else "").strip()
    line = line.strip("`")
    if not line:
        return None
    # the checker truncates the quoted line; use the longest sentence of it that the doc actually contains
    for sent in sorted(SENT_SPLIT.split(line), key=len, reverse=True):
        sent = sent.strip()
        if len(sent) >= 40 and sent in doc_text:
            return sent
    return line if len(line) >= 40 else None


def main(doc, out_path):
    text = (ROOT / doc).read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    findings, row = findings_for(doc)
    print(f"{doc}: blocking {row.get('blocking')} findings {len(findings)}")
    out = []
    seen = set()
    for f in findings:
        detail = f.get("detail") or f.get("message") or ""
        ln = f.get("line")
        line_text = lines[ln - 1] if isinstance(ln, int) and 0 < ln <= len(lines) else None
        # A heading is not an assertion, and a gap id ("### G195.") is not a quantity: feeding those to the fact
        # checker made it compare the SECTION NUMBER against evidence numbers and report 20 contradictions that were
        # all artefacts (measured 2026-12-03 - the first run of this tool produced exactly that, which is why the
        # filter below exists).
        if line_text is not None:
            st = line_text.strip()
            if st.startswith("#") or st.startswith("|"):
                continue
            line_text = re.sub(r"^\s*(?:[-*+]\s+)?(?:\*\*)?G\d+[\.:)\s]*(?:\*\*)?\s*", "", line_text)
        claim = claim_from(detail, " ".join(text.split()), line_text)
        if not claim or claim in seen:
            continue
        seen.add(claim)
        try:
            r = post("/kv/factcheck", {"claim": claim, "k": 10}, timeout=180)
        except Exception as e:  # a failed call is recorded, never silently dropped
            out.append({"claim": claim, "bucket": "ERROR", "error": str(e)[:120]})
            continue
        verdict = r.get("verdict")
        ev = r.get("evidence") if isinstance(r.get("evidence"), dict) else {}
        ev_source = ev.get("source")
        bucket = {"SUPPORTED": "CORPUS_SUPPORTS", "REFUTED": "CORPUS_CONTRADICTS"}.get(verdict, "NO_EVIDENCE")
        # A document is part of the corpus, so the document's own sentence is a PERFECT match for its own claim. The
        # first run of this tool scored 116 of 120 as supported and every one of them was this: the file citing
        # itself. Support only counts when it comes from somewhere the claim does not already live.
        if bucket == "CORPUS_SUPPORTS" and ev_source == doc:
            bucket = "SELF_MATCH"
        out.append({
            "claim": claim,
            "bucket": bucket,
            "verdict": verdict,
            "confidence": r.get("confidence"),
            "coverage": r.get("coverage"),
            "reason": r.get("reason"),
            "retrieval": r.get("retrieval"),
            "evidence_source": ev_source,
            "evidence": (r.get("best_evidence") or r.get("evidence") or "")[:300] if isinstance(
                r.get("best_evidence") or r.get("evidence"), str) else "",
        })
    counts = {}
    for o in out:
        counts[o["bucket"]] = counts.get(o["bucket"], 0) + 1
    Path(out_path).write_text(json.dumps({"doc": doc, "counts": counts, "items": out}, indent=1), encoding="utf-8")
    print(" triaged", len(out), "claims ->", counts)
    for o in out:
        if o["bucket"] == "CORPUS_CONTRADICTS":
            print("  CONTRADICTED:", o["claim"][:110], "|", (o.get("reason") or "")[:80])


if __name__ == "__main__":
    doc = sys.argv[1] if len(sys.argv) > 1 else "docs/PHASE-6-GAPS.md"
    out = sys.argv[2] if len(sys.argv) > 2 else "data/doc_triage_phase6.json"
    main(doc, out)

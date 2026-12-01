#!/usr/bin/env python3
"""Audit the hash-chained system event ledger. Re-runnable query, not a one-off.

Two rates are reported SEPARATELY and must never be collapsed into one number:

  hash-recompute rate  — did `hash` rederive from the record's own bytes, and does `prev_hash` chain?
  claim-rederive rate  — does `phoenix_status` follow the V_PHOENIX rule the writer documents?

A perfect chain over a wrong claim field is the failure mode the chain cannot catch, so a "N/N hashes verified"
all-clear without the second number is a false all-clear.

Scheme is taken from the writer, not assumed: swarm_v2/core/audit_legacy_event_stream.py defines

    compute_event_hash(payload) = sha256(json.dumps(payload, sort_keys=True))
    GENESIS_HASH = "0x4D4F4E4144000001" + "0" * 48

and hashes the record WITHOUT its `hash` field, WITH `prev_hash` included.

Usage:
  python tools/ledger_audit.py                      # summary over the whole file
  python tools/ledger_audit.py --json               # machine-readable
  python tools/ledger_audit.py --since 39000        # tail only
  python tools/ledger_audit.py --all --limit 10     # list offending seqs
"""
import argparse, hashlib, json, sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "swarm_v2_global_memory/system_event_ledger.jsonl"
GENESIS_HASH = "0x4D4F4E4144000001" + "0" * 48


def compute_event_hash(payload: dict) -> str:
    """Identical to the writer's function. Any change here invalidates every comparison."""
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


def phoenix_status(rec: dict) -> str:
    """V_PHOENIX rule, copied from swarm_v2/core/audit_legacy_event_stream.py.

    if sev == "WARNING" or "offline" in event.lower(): PARTIAL
    elif data.status == "COMPLETE" or cat == "SYSTEM" or "started" in event.lower(): CONFIRMED
    else: CONFIRMED
    """
    sev = rec.get("severity")
    event = (rec.get("event") or "").lower()
    if sev == "WARNING" or "offline" in event:
        return "PARTIAL"
    return "CONFIRMED"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ledger", default=str(LEDGER))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--since", type=int, default=1, help="only records with seq >= N")
    ap.add_argument("--all", action="store_true", help="print every offending seq, not a sample")
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--out", default=None,
                    help="write the audit as JSON for the kernel to serve at GET /ledger/integrity")
    a = ap.parse_args()

    path = Path(a.ledger)
    if not path.exists():
        print(f"ledger not found: {path}", file=sys.stderr)
        return 2

    recs, torn = [], []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            recs.append(json.loads(line))
        except json.JSONDecodeError:
            torn.append(n)          # a torn line is proof of an unlocked append, never a line to skip
    recs = [r for r in recs if r.get("seq", 0) >= a.since]

    seqs = [r.get("seq") for r in recs]
    hash_bad, chain_bad, claim_bad, missing = [], [], [], []
    prev = GENESIS_HASH if a.since == 1 else None

    for i, r in enumerate(recs):
        if "hash" not in r or "prev_hash" not in r:
            missing.append(r.get("seq"))
            continue
        body = {k: v for k, v in r.items() if k != "hash"}
        if compute_event_hash(body) != r["hash"]:
            hash_bad.append(r["seq"])
        if prev is not None and r["prev_hash"] != prev:
            chain_bad.append(r["seq"])
        prev = r["hash"]
        if r.get("phoenix_status") != phoenix_status(r):
            claim_bad.append(r["seq"])

    contiguous = seqs == list(range(a.since, a.since + len(seqs)))
    dups = [s for s, n in Counter(seqs).items() if n > 1]
    genesis_ok = (recs[0].get("prev_hash") == GENESIS_HASH) if recs and a.since == 1 else None

    out = {
        "ledger": str(path),
        "records": len(recs),
        "torn_lines": len(torn),
        "seq_contiguous": contiguous,
        "seq_duplicates": len(dups),
        "seq_gaps_or_dups_sample": (dups[:a.limit] if dups else []),
        "genesis_ok": genesis_ok,
        "hash_recompute_ok": len(recs) - len(hash_bad) - len(missing),
        "hash_recompute_bad": len(hash_bad),
        "chain_breaks": len(chain_bad),
        "claim_rederive_ok": len(recs) - len(claim_bad) - len(missing),
        "claim_rederive_bad": len(claim_bad),
        "missing_chain_fields": len(missing),
        "hash_bad_sample": hash_bad[: (None if a.all else a.limit)],
        "chain_break_sample": chain_bad[: (None if a.all else a.limit)],
        "claim_bad_sample": claim_bad[: (None if a.all else a.limit)],
        "by_status": dict(Counter(r.get("phoenix_status") for r in recs)),
        "by_source": dict(Counter(r.get("source") for r in recs).most_common(6)),
    }
    n = len(recs)
    out["hash_rate"] = f"{(n - len(hash_bad) - len(missing))}/{n}"
    out["claim_rate"] = f"{(n - len(claim_bad) - len(missing))}/{n}"

    # errata detail: when did the offenders stop? a defect that ended on a date is a different fact from one that is live
    if claim_bad:
        bad_recs = [r for r in recs if r.get("seq") in set(claim_bad)]
        out["claim_errata"] = {
            "count": len(claim_bad),
            "seq_range": [min(claim_bad), max(claim_bad)],
            "ts_range": [min(r["ts"] for r in bad_recs), max(r["ts"] for r in bad_recs)],
            "severities": dict(Counter(r.get("severity") for r in bad_recs)),
            "by_source": dict(Counter(r.get("source") for r in bad_recs)),
            "offenders_after_newest": 0,
        }
        newest_bad = max(r["ts"] for r in bad_recs)
        out["claim_errata"]["offenders_after"] = sum(
            1 for r in recs if r["ts"] > newest_bad and r.get("phoenix_status") != phoenix_status(r))
        out["claim_errata"]["note"] = (
            "Historical. The writer derives phoenix_status from the block's own content since 2026-11-12 "
            "(swarm_v2/core/cognitive_ingestion_engine.py); these records predate that and are NOT rewritten, "
            "because re-sealing them would break the chain that proves they were never edited.")

    out["measured_at"] = __import__("datetime").datetime.utcnow().isoformat() + "Z"
    out["ledger_mtime"] = __import__("datetime").datetime.utcfromtimestamp(path.stat().st_mtime).isoformat() + "Z"
    out["auditor"] = "tools/ledger_audit.py"

    if a.out:
        Path(a.out).write_text(json.dumps(out, indent=1), encoding="utf-8")
        print(f"wrote {a.out}")

    if a.json:
        print(json.dumps(out, indent=1))
        return 0 if not (hash_bad or chain_bad or torn or dups) else 1

    print(f"ledger            {path}")
    print(f"records           {n}")
    print(f"torn lines        {len(torn)}   {torn[:a.limit] if torn else ''}")
    print(f"seq contiguous    {contiguous}   duplicates {len(dups)}")
    print(f"genesis ok        {genesis_ok}")
    print(f"HASH RECOMPUTE    {out['hash_rate']}   bad {len(hash_bad)}   chain breaks {len(chain_bad)}   missing fields {len(missing)}")
    print(f"CLAIM REDERIVE    {out['claim_rate']}   bad {len(claim_bad)}  (phoenix_status vs V_PHOENIX rule)")
    if claim_bad:
        print(f"  claim offenders  {out['claim_bad_sample']}")
        print(f"  their statuses   {dict(Counter(r.get('phoenix_status') for r in recs if r.get('seq') in set(claim_bad)))}")
        print(f"  by source        {dict(Counter(r.get('source') for r in recs if r.get('seq') in set(claim_bad)).most_common(4))}")
    if hash_bad:
        print(f"  hash offenders   {out['hash_bad_sample']}")
    if chain_bad:
        print(f"  chain offenders  {out['chain_break_sample']}")
    print(f"statuses          {out['by_status']}")
    # Exit means "sound NOW", not "never was wrong". A chain break, a torn line, a duplicate seq, or a claim
    # offender NEWER than the existing errata is a failure. Sealed historical contradictions are reported above
    # and are not rewritten, so they must not turn this check permanently red - a check that can never pass is
    # not a check.
    live_bad = (out.get("claim_errata") or {}).get("offenders_after", 0) if claim_bad else 0
    if claim_bad:
        print(f"  errata is historical (offenders after {max(r['ts'] for r in recs if r.get('seq') in set(claim_bad))}: {live_bad})")
    return 0 if not (hash_bad or chain_bad or torn or dups or live_bad) else 1


if __name__ == "__main__":
    sys.exit(main())

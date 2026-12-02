"""Replace the legacy deliberation timestamp constant with each proposal's own recorded time.

`data/council_ledger.json` holds 1,648 proposals whose 14 deliberations all carry the literal "2026-08-23 18:30:00" —
a date months before most of them existed, because the value was typed rather than measured. The writer now derives a
real timestamp (trm_uefi_kernel/host_council_server/src/main.rs), so this migrates the stored records only.

Why a migration and not just errata: the field is presented to any reader as the time of deliberation. Leaving it wrong
is a lie on every one of 22,638 lines. The original literal is preserved per deliberation in `timestamp_legacy_literal`,
so the evidence of the defect survives the correction rather than being deleted.

Derivation: `timestamp` is the proposal's own unix time, which is when the deliberation was recorded. It is NOT the
literal, and NOT invented — it comes from the record itself.

Usage: python tools/migrate_ledger_timestamps.py [--apply]
"""
import json, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "data/council_ledger.json"
LEGACY = "2026-08-23 18:30:00"


def fmt(secs: int) -> str:
    return datetime.fromtimestamp(secs, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def main() -> int:
    apply = "--apply" in sys.argv
    recs = json.loads(LEDGER.read_text(encoding="utf-8"))
    touched = 0
    proposals = 0
    skipped_no_ts = 0
    remaining_after = 0

    for r in recs:
        ts = r.get("timestamp")
        dels = r.get("deliberations") or []
        hit = [d for d in dels if d.get("timestamp") == LEGACY]
        if not hit:
            continue
        if not isinstance(ts, int):
            skipped_no_ts += 1
            continue
        proposals += 1
        derived = fmt(ts)
        for d in hit:
            d["timestamp"] = derived
            d["timestamp_legacy_literal"] = LEGACY
            d["timestamp_source"] = "proposal_time"
            touched += 1

    for r in recs:
        remaining_after += sum(1 for d in (r.get("deliberations") or []) if d.get("timestamp") == LEGACY)

    print(f"proposals with the literal : {proposals}")
    print(f"deliberation timestamps    : {touched}")
    print(f"skipped (no unix timestamp): {skipped_no_ts}")
    print(f"literal remaining after    : {remaining_after}")
    if skipped_no_ts:
        print("  REFUSING to write: a record without its own timestamp cannot be derived, and guessing is what caused this.")
        return 1
    if remaining_after:
        print("  REFUSING to write: the migration did not remove every instance")
        return 1
    if not apply:
        print("\ndry run; re-run with --apply to write")
        return 0

    tmp = LEDGER.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(recs, indent=2), encoding="utf-8")
    tmp.replace(LEDGER)
    print(f"wrote {LEDGER} ({LEDGER.stat().st_size} bytes)")
    return 0 if touched > 0 else 1


if __name__ == "__main__":
    sys.exit(main())

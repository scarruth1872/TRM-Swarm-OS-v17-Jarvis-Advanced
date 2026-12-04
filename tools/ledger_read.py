"""Read the council ledger correctly: compacted snapshot + append-only journal.

`data/council_ledger.json` is the COMPACTED SNAPSHOT: the whole proposal history, pretty-
printed, and the source of truth once compacted. `data/council_ledger.jsonl` is the journal
of records that CHANGED since the last compaction, one per line:

    {"id": <proposal id>, "record": {...}}

It is an UPSERT log: a later line for an id replaces an earlier one, an id absent from the
snapshot is appended, and an id present in both is replaced by the journal's (newer) record.
The writer folds the journal into the snapshot every 64 appended records and only then
empties the journal, so the journal can hold up to 63 records.

Why this module exists: reading the array alone silently misses every record written since
the last compaction. That is not a hypothetical - it is up to 64 proposals, and a tool that
counts, samples or migrates them would report a ledger that is quietly out of date. The
merge lives here once instead of being copy-pasted into each reader.

Usage:
    from ledger_read import load_proposals, compact_ledger
    recs = load_proposals()                      # snapshot + journal, merged
    print(len(recs), "proposals")
    # after mutating recs, fold them back in and empty the journal:
    compact_ledger(recs)
"""
from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "data" / "council_ledger.json"
JOURNAL = ROOT / "data" / "council_ledger.jsonl"


def journal_path(array: Path) -> Path:
    """The journal that belongs to a snapshot: same name, .jsonl suffix."""
    return array.with_suffix(".jsonl")


def load_proposals_with_pending(path: Path | str | None = None) -> tuple[list[dict], int]:
    """Snapshot + journal upserted by id. Returns (records, journal_lines_applied).

    A torn final line (a crash landed inside the last append) is skipped rather than
    raising: one unreadable line must not make the whole ledger unreadable. The count of
    applied lines is returned so a caller can tell whether the array alone was current.
    """
    array = Path(path) if path is not None else LEDGER
    records: list[dict] = json.loads(array.read_text(encoding="utf-8"))
    journal = journal_path(array)
    if not journal.exists():
        return records, 0

    index: dict[int, int] = {}
    for i, r in enumerate(records):
        if isinstance(r, dict) and isinstance(r.get("id"), int):
            index[r["id"]] = i

    applied = 0
    for line in journal.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue  # torn tail: the record it carried never reached the disk intact
        rid, rec = entry.get("id"), entry.get("record")
        if not isinstance(rid, int) or not isinstance(rec, dict):
            continue
        if rid in index:
            records[index[rid]] = rec
        else:
            index[rid] = len(records)
            records.append(rec)
        applied += 1
    return records, applied


def load_proposals(path: Path | str | None = None) -> list[dict]:
    """The ledger as every reader should see it: snapshot with the journal folded over it."""
    return load_proposals_with_pending(path)[0]


def compact_ledger(records: list[dict], path: Path | str | None = None) -> int:
    """Write the snapshot and then empty the journal. Returns the snapshot size in bytes.

    ORDER IS LOAD-BEARING - DO NOT SWAP THESE TWO STEPS.

    1. Write and fsync the array that already contains every journalled record.
    2. Only then truncate the journal.

    A crash between (1) and (2) leaves a journal whose records the array also holds; the
    reader upserts them by id, so duplicates are absorbed and nothing is lost. The reverse
    order would empty the journal first, and a crash in the gap would delete every record
    written since the last compaction.
    """
    array = Path(path) if path is not None else LEDGER
    journal = journal_path(array)
    tmp = array.with_suffix(array.suffix + ".tmp")

    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(records, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, array)  # atomic replace: a reader sees the old or the new array

    with open(journal, "w", encoding="utf-8") as f:
        f.flush()
        os.fsync(f.fileno())
    return array.stat().st_size


if __name__ == "__main__":
    recs, pending = load_proposals_with_pending()
    print(f"proposals {len(recs)} | journal lines applied {pending} | snapshot {LEDGER}")

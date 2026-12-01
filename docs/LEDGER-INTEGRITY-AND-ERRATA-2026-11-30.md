# System event ledger — integrity, and 153 sealed contradictions left in place

Tool: `tools/ledger_audit.py` (re-runnable, `--json`, `--since N`, `--all`, `--out`). Report served by the kernel at
`GET /ledger/integrity` from `data/ledger_audit.json`.

## The scheme, taken from the writer and not assumed

`swarm_v2/core/audit_legacy_event_stream.py` defines both halves, so the audit imports the same rule instead of
re-inventing it:

```
compute_event_hash(payload) = sha256(json.dumps(payload, sort_keys=True))
GENESIS_HASH              = "0x4D4F4E4144000001" + "0" * 48
```

The record is hashed **without** its `hash` field and **with** `prev_hash` included. Establishing this first matters:
hashing the whole line and comparing would report every one of 39,129 records as tampered, and a check that fails
everything is a broken check.

## Two numbers, never one

| measure | rate | meaning |
|---|---|---|
| hash recompute | **39,129 / 39,129** | each `hash` rederived from the record's own bytes |
| chain links | **0 breaks** | `prev_hash[i] == hash[i-1]` throughout, genesis correct |
| sequence | **contiguous 1..39,129**, 0 duplicates, 0 torn lines | no unlocked append |
| claim rederive | **38,976 / 39,129** | `phoenix_status` vs the V_PHOENIX rule |

The second number is the point. A perfect chain proves a record was not edited after it was written; it says nothing about whether the record's own status field is true. The ledger has 9,289 `PARTIAL` and 29,840 `CONFIRMED` records, of which **153 carry `phoenix_status: CONFIRMED` beside `severity: WARNING`** (`data/ledger_audit.json`).

## The 153, recorded and deliberately not rewritten

| field | value |
|---|---|
| count | 153 |
| seq range | 23,985 .. 32,879 |
| dates | 2026-11-04T13:46:53Z .. 2026-11-12T03:30:58Z |
| severity | WARNING — all 153 |
| by source | `cognitive_ingestion` 149, `app_v2_lifespan` 4 |
| offenders after 2026-11-12 | **0** |

The writer at `swarm_v2/core/cognitive_ingestion_engine.py` already derives the status from the block's own content,
with the measurement and the date recorded in its own comment (2026-11-12, 147 sealed blocks at the time). Every offender
predates that change and none has been written since, which the audit asserts as `offenders_after`.

They are **not rewritten**. Re-sealing them would break the chain that proves they were never edited, and it would
destroy the evidence that the writer was defective. The count lives in the report instead, which is what an errata is.

`app_v2_lifespan` accounts for 4 of them — a second writer with the same defect shape, exactly the case the skill warns
about: one writer with a literal default is a bug, two is a shared convention. Both are quiescent since 2026-11-12.

## Correction: the council ledger has no chain at all

`docs/E2E-PLATFORM-TEST-2026-11-30.md` §F3 said the council ledger's chain was "not verifiable from this endpoint". That
was too generous. `data/council_ledger.json` is a **plain JSON array of 1,649 proposal records** with no `seq`, no
`hash`, no `prev_hash` — there is no chain to verify, and the endpoint exposes none because none exists. The chained
artifact is the separate `swarm_v2_global_memory/system_event_ledger.jsonl` audited above.

What the council ledger *does* support is claim re-derivation, and that was checked: **1,648/1,648** recorded phases
follow from their own vote counts at a quorum of 10 of 14, and the 28 entries whose totals do not sum to 14 are exactly
the 28 `STALLED` proposals.

## What the endpoint will not claim

`GET /ledger/integrity` returns `verified_here: false` and `source: tools/ledger_audit.py` (`trm_uefi_kernel/host_council_server/src/main.rs`). The chain is not re-verified in Rust: the hash covers Python's `json.dumps(sort_keys=True)` serialization, and a second implementation would disagree on float or escape formatting, reporting every record as tampered. So the route serves `measured_at`, `ledger_mtime` and `report_stale` from `trm_uefi_kernel/host_council_server/src/main.rs`; `report_stale` is true when the ledger has been appended since the audit ran, and the route says plainly it did not check the chain itself.

## What this does not prove

- The chain proves integrity, not truth. 38,976 status claims agree with their own content; the other 153 are recorded
  above. Neither number says the events themselves happened.
- The ledger has not grown since 2026-11-28T14:14:58Z. This audit says the file is intact; it says nothing about
  whether every writer is currently running.
- `data/council_ledger.json` has no chain, so no statement in this document attests to the council records' integrity
  beyond the claim re-derivation above.

## Reproduce

```
python tools/ledger_audit.py                       # summary; exit 1 only on a chain break, torn line, dup seq, or a NEW offender
python tools/ledger_audit.py --json --out data/ledger_audit.json
curl -s http://127.0.0.1:8022/ledger/integrity
```

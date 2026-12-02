# Council ledger timestamps — the 22,638 migrated stamps

Tool: `tools/migrate_ledger_timestamps.py` (dry run by default, `--apply` to write). Backup:
`backups/council_ledger.pre-timestamp-migration-20261202.json` (16,779,457 bytes, gitignored).

## What was wrong

Every deliberation comment in `data/council_ledger.json` carried the literal `"2026-08-23 18:30:00"` — a date months before most of the proposals existed, because the value was typed rather than measured (`trm_uefi_kernel/host_council_server/src/main.rs`). **1,617 proposals carried it across 22,638 deliberation records** (`tools/migrate_ledger_timestamps.py` counts both). The writer now derives a real timestamp, so those stored records were the only remaining false statement.

## What was done

Each of the 22,638 stamps was replaced with that proposal's own recorded time — `timestamp`, the proposal's unix time,
which is when the deliberation was recorded. The value is derived from the record, not invented.

Two fields travel with every migrated deliberation, so the evidence survives the correction:

| field | value |
|---|---|
| `timestamp_source` | `proposal_time` |
| `timestamp_legacy_literal` | `2026-08-23 18:30:00` — what the field used to say |

The tool refuses to write when a record has no unix `timestamp` (a guess is what caused this) and refuses when any
instance would survive the pass.

## Verification

- **0** legacy literals remain in the file; **1,617** proposals migrated, **22,638** stamps, **0** skipped.
- For every migrated proposal the 14 deliberation timestamps equal the proposal's own time: checked on the first and
  last migrated record (id 1001 → `2026-10-29 23:46:37`, id 2648 → `2026-11-30 17:18:40`).
- The kernel serves the migrated values: `GET /council/deliberate/2648` returns `2026-11-30 17:18:40`, and
  `GET /council/ledger` still returns all 1,649 entries with **0** literals.
- The service does not rewrite the file: its mtime is unchanged after restart and after serving both endpoints.
- `data/council_ledger.json` is untracked runtime state, so the migration does not alter the repository diff.

## Why a migration here, when the event ledger keeps its errata

The 153 contradicted `phoenix_status` values in `swarm_v2_global_memory/system_event_ledger.jsonl` are **not** rewritten,
because re-sealing them would break the hash chain that proves they were never edited, and that chain is the evidence.
`data/council_ledger.json` has no chain — `docs/LEDGER-INTEGRITY-AND-ERRATA-2026-11-30.md` corrected an earlier claim of
mine on exactly this point. It is a plain array, so nothing is broken by correcting a field, and a value a reader is
shown as the time of deliberation must not be a constant.

The original literal is preserved per deliberation rather than deleted, so the record of the defect outlives the fix.

## The writer path is proven, not assumed

`swarm_v2/app_v2.py:357` writes a WARNING shutdown with **no explicit** `phoenix_status`, so its correctness rests
entirely on the writer's derivation — and no WARNING has been written since the fix, leaving that path unexercised.
`tools/ledger_writer_proof.py` exercises it against a temp ledger (5/5):

| check | result |
|---|---|
| WARNING with no explicit status | `PARTIAL` |
| INFO | `CONFIRMED` |
| explicit status wins | `PARTIAL` |
| chain intact | 3 records |
| hashes rederive | `sha256` with `sort_keys=True` |

The origin of the 153 is now explained rather than merely counted: records before 2026-11-03 were re-sealed by the audit pass, which derives the status; records written between 2026-11-03 and 2026-11-12 went through the `record()` default that stamped the literal `CONFIRMED` (`swarm_v2/core/cognitive_ingestion_engine.py`); after the 2026-11-12 fix every record derives.

## What this does not do

- It does not attest that the proposal times themselves are right, only that the deliberation field now says what the
  proposal record says.
- It does not add a hash chain to the council ledger. That artifact remains un-chained; the chained ledger is
  `swarm_v2_global_memory/system_event_ledger.jsonl`.
- It does not touch `system_event_ledger.jsonl` or its 153 errata.

## Reproduce

```
python tools/migrate_ledger_timestamps.py            # dry run: counts and refusals, writes nothing
python tools/migrate_ledger_timestamps.py --apply
python tools/ledger_writer_proof.py                  # 5/5 on a temp ledger
```

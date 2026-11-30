# Cron audit — 2026-11-30

Thirteen scheduled jobs. All fire on time and exit 0 (998 completed, 2 `missed` collapsed catch-ups on the 5-minute
federation tick). Mechanically healthy is not the same as honest, so each job's *output* was read and checked against
the thing it claims to measure. Four gaps were found and closed.

## What each job actually does

| job | schedule | verdict |
|---|---|---|
| hourly heartbeat | `:00` | OK — kernel/services/anomaly, voltage now measured |
| daily health | 06:00 | OK — 14 experts, 6/6 endpoints, honest `unmeasured` for invariance |
| wisdom pipeline | 06:00 | **was duplicating + shipping canned insights — fixed** |
| weekly evolution / security / skills | Mon 05/07/08 | OK — ran a day late Nov 24 via catch-up, next Nov 30 |
| learning loop | every 6 h | **was printing a structural zero as a measurement — fixed** |
| federation tick | 5 min | OK — silent by design, hysteresis-confirmed, prints on peer-set change |
| kanban check / poster / closer | daily + hourly | OK — poster posts only defects (0 now); closer refused to close 6 (5 seeded, 1 unverifiable) |
| telegram digest | 07:00 | OK — `delivery_outcome: delivered` |
| telegram transport | `:15` | OK — silent = healthy, alerts on any failure with zero recoveries |

## Gap 1 — wisdom store duplicated and called the copies "new"

783 index entries, 593 unique articles. The index grew by a flat 38 a day while the feed was the same day to day,
because the article identity changed every morning: the writer appended `" — <source> <Month DD YYYY>"` to the title,
and `seen_titles = set()` was declared but **never used** — all three harvest loops appended unconditionally.

Fixed in `uqi-platform/scripts/harvest_wisdom_v2.py`:
- identity is now **dual-key** — URL when present *and* the title with the date suffix, HTML entities and tags
  stripped. Both are needed: entries written before today carry no `source_url` and can only be matched on title,
  while new ones are URL-keyed, and comparing one key type against the other never matches across that boundary.
- the index keeps `source_url` and `harvest_date`; the title no longer embeds the harvest day.
- the report prints `New entries added: N (skipped as already indexed: M)`.

Verified by re-running immediately against the same feeds: **Wrote 0 wisdom files (38 already indexed, skipped)**.
Index deduplicated 783 → 593 in `scripts/dedupe_wisdom_store.py`, with a tarball backup taken in the same operation.

## Gap 2 — 547 files written as `wisom_`

Fixed forward in all three writers. Existing files are **not** renamed: their ids are cited by name inside other
entries' insight text (`"extends -> wisom_4a8b3d1f2c75 ..."`), so renaming would break real references to fix a
cosmetic defect.

## Gap 3 — insights were boilerplate presented as findings

`generate_insights()` is ~20 keyword-triggered templates, each stamped confidence 0.75–0.85, carrying specifics the
article may never state ("Google reports first negative quarter due to AI capex", "Anthropic Opus 5"). The 6,908
"insights" were mostly those strings.

Every generated insight now carries `template: true` and a `basis` saying the sentence is boilerplate whose specifics
are not verified against the article. In the existing store, **94 sentences across 85 files** matched a template
literal exactly and were marked; **684 files hold genuinely different prose with cross-references and were left
unmarked** — mislabelling those would have been the same error in the opposite direction.

## Gap 4 — `total_usages=0` was a missing instrument, not a measurement

`current_learned_skills.json` carries `stats.total_usages` and `stats.log_entries`, and **nothing on the platform ever
increments either**: there is no apply/invoke route for a learned skill. The learning loop and skill report printed
`0`, which reads as "never used".

The kernel now publishes `stats_instrumented: false` with a basis, and lists both fields in `unmeasured`; both cron
reports print `UNMEASURED` plus that basis. Instrumenting for real needs a call site that does not exist yet —
marking it is the honest option until one does.

## Voltage — it was a stale process, not a broken reader

The heartbeat reported `v_core: None`, `HWiNFO shared memory not enabled` on every run. The mapping
`Global\HWiNFO_SENS_SM2` **is** now openable and `/health` reads **v_core 1.44 V, 413 readings, source HWiNFO64 SM2**.
The cause was timing: HWiNFO began publishing when `HWiNFO64.INI` gained `SensorsSM=1` at 09:28 today, while the
07:00 heartbeat predated it. No code change was needed; the job was reporting the truth at the moment it ran.

Note `v_ddr` is labelled `WMI Win32_PhysicalMemory.ConfiguredVoltage (SPD configured, not a live rail)` — the platform
already distinguishes a configured value from a measured rail, which is the behaviour to keep.

## Not a gap

`executions.db` is a 1,000-row ring buffer, so weekly-job history is not in it — but the durable record is
`cron/output/<job_id>/`, which holds 20–21 files per weekly job. The DB is the live queue, not the archive.

## Still open

`TASK-USR-0017` sits permanently open: it is a wet-lab provenance audit whose claim the closer has no rule to verify.
It needs a human decision about what would count as evidence, not a code fix.

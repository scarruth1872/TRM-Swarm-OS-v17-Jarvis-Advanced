# End-to-end platform test — 2026-11-30

**Scope: this machine, loopback only, no external target, no destructive write.** The council's own record is read, one
proposal is submitted, nothing is deleted. Harness: `tools/e2e_platform_test.py` (16 arms) plus the council probes in
this document; every number below was read back from the platform, not recalled.

## 1. Functional pipeline — one artifact through six subsystems

A document (`docs/TASKS-571-600-RUN-2026-11-30.md`) is parsed, its evidence spans resolved, a claim taken from it
checked, the same claim fact-checked and quantified, and then **those subsystem verdicts are asserted as facts** so the
reasoner concludes over them. 17/17 arms pass.

| # | arm | result |
|---|---|---|
| 1 | document understanding | 200, sections returned |
| 2 | claim selection | one sentence with exactly one number |
| 3 | evidence extraction | 40 spans, `unresolved: 0` |
| 4 | claim verification | SUPPORTED, coverage 0.8 |
| 5 | negative control (number 17.09→26.09) | REFUTED |
| 6 | fact checking | SUPPORTED |
| 7 | uncertainty quantification | p_support 0.9645 |
| 8 | **three stages agree** | claim / factcheck / uncertainty all SUPPORTED |
| 9 | forward chaining over the verdicts | 3 rules fired, `trustworthy_answer = TRUE` |
| 10 | explainable derivation | 416-char derivation tree |
| 11 | **fail correctly** (withhold `corpus_fresh`) | `trustworthy_answer = UNKNOWN` |
| 12 | aggregate report | blocking 0, missing 0, CLEAN |
| 13 | fuzz, 40 requests × 5 endpoints | 28 4xx, 12 2xx, **0 defects** |
| 14 | type confusion on 4 fields | 4/4 rejected as 4xx, no 5xx |
| 15 | `k = 2^63−1` | 200 in 0.02 s |
| 16 | path traversal on `/kv/report` | no out-of-tree marker in the body |
| 17 | ledger integrity is self-describing | 39,129 records, hash 39129/39129, `verified_here: false` |

Arm 11 is the one that makes the run mean something: removing one premise moves the conclusion from TRUE to UNKNOWN
rather than leaving it TRUE.

## 2. Council — a live proposal, not a stored one

`POST /council/propose` with a substantive topic (retire task 574 until a gated analogy beats zero-delta on held-out
compounds). Result read back from the platform:

- proposal **2649**, **14 deliberations**, terminal phase **REJECTED** in **5 s**
- `k3: {and: -1, or: -1, unknown: 0}`, `approvals 0 / rejections 14 / abstentions 0`
- the response states that `EVALUATING` plus `deliberation_mode=pending` is a transient state and that a reading
  taken before roughly 38 s is not a verdict — the note is produced by
  `trm_uefi_kernel/host_council_server/src/main.rs`, and it is the reason this run waited for a terminal phase
  instead of reading the first reply.

The council rejected the proposal. That is a real verdict about a real question, and it is recorded as one.

## 3. Findings

### F1 — every deliberation carried one hardcoded timestamp (FIXED forward)

`trm_uefi_kernel/host_council_server/src/main.rs` stamped each of the 14 comments with the literal
`"2026-08-23 18:30:00"`. Sampled 25 of 1,648 proposals including the newest: **25/25 had all 14 deliberations at that
one instant**, a date months before most of the proposals existed.

Replaced with `now_utc_string()` (Hinnant's civil-from-days), computed once per proposal. Checked on proposal 2649 via
`GET /council/deliberate/2649`, whose deliberations now read **`2026-12-01 02:14:25`** against a system clock of `2026-12-01 02:14:01`.

**Also fixed, 2026-12-02:** the 22,638 stored stamps in `data/council_ledger.json` were migrated to each proposal's own recorded time (`tools/migrate_ledger_timestamps.py`, backup at `backups/council_ledger.pre-timestamp-migration-20261202.json`), with the original literal preserved per deliberation in `timestamp_legacy_literal`. 0 remain, and `GET /council/deliberate/2648` now serves `2026-11-30 17:18:40`. See `docs/COUNCIL-LEDGER-TIMESTAMP-MIGRATION-2026-12-02.md`.

### F2 — the deliberation comment's `trit` is not the vote

Every comment reads `ssm trit=0 proj=+0.0000 amb=1.00 ... readout=abstain-`, while the same proposal reports
`k3.unknown: 0` and 14 rejections. Both are real: the comment carries the SSM projection, the vote comes from the K3
head. A reader comparing them sees a contradiction that the record never explains.

I nearly filed this as an arithmetic failure — recomputing the K3 fold from the comment trits mismatched 5/5. That
recomputation was **invalid**: it used the wrong artefact (the SSM readout) as if it were the vote. Recorded here so the
false finding is not repeated.

### F3 — the council ledger has no chain (corrected 2026-11-30, same day)

I first wrote that the council ledger's chain was "not verifiable from this endpoint". That was too generous.
`data/council_ledger.json` is a plain JSON array of 1,649 proposal records with no `seq`, `hash` or `prev_hash`, so
there is no chain to verify — `/council/ledger` exposes none because none exists.

The hash-chained artifact is `swarm_v2_global_memory/system_event_ledger.jsonl`, and it was audited properly with
`tools/ledger_audit.py`: **39,129/39,129 hashes rederive, 0 chain breaks, genesis correct, 0 torn lines, seq contiguous
1..39,129**. Its claim field is separate: 153 records carry `phoenix_status: CONFIRMED` with `severity: WARNING` (`data/ledger_audit.json`), all written between 2026-11-04 and 2026-11-12, none since the writer began deriving the status. They are recorded as errata in `docs/LEDGER-INTEGRITY-AND-ERRATA-2026-11-30.md` and not rewritten. Served at `GET /ledger/integrity` (`trm_uefi_kernel/host_council_server/src/main.rs`), which states `verified_here: false` because the chain is verified in Python, not in the kernel.

### F4 — the governance arithmetic holds (positive)

Every recorded phase follows from its own vote counts: **1,648/1,648**, with the quorum at 10 of 14. Zero entries
reported duplicate vote records.

### F5 — the 28 anomalies are the 28 stalled proposals

28 entries have `approve+reject+abstain != 14`. Those are exactly the 28 `STALLED` proposals the status endpoint reports
(`stalled: 28`) — a stalled vote has missing records by construction, so the totals are consistent with the phase rather
than contradicting it.

### F6 — the ledger is honest about not being Byzantine

Each entry's `quorum_evidence` states: *"single process, one host: agreement over 14 in-process agents is not Byzantine
fault tolerance (f=0 failure domains)"*. `deliberation_mode` reads `ssm-k3 (no model)`. The record does not overclaim.

## 4. What did not break

- 40 hostile requests across 5 endpoints: no 5xx, no hang, no panic.
- Type confusion on `claim`, `k`, `rules`, `paths`: all rejected as 4xx.
- `k = 9223372036854775807`: clamped, 0.02 s.
- Traversal strings (`../../../../Windows/win.ini`, `/etc/passwd`, absolute Windows path): no out-of-tree content in any
  response.
- A stale corpus is refused, not guessed at: with 6 documents newer than the index, `trustworthy_answer` came back
  UNKNOWN until the index was rebuilt to v7.

## 5. Not tested, and why

- **Multi-host federation** — the box is one host; `federation/dispatch` needs a second node that does not exist here.
- **Real concurrency under 4 simultaneous proposals** — the skill records 0 verdicts in 240 s for that shape; this run
  used one proposal, so it does not re-test the stall.
- **Physical/remote attack surface** — the service binds loopback; there is no off-box path to assess.

## 6. Reproduce

```
python tools/e2e_platform_test.py          # 16 arms, exits non-zero on any failure
bash tools/run_571_600.sh                  # 26 harnesses for tasks 571-600
# $TOK is read from the council token file under C:/ProgramData/trm (never printed)
curl -s -X POST -H "X-Council-Token: $TOK" \
     -d '{"topic":"..."}' http://127.0.0.1:8022/council/propose
```

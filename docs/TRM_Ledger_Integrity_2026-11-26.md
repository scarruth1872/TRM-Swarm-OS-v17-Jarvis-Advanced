# Ledger integrity: persist-on-create, startup recovery, reaper — PASSED

**2026-11-26.** Pre-registered in `docs/ledger_integrity_prereg_2026-11-26.json` before any code changed.

## What was wrong

The ledger was only written **after** a proposal settled, in place, non-atomically:

- Proposal **2621 vanished entirely** when its process was killed — no record the act was attempted.
- Proposals **2259–2285 (27)** sat in `EVALUATING` forever after a vote-model kill, with zero votes.
- A kill during the ledger write would leave truncated JSON, and `load_ledger` returning `None` silently
  starts on an **empty** ledger — every proposal lost with no error.
- Votes lived only in memory until settle, so a mid-flight kill lost every trit that had been computed.

## What was built

| piece | rule | file |
|---|---|---|
| Atomic write | temp file → `sync_all` → rename over the live ledger; direct-write fallback if the rename is refused | `main.rs` `save_ledger` |
| Write-ahead record | the `EVALUATING` placeholder is flushed **before** the worker is dispatched | `spawn_proposal_evaluation` |
| Vote journal | one fsynced line per agent the instant it finishes (`data/council_votes.jsonl`) | `journal_vote`, hooked at each `h.join()` |
| Startup recovery | every `EVALUATING` on load → `STALLED`, trits restored from the journal | `recover_stalled_on_startup` |
| Runtime reaper | >300 s and below quorum → `STALLED`, trits preserved; ±30 s sweep thread | `sweep_stalled`, `stall_decision` |
| Stats isolation | `evaluating` and `stalled` published as their own counters | `GET /council/status` |

The stall rule is a pure predicate (`stall_decision`) so the boundary is testable without I/O: exactly
300 s is **not** stalled, 301 s is; **≥10 votes is never reaped** because quorum was reached and the settle
path owns it.

## Acceptance, measured

| criterion | result |
|---|---|
| a1 backfill | `EVALUATING 0`, `STALLED 27` ✔ |
| a2 counters unchanged | REJECTED 746, CONSENSUS 164, ENACTED 23, NO_CONSENSUS 629, ESCALATED 3, UNDECIDED 28 — **byte-identical**, total 1620 ✔ |
| a3 killed proposal never absent | posted a proposal, killed the kernel after 5 votes → record reads `STALLED`, `stalled:startup-recovery(5 votes recovered from journal)` ✔ |
| a4 partial trits preserved | **5 votes on the record**, `approve/reject/abstain = 0/0/0` ✔ |
| a5 suite | **136 tests pass** (132 + 4 new) ✔ |

The crash test posted and lost **id 2621 again** — and this time it survived, because the ID is assigned,
flushed and journaled before dispatch. `stats.stalled` went 27 → 28 and `total_proposals` 1620 → 1621 with
no verdict counter moving, which is I6 exactly.

## Notes and one open item

- **STALLED is a terminal state, not a verdict.** It never increments approve/reject/abstain, so approval and
  timidity rates are untouched — the isolation is structural, not a filter.
- The 27 backfilled proposals carry `stalled:startup-recovery(0 votes reached the journal)` because the
  journal did not exist when they died. Their trits are genuinely unrecoverable; the honest record says so
  rather than reconstructing a plausible tally.
- **Open:** `data/council_votes.jsonl` grows without bound. It should be compacted once a proposal's record is
  final (rewrite the journal keeping only non-terminal proposals) — not done here, deliberately, because
  truncation is the one operation that can destroy the recovery evidence.

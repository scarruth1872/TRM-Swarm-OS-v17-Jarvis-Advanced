# Council stall counter and vote qualification — two defects and the fix

**Date:** 2026-12-03. **Tree:** branch snapshot HEAD `c162d43`, repo root `F:/Development sites/TRM-Swarm-OS-v2`.
**Scope:** `trm_uefi_kernel/host_council_server/src/main.rs` and `trm_uefi_kernel/src/council.rs`. No ledger record
was changed and no proposal was posted: this is a reporting fix, not a data migration. `data/council_ledger.json`
still holds its 1,649 records.

---

## 0. The running service still serves the old numbers

The process on `http://127.0.0.1:8022` is the pre-fix release binary, and it was not rebuilt or restarted for this
fix. `GET /council/status` answers `{"stalled": 28, "evaluating": 0, "stall_after_secs": 300,
"total_proposals": 1649}`, produced by the pre-fix line at trm_uefi_kernel/host_council_server/src/main.rs @4353.
Those numbers stay wrong on the wire until the parent stops the service, rebuilds from this tree, and starts it.

## 1. Defect 1 — the stall counter was a tombstone census, not a backlog

**What it counted.** Every record whose `phase` was `STALLED`, with no age bound, two lines away from
`stall_after_secs` so that it read as "proposals currently past the 300 s threshold": the pre-fix
`"stalled": st.proposals.iter().filter(|p| p.phase == "STALLED").count()` at
trm_uefi_kernel/host_council_server/src/main.rs @4353.

**Why the published number could never fall.**

- `STALLED` is terminal: `stall_decision` returns `None` for any phase other than `EVALUATING`, so the sweep can
  never revisit a stalled record — trm_uefi_kernel/host_council_server/src/main.rs @677.
- `recover_stalled_on_startup` writes `STALLED` at boot with no age check — trm_uefi_kernel/host_council_server/src/main.rs @658.
- `sweep_stalled` is the only other writer, and it also only writes that terminal phase — trm_uefi_kernel/host_council_server/src/main.rs @694.
- No route reopens a record: `GET /council/deliberate/{id}` is GET-only at
  trm_uefi_kernel/host_council_server/src/main.rs @4734, and `POST /council/propose` only allocates a fresh id at
  trm_uefi_kernel/host_council_server/src/main.rs @5336.

So the field was monotonically non-decreasing by construction: the 28 records behind it are ids 2259–2285 (27, a re-submission of topics already decided at 2028–2054) and 2621 (an operator proposal killed after 5 votes) — data/council_ledger.json.

**The fix.** Three fields instead of one, computed by pure arithmetic at trm_uefi_kernel/host_council_server/src/main.rs @4347:

| field | meaning |
|---|---|
| `stalled` | non-terminal proposals with age > `stall_after_secs`. Real backlog; this number can fall. |
| `stalled_terminal_historical` | records already marked `STALLED`. Terminal tombstones; can only grow. |
| `stalled_total` | the sum of both buckets, so neither hides the other |
| `stalled_definition` | one sentence stating the above in the payload itself |

The arithmetic is `stall_census` at trm_uefi_kernel/src/council.rs @277, with the terminal set in
`phase_is_terminal` at trm_uefi_kernel/src/council.rs @257. The boundary matches the sweep: an age equal to the
threshold is not counted (the sweep uses `<=`), tested at trm_uefi_kernel/kernel_tests/src/lib.rs @2254.

**What the patched source publishes on the current ledger:** `stalled` 0, `stalled_terminal_historical` 28,
`stalled_total` 28, `evaluating` 0, classified from data/council_ledger.json by
trm_uefi_kernel/src/council.rs @277. That reads as "nothing is stuck now; 28 tombstones exist and are still
reported", which is the distinction the old single field erased.

## 2. Defect 2 — vote qualification counted folded counters, not votes

**What it counted.** The pre-fix `vote_qualification_json` built its tally from
`p.approve_count as u64, p.abstain_count as u64, p.reject_count as u64` at
trm_uefi_kernel/host_council_server/src/main.rs @477 (pre-fix lines 477–480). Those counters are written at settle
time only. A proposal killed mid-deliberation and recovered from the vote journal keeps its trits in `votes` but
its counters stay `0/0/0`.

**Evidence.** `GET /council/proposal/2621` served five vote records — Hermes `+1`, Jarvis `0`, Bridge `0`, Shield `0`, Logic `+1` — while its `vote_qualification` read `counts_line: "A0/R0/Ab0/14"` and the note "only 0 of 14 agents voted a position" — data/council_ledger.json. The payload contradicted itself in one object.

**The fix.** The tally is derived from `p.votes`, the same array this endpoint serves, at
trm_uefi_kernel/host_council_server/src/main.rs @470. Rules, all in `tally_from_votes` at
trm_uefi_kernel/src/council.rs @302:

- one vote per distinct agent; the last trit wins, matching the settle-path `BTreeMap` tally at
  trm_uefi_kernel/host_council_server/src/main.rs @3047, so duplicate submissions cannot inflate a count;
- `eligible` is the council size (14), or the distinct-voter count if that ever exceeds it — never the raw record
  count;
- a `counts_source` field names the source: `votes[] (distinct agents, last trit wins)`.

**What 2621 reports now:** `A2/R0/Ab3/14`, `decided_by` 2, `qualified` false — data/council_ledger.json. Still not
a quorum (and the note says so), but no longer a claim of zero votes beside five served votes.

**Blast radius on existing records.** Of the 1,649 ledger records, exactly one changes its counts line — id 2621 — data/council_ledger.json. The other 1,648 already had `votes` that agreed with their folded counters.

## 3. The exact change

| location | before | after |
|---|---|---|
| trm_uefi_kernel/host_council_server/src/main.rs @4353 | `"stalled": st.proposals.iter().filter(|p| p.phase == "STALLED").count(),` | `"stalled": census.open_past_threshold,` plus `"stalled_terminal_historical"`, `"stalled_total"`, `"stalled_definition"` at trm_uefi_kernel/host_council_server/src/main.rs @4373 |
| trm_uefi_kernel/host_council_server/src/main.rs @477 | counts from `approve_count/abstain_count/reject_count` | counts from `p.votes` via `council::tally_from_votes` at trm_uefi_kernel/host_council_server/src/main.rs @486 |
| trm_uefi_kernel/src/council.rs @277 | (no such function) | `stall_census`, `phase_is_terminal`, `tally_from_votes` — trm_uefi_kernel/src/council.rs @257 |

## 4. Tests

New test module `council_reporting_tests` at trm_uefi_kernel/kernel_tests/src/lib.rs @2225. Each test calls the
same library functions the server calls, not a copy:

- `a_stalled_tombstone_is_historical_not_current_backlog` — pins defect 1: a `STALLED` record older than the
  threshold is absent from the current count and present in the historical total
  (trm_uefi_kernel/kernel_tests/src/lib.rs @2236).
- `the_census_boundary_matches_the_sweep_boundary` — age equal to the threshold is not stalled
  (trm_uefi_kernel/kernel_tests/src/lib.rs @2254).
- `only_stalled_records_are_historical_tombstones` — settled verdicts are neither backlog nor tombstones
  (trm_uefi_kernel/kernel_tests/src/lib.rs @2265).
- `five_position_votes_read_as_five_not_zero` — pins defect 2: five approving records read as `A5/R0/Ab0/14`,
  never `0 of 14` (trm_uefi_kernel/kernel_tests/src/lib.rs @2277).
- `recovered_proposal_2621_reports_its_two_approvals_and_three_abstentions` — the real recovered record is
  `A2/R0/Ab3/14` (trm_uefi_kernel/kernel_tests/src/lib.rs @2295).
- `duplicate_vote_records_from_one_agent_count_once` — duplicates do not inflate the tally, `eligible` stays 14
  (trm_uefi_kernel/kernel_tests/src/lib.rs @2312).

Run from trm_uefi_kernel/kernel_tests with a separate target dir (the running exe holds the release target):

```
CARGO_TARGET_DIR=../target/verify cargo test --release --offline
```

Result: `test result: ok. 169 passed; 0 failed; 0 ignored` — trm_uefi_kernel/kernel_tests/src/lib.rs, six of them
the new module above. The module registry guard in that suite also stays green because the new arithmetic lives in
the existing `council` module rather than an unregistered new file.

Typecheck of the server: `cargo check --offline` from trm_uefi_kernel/host_council_server exits 0 with only
pre-existing warnings — trm_uefi_kernel/host_council_server/src/main.rs. No release build was run, because the
running executable is locked.

## 5. What this document does not claim

- The live endpoint was not fixed in place: it keeps answering `stalled: 28` from the pre-fix binary at
  trm_uefi_kernel/host_council_server/src/main.rs @4353 until the parent rebuilds and restarts.
- No `STALLED` record was resolved, re-run or deleted, and no proposal was submitted — data/council_ledger.json.
- This changes what the counter says, not whether the 28 records were correctly stalled in the first place; the
  triage of that question is docs/COUNCIL-STALL-TRIAGE-2026-12-03.md.

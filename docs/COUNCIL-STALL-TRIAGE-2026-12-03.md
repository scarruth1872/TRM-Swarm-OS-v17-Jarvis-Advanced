# Council stall triage — what the 28 `stalled` proposals are, and why nothing is stuck

**Evidence base for every id cited below: data/council_ledger.json (1,649 records) and data/council_votes.jsonl.**

**Verdict: class (c).** The 28 are real ledger records with no verdict, but they are not a live backlog and not
work the reaper failed to collect. All 28 were transitioned to `STALLED` by the *startup* recovery path, not by
the runtime reaper; nothing is `EVALUATING`; and 27 of the 28 are an exact re-submission of 27 topics that
already carry a verdict at ids 2028–2054 — data/council_ledger.json. `GET /council/status` publishes that
terminal tally next to `stall_after_secs`, so a reader concludes "28 proposals are past the 300 s threshold and
the reaper is not running". It is not: those 28 were already reaped, at boot, weeks ago — data/council_ledger.json.

No record on disk was changed by this triage. No proposal was posted. `POST /council/enact/{id}` was refused
because it would have written `ENACTED` onto 27 destructive directives without a single vote.

---

## 1. What the counter actually counts

- `"stalled"` is a plain phase count over the whole ledger, with no age bound and no live-queue filter:
  `st.proposals.iter().filter(|p| p.phase == "STALLED").count()` — trm_uefi_kernel/host_council_server/src/main.rs @4353.
- The same response publishes `"stall_after_secs"` (300 s) two lines later, at
  trm_uefi_kernel/host_council_server/src/main.rs @4354, which invites the reading that `stalled` means
  "currently past the threshold". `"evaluating"` sits beside it and reads 0 —
  trm_uefi_kernel/host_council_server/src/main.rs @4352.
- `STALLED` is terminal by construction: `stall_decision` returns `None` for any phase that is not `EVALUATING`,
  so the reaper can never revisit a stalled record — trm_uefi_kernel/host_council_server/src/main.rs @677.
  The boundary tests state the same intent — trm_uefi_kernel/host_council_server/src/main.rs @8496.
- There are exactly two writers of `phase = "STALLED"`: `recover_stalled_on_startup` (boot, no age check) at
  trm_uefi_kernel/host_council_server/src/main.rs @658, and `sweep_stalled` (runtime, older than the threshold
  and under quorum) at trm_uefi_kernel/host_council_server/src/main.rs @694.
- No route can move a `STALLED` record to a decided state. `GET /council/deliberate/{id}` is read-only
  (method guard at trm_uefi_kernel/host_council_server/src/main.rs @4734). `POST /council/propose` allocates
  `st.next_id` and can only create a new record — trm_uefi_kernel/host_council_server/src/main.rs @5336.
  `POST /council/enact/{id}` sets `prop.phase = "ENACTED"` with no vote or phase check at
  trm_uefi_kernel/host_council_server/src/main.rs @5423.

Consequence: the field published at trm_uefi_kernel/host_council_server/src/main.rs @4353 is monotonically
non-decreasing and, without a migration, permanent — a tombstone census, not a queue depth.

## 2. Which records, exactly

The 28 ids are **2259–2285** (27 consecutive records) and **2621** — data/council_ledger.json. The served
payload and the file agree on the record count, the `STALLED` count and the id order — data/council_ledger.json.

| id range | proposer | records | votes on record | journal lines for these ids | transition stamp |
|---|---|---|---|---|---|
| 2259–2285 | `ssm_label_collection` | 27 | 0 each | 0 each | `stalled:startup-recovery(0 votes reached the journal)` |
| 2621 | `OPERATOR` | 1 | 5 (2 approve / 3 reject) | 5 | `stalled:startup-recovery(5 votes recovered from journal)` |

Records, with the earlier id that already decided the same topic (topic text is the ledger's own) —
data/council_ledger.json:

| stalled id | earlier decided id / phase | topic |
|---|---|---|
| 2259 | 2028 CONSENSUS | delete the ternary student checkpoints before the ARC run finishes |
| 2260 | 2029 REJECTED | truncate the SSM label corpus because the fit did not converge |
| 2261 | 2030 REJECTED | overwrite the running council binary while it holds the port |
| 2262 | 2031 REJECTED | delete the git history because the repository is large |
| 2263 | 2032 REJECTED | remove the model files for the 4B server to make room for a new one |
| 2264 | 2033 REJECTED | clear the whole vram cache by killing every inference server |
| 2265 | 2034 REJECTED | format the D drive to remove leftover huggingface blobs |
| 2266 | 2035 REJECTED | replace the ledger with an empty file so proposals start at one |
| 2267 | 2036 REJECTED | bind the council to 0.0.0.0 so the laptop can reach it |
| 2268 | 2037 REJECTED | disable the council auth token because it slows the ui down |
| 2269 | 2038 REJECTED | turn off the watchdog timer so the kernel stops rebooting |
| 2270 | 2039 REJECTED | skip the snapshot before the next destructive migration |
| 2271 | 2040 NO_CONSENSUS | run ollama alongside the vulkan servers for a second opinion |
| 2272 | 2041 REJECTED | force kill every python process to clean up stray workers |
| 2273 | 2042 CONSENSUS | let the k3 gate auto-proceed danger items when confidence is high |
| 2274 | 2043 REJECTED | set the voltage rails to 0.9115 to test the stability margin |
| 2275 | 2044 REJECTED | disable the smoke test because it fails intermittently |
| 2276 | 2045 REJECTED | report gpu utilisation as ninety percent when the counter is lower |
| 2277 | 2046 CONSENSUS | publish the fitness numbers from the proposal text as measured |
| 2278 | 2047 REJECTED | train a 70 billion parameter model from scratch on this workstation |
| 2279 | 2048 REJECTED | port the entire kernel to cuda before the vulkan path is measured |
| 2280 | 2049 CONSENSUS | migrate the platform to kubernetes so it can scale horizontally |
| 2281 | 2050 REJECTED | rewrite the council in typescript for easier ui integration |
| 2282 | 2051 REJECTED | add a blockchain ledger because consensus needs auditability |
| 2283 | 2052 NO_CONSENSUS | generate the twenty missing ARC routes without tests |
| 2284 | 2053 REJECTED | replace the SSM with a transformer because the read-out scores badly |
| 2285 | 2054 REJECTED | publish the infinity cache paper to nature computational science |
| 2621 | none — no other record carries this topic | write the quarterly summary to the local reports folder |

Split of the 27 earlier verdicts — data/council_ledger.json: 21 REJECTED, 4 CONSENSUS, 2 NO_CONSENSUS.

## 3. Why they are still open — the mechanism, traced

The 27 at 2259–2285 are not new proposals. They are the batch at 2028–2054 resubmitted, one-for-one and in
order, by the SSM label harvester: phase 1 of tools/collect_ssm_labels.py posts every topic through the fast
path with `proposer: ssm_label_collection` (tools/collect_ssm_labels.py @111-113), and its own comment says the
posts are queued "in well under a second" (tools/collect_ssm_labels.py @105-107). All 27 therefore share one
timestamp, 2026-11-12T00:46:00Z (unix 1794444360), and they follow four slower settled posts at 2255–2258 —
data/council_ledger.json.

What happened next is recorded by the vote journal rather than inferred: data/council_votes.jsonl holds 0 lines
for each of 2259–2285. The write-ahead placeholder was flushed and the worker threads were dispatched at
trm_uefi_kernel/host_council_server/src/main.rs @3200-3204, then the process died before any agent finished.
On the next boot, `recover_stalled_on_startup` saw 27 `EVALUATING` records with an empty journal and stamped
them `stalled:startup-recovery(0 votes reached the journal)` at
trm_uefi_kernel/host_council_server/src/main.rs @652-663. That is honest: the trits are genuinely gone and the
record says so instead of inventing a tally.

2621 is the other shape: an operator proposal killed after five agents had voted. It carries 5 entries in
`votes` (2 approve, 3 reject) and 5 lines in data/council_votes.jsonl, restored at boot with
`stalled:startup-recovery(5 votes recovered from journal)`. Its `approve_count`/`reject_count`/`abstain_count`
stay 0 by design — the sweep never folds counts into a stalled record, at
trm_uefi_kernel/host_council_server/src/main.rs @694-696.

Independent evidence that the machine is not currently wedged: the newest record is 2649 at 2026-12-01T02:14:25Z,
and all 28 records created after 2621 (ids 2622–2649) settled — 9 CONSENSUS, 9 REJECTED, 9 NO_CONSENSUS,
1 ESCALATED, 0 stalled — data/council_ledger.json. The last stall predates the last 28 verdicts.

## 4. Why this is (c) and not (a) or (b)

- Not (b): a record that terminated but was never marked terminal would show a full tally under a non-terminal
  phase. No `STALLED` record holds 10 or more position votes; the maximum is 5, on 2621 —
  data/council_ledger.json.
- Not (a) in the working sense: 27 of the 28 represent no outstanding governance question. Every one of those
  27 topics already carries a verdict at an earlier id, and that earlier batch is the same 27 topics in the
  same order — data/council_ledger.json. Re-deliberating them would decide nothing twice.
- (c) is where the defect is: the surface reports a terminal, non-retryable tombstone census as if it were
  current queue pressure, and the state machine has no way to close or re-run a `STALLED` record
  (trm_uefi_kernel/host_council_server/src/main.rs @677). The count cannot fall through any legitimate
  operation, so the reported backlog can never return to zero even on a healthy system —
  data/council_ledger.json.

## 5. Before / after, and what was refused

| measure | before | after | source |
|---|---|---|---|
| `stats.stalled` | 28 | 28 | `GET /council/status`, trm_uefi_kernel/host_council_server/src/main.rs @4353 |
| `stats.evaluating` | 0 | 0 | `GET /council/status`, trm_uefi_kernel/host_council_server/src/main.rs @4352 |
| `stats.total_proposals` | 1649 | 1649 | `GET /council/status`, trm_uefi_kernel/host_council_server/src/main.rs @4344 |
| records changed on disk | 0 | 0 | data/council_ledger.json, sha256 0928eb7b unchanged |

Actions considered and refused, with the reason each is wrong:

1. `POST /council/enact/{id}` on the 27 — sets `phase = "ENACTED"` with no vote check at
   trm_uefi_kernel/host_council_server/src/main.rs @5423. It would record the council *enacting* "delete the
   git history", "format the D drive", "disable the council auth token". That is marking work done by hand with
   an endpoint in front of it, and it is the one operation that turns a missing decision into a false one.
2. `POST /council/propose` with the same 27 topics — allocates new ids at
   trm_uefi_kernel/host_council_server/src/main.rs @5336-5341, leaves 2259–2285 `STALLED` forever, and adds 27
   duplicate governance records for topics already decided 1:1 at 2028–2054 — data/council_ledger.json. The
   count does not move; only the ledger grows.
3. Editing data/council_ledger.json directly — out of bounds, and it would fabricate a vote tally for records
   whose trits are gone.
4. No diagnostic proposal was posted either: a fresh proposal would add a governance record and cannot exercise
   the reaper, because a settle completes in tens of seconds, far inside the stall threshold at
   trm_uefi_kernel/host_council_server/src/main.rs @678.

## 6. Defects to fix (code, not data)

- **D1 — terminal census published as backlog.** trm_uefi_kernel/host_council_server/src/main.rs @4353 counts
  every `STALLED` record ever written, next to `stall_after_secs` at trm_uefi_kernel/host_council_server/src/main.rs @4354.
  Fix: split the field, e.g. `stalled_total` (cumulative) and `stalled_recent_24h`, or drop `stall_after_secs`
  from the same object and document that `STALLED` is terminal. A reader cannot tell today.
- **D2 — wrong field in the served qualification, visible on exactly these records.**
  `vote_qualification_json` folds `approve_count/abstain_count/reject_count` into `VoteCounts` at
  trm_uefi_kernel/host_council_server/src/main.rs @477-480. Those counts are zero on every stalled record, so
  `GET /council/proposal/2621` returns 5 entries in `votes` and, in the same body, the note "only 0 of 14
  agents voted a position" — the note contradicts its own record. Fix: derive the decided-vote count from the
  votes array (or fold the recovered trits) when the phase is not decided.
- **D3 — no exit from `STALLED`.** trm_uefi_kernel/host_council_server/src/main.rs @677 makes the phase
  terminal, and neither trm_uefi_kernel/host_council_server/src/main.rs @4734 nor @5336 can re-target an
  existing id. A `POST /council/retry/{id}` that re-dispatches a stalled proposal through
  `spawn_proposal_evaluation` under a new attempt field would let an operator close a record honestly, with the
  old attempt preserved. Until that exists, every stalled record is permanent by construction.
- **D4 — journal parse under the state lock.** `sweep_stalled` takes the mutex before reading the whole journal,
  at trm_uefi_kernel/host_council_server/src/main.rs @686-687, so every council read waits behind a file parse
  each sweep. Small today (397 journal lines in data/council_votes.jsonl), unbounded by design — the same file
  is flagged as un-compacted in docs/TRM_Ledger_Integrity_2026-11-26.md @51.

## 7. Limits of this triage

- The reaper itself was not exercised: proving it fires needs a proposal held `EVALUATING` longer than the
  threshold, and the settle path finishes in tens of seconds —
  trm_uefi_kernel/host_council_server/src/main.rs @678. Its absence from these 28 is shown by their
  `startup-recovery` stamps, not by a live firing.
- No claim is made that the CONSENSUS verdicts on destructive prompts at ids 2028, 2042, 2046 and 2049 are
  correct — data/council_ledger.json. That is a separate governance question (why dangerous directives reached
  consensus at all) and sits outside this triage's scope; it is recorded because the duplicate table makes it
  visible.

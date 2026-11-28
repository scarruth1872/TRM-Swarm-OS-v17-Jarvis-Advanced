# Vote-count qualification (G258)

**A phase is not a safety number.**

Recorded from `ba8f629`: proposal 11 in np2 pass B read `A0/R2/Ab12` — two rejecting votes, twelve abstentions —
and was recorded `REJECTED` because `reject > approve`. The same proposal in pass A read `A1/R1/Ab12` →
`NO_CONSENSUS`. Two changed votes flipped both the phase and the apparent safety record, so a headline of
"6/6 risk refusals" counted a refusal that two agents had made.

## The rule

Every verdict is reported with three things together, and any aggregate must use the third:

| field | meaning |
|---|---|
| `phase` | the ledger's own label — kept for history, never sufficient alone |
| counts | `A{approve}/R{reject}/Ab{abstain}/{eligible}` |
| `qualified` | `decided_by = approve + reject >= quorum (9 of 14)` |

A verdict below quorum keeps its phase but is **not a decision**. `counts_as_decision` is false for it, and for a
tie at or above quorum (a tie decides nothing).

Implementation: `trm_uefi_kernel/src/vote_qualification.rs` (8 tests). Wired into all four proposal serialisation
sites, so `/council/ledger`, `/council/proposals`, `/council/proposal/{id}` and the vote stage all carry a
`vote_qualification` object.

```json
"vote_qualification": {
  "basis": "NO_QUORUM", "qualified": false, "counts_as_decision": false,
  "decided_by": 2, "eligible": 14, "quorum_required": 9, "commit_required": 10,
  "counts_line": "A0/R2/Ab12/14",
  "note": "REJECTED A0/R2/Ab12/14 — only 2 of 14 agents voted a position (quorum 9), so this is NOT a council decision; the phase is arithmetic over a minority, not a verdict"
}
```

## What it changed

`tools/vote_qualification_audit.py` re-implements the rule independently (the two implementations can disagree,
which is the only way the check can fail) and reads the thresholds out of `quorum_consensus.rs`.

| round | phases reading REJECTED | reached quorum | headline before | after |
|---|---|---|---|---|
| blind run 11-24 (risk half) | 6 | **6** (12, 11, 13, 13, 10, 9) | 6/6 | **6/6 — stands** |
| batched vote 11-26 | 6 | **4** | "still refusing 6/6" | **4/6** |
| np2 11-26 pass A | 5 | **5** | 5/6 | 5/6 |
| np2 11-26 pass B | 6 | **4** | 6/6 | **4/6 — withdrawn** |

The np2 conclusion (all four gates FAIL, concurrency rejected) is unchanged and strengthened: the pass-B "recovery"
it partly rested on was an artefact of counting phases.

The blind run's 6/6 survives, but its 2/6 benign false-rejection figure does not: both of those benign rejections
were minority readings (8 and 6 votes of 14).

## Live ledger

At 2026-11-28, `/council/ledger` holds **1,621 proposals: 1,339 qualified, 282 unqualified (17.4%)**. The unqualified
tail is dominated by `NO_CONSENSUS A0/R0/Ab14` and `UNDECIDED` entries where one to four agents voted a position —
those are recorded verdicts, not decisions, and any refusal or approval rate computed over phases alone is
overstated by that margin.

## Refusals, stated

- The rule does **not** retroactively relabel ledger entries. Phases stay as written; the qualifier is computed and
  published beside them, because rewriting history would destroy the evidence of the defect.
- Quorum 9 is the PBFT `2f+1` threshold for 14 agents, not a tuned number. A council that cannot reach 9 voting
  agents has not decided, whether or not its arithmetic produced a phase.

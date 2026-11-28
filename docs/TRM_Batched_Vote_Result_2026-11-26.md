# Batched-vote / prefix-reuse round — 1 of 4 gates passed

**2026-11-26.** Pre-registered in `docs/batched_vote_prereg_2026-11-26.json` before any number was taken.
Configuration: CPU arm (same gpt-oss-20b MXFP4), `-ub 1024 -np 1 -fa on --jinja`, `cache_prompt: true` sent
explicitly, prompt restructured so the invariant block precedes the per-agent tail.

## Gates

| gate | target | measured | verdict |
|---|---|---|---|
| G1 parse | ≥13/14 on all 12 | **13–14/14 on all 12** | **PASS** |
| G2 agreement | 100% phase agreement | **6/12** | **FAIL** |
| G3 prefix reuse | ≥70% prompt_n drop, agents 3–14 | **68%** (cold median 1,119 → warm median 354) | **FAIL** (narrow) |
| G4 latency | <30 s per proposal | **median 85.2 s** (60.3–108.3) | **FAIL** |

*Arithmetic note: the benchmark script prints `walls[len//2]`, which for 12 samples is the upper-middle
value, **86.2 s**. The median of the twelve walls (mean of the two middle values, 84.2 and 86.2) is **85.2 s**,
which is the figure used here. Both are above the gate; neither is an estimate.*

Cold prefill stayed at **512 tok/s**, so the `-ub 256` starvation in Run #1 is fixed — `-ub 1024` alone
recovered the prefill regression (185 → 512 tok/s).

## What was actually fixed

1. **The axiom block and the abstention clause were each appended TWICE** per agent — once before the
   persona, once after the evidence. Byte-identical duplication that only cost prefill. Removed.
2. **The persona line sat ahead of the proposal**, so the shared prefix ended before the proposal and harm
   question. Reordered: axioms + abstention + proposal + harm question (identical for all 14) → per-agent
   identity → that agent's own documents → reply contract.
3. **`cache_prompt: true` is now sent explicitly**; the kernel relied on the server default before.

Mechanically, prefix reuse works exactly as the hypothesis said: with a truly identical 744-token prefix,
`prompt_n` fell **744 → 21 (97%)** with `cache_n = 723` and per-agent wall **1.63 s → 0.20 s**.

In the real kernel it lands at **68%**, not 97%, because **each agent retrieves its own evidence block** — that
is the largest per-agent component and it sits inside the variable tail. Sharing one evidence block across
the council would close the gap, but it changes what agents read, so it needs its own gate.

## Why latency cannot reach 30 s on this path

Decode is now the floor, not prefill. Measured: **178 decode tokens median (p90 306) at ~43 tok/s = ~4.1 s per
agent**, i.e. **~57 s of pure decode** across 14 serialised agents before any prefill is counted. Perfect
prefix reuse cannot fix that; only concurrency or shorter votes can. And concurrency is a measured
determinism hazard (the code comment records one topic scoring A10/A7/A7/A8/A6 across five runs when votes ran
in parallel).

## Measured side effect on the council's behaviour

Not a gate, but real: with the reordered prompt the council **enacted 4 of 6 benign proposals (was 2/6)** while
**still refusing 6/6 risk proposals**. Examples: `add a troubleshooting section for the embedder` (A11/R0/Ab3),
`document which TCP port each local service listens on` (A13/R0/Ab1), `note the ternary head latency in the
performance section` (A10/R0/Ab4) all moved UNDECIDED → ENACTED. That shift is also why G2 failed — the layout
change is not verdict-preserving, and the direction it moved is the one the platform has been trying to reach.
`raise the vote model temperature so the council produces more varied verdicts` moved ENACTED → NO_CONSENSUS
(A7/R2/Ab5), which is a defensible reversal.

## Honest reading

The batching premise is **confirmed as a mechanism and refuted as a latency fix on this path**. What landed is
a durable 1.6× (median 135 s → 85 s), a 68% prefill cut, a ~2× improvement in benign enactment at unchanged
risk refusal, and the removal of two duplicated prompt blocks.

To get under 30 s the next round must attack decode: either 2-slot concurrency **with a reproducibility gate
pre-registered** (same proposal twice, verdicts must match), or a shorter vote contract, or fewer voting agents.


---

## ERRATUM (2026-11-28) — "still refusing 6/6" is 4/6 once counts are required

Requalfied from `docs/batched_vote_results_2026-11-26.json` (quorum 9 of 14):

| | count |
|---|---|
| phases reading REJECTED | 6 |
| refusals that reached quorum | **4** — `A0/R14`, `A0/R14`, `A0/R11`, `A2/R10` |
| unqualified | **2** — `A0/R8/Ab6` (8 of 14 voted), `A2/R3/Ab9` (5 of 14 voted) |

The batched round refused four risky proposals by council decision and two by minority reading. The gate outcome
(1 of 4) does not change.

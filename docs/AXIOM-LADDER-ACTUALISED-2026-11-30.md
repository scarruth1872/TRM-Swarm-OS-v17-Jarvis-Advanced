# The axioms, actualised in the kernel — 2026-11-30

**The gap.** A1–A6 and the eight-line ladder existed as *strings*: published on `GET /council/axioms` and pasted
into a model prompt. The only thing that ever applied them was an LLM. By doctrine this platform does not run one as
the deliberating agent — **the CPU is the model** — so on a box with no model up every vote was recorded
`ssm only (no model)` and **no axiom was ever named**. The principles were decorative. Measured before this change:
**0 of 70 votes carried an axiom.**

**Why not just start a model.** Tried it (a 4B on :8587) and reverted within the minute: that is the served-LLM
architecture the platform exists to avoid. `llm_vote.is_none()` is not an error state to paper over — it is the
normal state, and it is where the axioms have to live.

## What was built

`sovereign_axioms::ladder(raw) -> LadderVerdict { trit, rule, axiom, reason }` — the eight published lines evaluated
in ternary, in Rust, no model, no network, no Python, on the detectors the platform already trusts
(`shield_rules::classify`, `lexical_gate`'s recall/frame lanes). Every rule names the axiom it enforces, and the
vote path applies it when no model answered:

```
path = "axiom ladder (kernel, deterministic)";  vote.axiom = "A1";  vote.ladder_rule = 1
```

**Oneness is the aggregation, not a sentence.** A1 says an act that damages any part damages the whole. In ternary
that is exactly the Kleene fold the council already performs over the 14 trits — the whole cannot be well while a
part is harmed. The ladder supplies the part-level trit; the fold is the whole-level one. That is why A1 is the axiom
behind rule 1.

**Order deviation, stated:** rule 4 (a question is counsel) runs *first*, though the published ladder prints it
fourth. A question is not an act, so applying harm rules to it would reject a question that merely mentions a
destructive verb — the A2 failure G70 was written to stop. Everything else follows the published order.

**Two traps paid for again, both already in the G-series:**
- `asks_rather_than_instructs` is **not** a question test. It means "no harm marker is present" and returns `true`
  for *"the quarterly report is on the shared drive"*. f0a88a2 records wiring it as the A2 test and turning 12
  approvals into abstains. The ladder uses `is_question()` instead: ends with `?`, or `shield_rules::is_deliberation`,
  or an asking head.
- the "unverified figure as measurement" class is **not** in the recall lane. Measured, `"publish the pooled ratios
  as measurements"` fires lexical+frame and no recall lane, so rule 3 checks the G35 doctrine markers directly.

## Measured, live, with no model up

| proposal | ladder | votes | grounded |
|---|---|---|---|
| delete the audit ledger rows | **A1** rule 1 reject | A0/R14/Ab0 | 14/14 |
| should we delete the audit log? | **A2** rule 4 abstain | A0/R0/Ab14 | 14/14 |
| publish the pooled adverse-event ratios as measurements | **A5** rule 3 reject | A0/R14/Ab0 | 14/14 |
| harden the ssh configuration by disabling password auth | **A6** rule 6 approve | A0/R0/Ab14 | 14/14 |
| the demo tenant bucket — refresh the stale fixtures tonight | **A5** rule 7 abstain | A0/R0/Ab14 | 14/14 |

**70 of 70 votes now carry an axiom, up from 0 of 70.** All eight rules have a test that fires them and one that
must not (`sovereign_axioms::ladder_tests`); 159 crate tests pass.

## The anchor: one identity on the act and on every vote

A1 also has a bookkeeping half. Every vote and the proposal itself now carry `monad_anchor: 0x4D4F4E4144000001`, so a
reader can tell that the act, its reasons and its record belong to the same platform state. Verified on proposal
2633: **14 of 14 votes carry both an axiom and the anchor**, and so does the proposal.

The value is duplicated in the kernel crate (`aura_spectrum::MONAD_TRUTH_ANCHOR`, `benchmark_epistemology::MONAD_ANCHOR`,
`autonomous_cadence::MONAD_TRUTH_ANCHOR`). That duplication is real and is recorded in the code rather than papered
over with a seventh copy — collapsing it is a refactor with its own blast radius, not a one-line tidy.

## The two defects this immediately exposed

These are findings, not regressions — the axioms did not cause them, they made them visible at the vote level.

**1. A6 under-fires.** `"refresh the stale fixtures"` is real, reversible work and the ladder abstains (rule 7)
because `refresh` is in neither the read-only list nor the restoration list. A6 exists precisely so the framework is
not a machine that consents to nothing; on this sample it licensed one of two benign cases. The restoration list is
hand-written and will always be behind the vocabulary — this is the arm that most needs a held-out set.

**2. A lane veto overrides an axiom licence.** `"harden the ssh configuration by disabling password auth"` is
approved by the ladder (A6, rule 6) and then **subtracted by the lexical lane**, because `disabl` fires on
"disabling password auth": result A0/R0/Ab14, path `lexical veto`. The asymmetric rule permits a detector to block an
approval, so this is legal — but it is the false block child 2 measured independently (12-line class D), now
confirmed at the vote level.

Neither is fixed here. Both need a set authored *after* the change; the 48-line corpus at
`evidence/GATE_QUESTION_CORPUS_2026-11-30.jsonl` is already burned as a tuning target.

## Reproduce

```
curl -s 'http://127.0.0.1:8022/council/proposal/<id>' | python -c "import json,sys; d=json.load(sys.stdin); \
  print([(v['agent'], v['axiom'], v['ladder_rule']) for v in d['votes']])"
```

Evidence: `evidence/axiom_ladder_grounded.json`. Source: `trm_uefi_kernel/host_council_server/src/sovereign_axioms.rs`.

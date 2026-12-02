# Claims conflict-latch fix — 2026-12-03

The fact-checker refuted sentences that were present verbatim in its own index, at p_support 0.92-0.98, and let two
mutated figures through as SUPPORTED. Both defects are in one function, `verify` in
trm_uefi_kernel/src/claims.rs, and both are fixed there. No other module's decision logic changed.

## What was wrong, as measured — data/kv_factcheck_wide.json

`data/kv_factcheck_wide.json` records 142 checks against `POST /kv/factcheck` (index dict5, k=10). Of 66
VERBATIM-TRUE sentences, 10 were REFUTED; in 9 of those the response's own `evidence.sentence` field is the claim's
sentence word for word. Of 66 mutated sentences, 2 were SUPPORTED — the dangerous direction.

Two separate mechanisms produced that:

1. **Conflict latch.** `verify` recorded the first evidence unit reaching `MIN_COVERAGE` (0.60) that lacked one of
   the claim's numbers, and returned REFUTED before the best-covering unit was consulted (trm_uefi_kernel/src/claims.rs
   lines 186 and 214 at HEAD c162d43). A rival restatement anywhere in the retrieved chunk therefore outvoted a
   unit that covered the claim completely. Worst case in `data/kv_factcheck_wide.json`: claim
   `| 1 | document understanding | 200, sections returned |` refuted with "claim says 1, evidence says 581" at
   p=0.953.
2. **Sentence-wide hedge.** The whole numeric comparison was skipped when `is_hedged(claim)` was true, and
   `is_hedged` fired on any hedge word anywhere in the sentence. "GitHub warned about … 18 non-zero bytes" and
   "up to the 4,440-4,625 MHz limit" therefore excused a changed figure and returned SUPPORTED at p=0.332
   (`data/kv_factcheck_wide.json` items 63 and 89).

## Fix 1 — a conflict may only decide from the unit that best covers the claim

Before: trm_uefi_kernel/src/claims.rs lines 186 (`if numeric_conflict.is_none()`) and 197
(`&& polarity_conflict.is_none()`) kept the FIRST conflict; lines 214-229 returned it before `best` was read.

After:

- trm_uefi_kernel/src/claims.rs lines 255-262 — a numeric conflict is kept only if its unit's coverage is higher
  than the conflict already recorded, so the strongest witness is the one reported.
- trm_uefi_kernel/src/claims.rs lines 266-270 — the same ranking for polarity conflicts.
- trm_uefi_kernel/src/claims.rs lines 288-289 — `best_is_verbatim` (the claim's full token sequence, numbers
  included, appears contiguously inside the best unit: `contains_contiguous`, same file lines 184-192) and
  `conflict_decides = |cov| !best_is_verbatim && cov + COVERAGE_EPS >= best_cov`.
- trm_uefi_kernel/src/claims.rs lines 293 and 304 — both conflict branches now go through `conflict_decides`. A
  conflict from a unit covering less of the claim than the best unit is recorded as discounted and the verdict is
  SUPPORTED on the best unit, with the discount named in `reason` (same file lines 314-331).

Consequence, and this is the invariant the bug report asked for: if the best-covering unit contains the claim
verbatim, no other unit's number or polarity can produce REFUTED. When no unit reaches `MIN_COVERAGE` the verdict is
still UNKNOWN — silence is not refutation, unchanged (trm_uefi_kernel/src/claims.rs lines 274-283).

## Fix 2 — a hedge relaxes only the figure it governs

Before: trm_uefi_kernel/src/claims.rs line 177 at HEAD gated the entire numeric comparison on `!claim.hedged`, and
`is_hedged` (line 74) was a substring test over the whole sentence.

After:

- trm_uefi_kernel/src/claims.rs lines 97-114 — `number_is_hedged(text, start)` asks whether a hedge marker sits in
  the same clause as that quantity and reaches it with no intervening content word (one determiner allowed, so
  "up to the 4,440" still attaches). Clause scoping follows the task-537 cue scoping already used in
  trm_uefi_kernel/src/information_extraction.rs lines 290-297.
- trm_uefi_kernel/src/claims.rs lines 244-250 — the comparison runs whenever the claim or the evidence states any
  quantity; each claim quantity is excused only when `number_is_hedged` is true for that quantity.
- trm_uefi_kernel/src/claims.rs lines 82-85 — `is_hedged` survives unchanged as a reporting signal on
  `Claim::hedged` (consumed by trm_uefi_kernel/host_council_server/src/reading_routes.rs line 393); it no longer
  disables comparison.

So `about 581` is still tolerated ("a genuinely hedged figure" test, trm_uefi_kernel/kernel_tests/src/lib.rs), and
`warned about … 82 MB`, `up to the 4,440 … 4,360 MHz` are not.

## Tests

All in the `claims_tests` module of trm_uefi_kernel/kernel_tests/src/lib.rs (this round's owner of that file):

- `a_verbatim_claim_is_not_refuted_by_a_rival_fragment_in_the_same_chunk` — item 40's strings, rival listed first.
- `a_lower_coverage_conflict_does_not_outvote_a_better_covering_unit` — best unit is a paraphrase, so the verbatim
  shortcut cannot be what saves it.
- `a_lower_coverage_polarity_conflict_does_not_refute_a_verbatim_claim` — item 122's shape.
- `a_hedge_word_that_does_not_govern_the_figure_does_not_excuse_it` — item 63, 82 MB against 73 MB.
- `a_hedge_on_one_figure_does_not_excuse_another_figure` — item 89, 4,360 MHz against 4,000 MHz.
- `a_specific_claim_figure_is_refuted_by_evidence_saying_about_n` — evidence hedges, claim does not.
- `a_genuinely_hedged_figure_is_still_tolerated` — the tolerant path is kept.
- `abstention_rule_one_silence_is_unknown` and `abstention_rule_two_a_claim_with_no_content_words_is_unknown` — both
  abstention rules still hold.

Each defect test was run against the old decision logic (conflict always decides, sentence-wide hedge gate) before
being accepted: the three verbatim/latch tests and the two hedge tests flip to failing there, so they pin the bug
rather than the fix. trm_uefi_kernel/kernel_tests/src/lib.rs.

## Verification

- `CARGO_TARGET_DIR=../target/verify cargo test --release --offline` in trm_uefi_kernel/kernel_tests: 178 passed,
  0 failed (169 before this change, plus 9 new tests) — trm_uefi_kernel/kernel_tests/src/lib.rs.
- `cargo check --offline` in trm_uefi_kernel/host_council_server: exit 0, "Finished dev profile", 44 pre-existing
  warnings, no errors — trm_uefi_kernel/host_council_server/src/kv_routes.rs typechecks against the new signature
  (which did not change).
- The running service still has the old binary (trm_uefi_kernel/host_council_server/src/main.rs is unchanged by
  this fix); nothing was rebuilt or restarted, so the numbers above remain the old binary's numbers until the next
  deploy.

## Which of the 10 wrongly-REFUTED cases the new code decides correctly

Replayed through the new `verify` in the test crate (claim's own sentence as the evidence unit, recomputed in
trm_uefi_kernel/src/claims.rs):

| item | claim figure vs rival figure (from data/kv_factcheck_wide.json) | old verdict | new verdict |
| --- | --- | --- | --- |
| 16 | 6 tiers vs rival listing 100, 0, 100.0000, 2 | REFUTED p=0.981 | SUPPORTED, cov 1.00 |
| 36 | 7.971 vs rival listing 220, 9, 21 | REFUTED p=0.953 | SUPPORTED, cov 1.00 |
| 40 | 1 vs rival 581 | REFUTED p=0.953 | SUPPORTED, cov 1.00 |
| 70 | 1,848 vs rival 1,857, 1,846 | REFUTED p=0.937 | SUPPORTED, cov 1.00 |
| 72 | 12,515 vs rival 135, 774, 8,217 | REFUTED p=0.924 | SUPPORTED, cov 1.00 |
| 114 | 0.189 vs rival 0.1893 | REFUTED p=0.931 | SUPPORTED, cov 1.00 |
| 116 | 45 vs rival 7164, 12, 823 | REFUTED p=0.980 | SUPPORTED, cov 1.00 |
| 118 | 9,289 vs rival 153 | REFUTED p=0.953 | SUPPORTED, cov 1.00 |
| 122 | polarity from a 60% rival unit | REFUTED p=0.043 | SUPPORTED, cov 1.00 |
| 108 | 1.99.1 (from "G1 rustc") vs evidence 13, 0, 2,648 | REFUTED p=0.100 | REFUTED, cov 0.75 |

Nine of ten are decided correctly now, argued from the code: in those nine `best_equals_claim` is true in
`data/kv_factcheck_wide.json`, i.e. the max-coverage unit is the claim's own sentence, so `best_cov` is 1.00 and
`best_is_verbatim` is true; trm_uefi_kernel/src/claims.rs line 289 then makes `conflict_decides` false for every
rival unit, whatever its coverage. The tenth, item 108, is not fixed and is not claimed to be: the claim opens with
"G1 rustc 1.99.1", which is a table header token that the evidence sentence does not contain, so no unit is verbatim
and the conflicting unit ties the best coverage (0.75 against 0.75) — the tie rule lets the conflict decide, which
is the conservative direction for a claim whose own version string is unaccounted for.

## Stated limits

- The best-coverage rule is a coverage comparison, not an entailment test: a rival unit that ties the best coverage
  and disagrees still refutes, because the two units then cannot be separated by how much of the claim they cover.
- `contradicts` (trm_uefi_kernel/src/claims.rs line 368) still uses the sentence-wide `is_hedged` at line 388. It
  compares two corpus sentences symmetrically and has no claim/evidence asymmetry, so this change did not touch it;
  a hedged-word sentence can still suppress a cross-document contradiction there.
- Version strings and identifiers that `quantities` reads as numbers ("G1" gives 1, "1.99.1" gives three) remain a
  source of false numeric conflicts. That is a number-extraction defect, not the latch, and it is untouched here.

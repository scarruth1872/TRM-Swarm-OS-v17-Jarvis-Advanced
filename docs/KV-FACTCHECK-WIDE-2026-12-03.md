# KV fact-check on wide real text — 2026-12-03

`tools/kv_factcheck_verify.py` scores 25/27 on twelve true sentences that were filtered to 60-160 characters, exactly one number, and no pipes, backticks or headings. This document asks whether that number survives the text the filter excluded: markdown table rows, sentences broken by a hard wrap, and sentences carrying several numbers. The harness is `tools/kv_factcheck_wide.py`; every figure below, with the per-claim records, is in `data/kv_factcheck_wide.json`.

The endpoint is 91.5% accurate on 142 claims under the rule the 27-claim harness uses, within one point of 25/27. What does not carry over is the behaviour: 10 of 66 true claims were actively REFUTED, and in 9 of those the sentence the endpoint returns as its evidence is the claim itself. The Brier over the 132 decisive answers is 0.0611 against 0.0501 on the 27-claim set; both numbers and the 10 worst cases are in `data/kv_factcheck_wide.json`.

## What was sampled

Every span was cut from `data/council_evidence_index_v14.json` (3,070 chunks, 234 files, 768 dimensions), the index the running server reports through `GET /system` at commit `c162d43`, and the spans come from 49 distinct Markdown documents in the docs directory; the server identity is echoed in `data/kv_factcheck_wide.json`.

| class | n | what it is | label |
|---|---|---|---|
| verbatim | 66 | 22 table rows containing `|`, 22 sentences broken by a hard wrap (the chunk's own newline kept), 22 sentences carrying two or more numbers | true |
| mutated | 66 | the same 66 spans with exactly one number changed (+9% when the value is >= 100, +9 units otherwise) | false |
| fabricated | 10 | statements about platform internals that no document states: ledger shard sizes, cross-encoder width, token rotation, cache TTLs | false |

Whitespace-flattened containment in an indexed chunk was checked for every verbatim claim and has 0 failures, so a failure to support one of them is the endpoint's and not the sampler's. A mutated span was discarded if the new sentence exists verbatim anywhere in the corpus, since then it is not a false claim; one such collision was found and dropped. The mutated number is an integer of at least 10, so a step index or list ordinal is never what is under test. All ten fabricated claims share no 5-gram with the corpus (0/6 to 0/12 each), so they are new statements built from real platform vocabulary rather than paraphrases; `data/kv_factcheck_wide.json`.

## Results per class

`k=10`, one POST per claim, read-only. "27-rule" is the 27-claim harness's scoring, in which SUPPORTED means true and any other answer means false — so an abstention on a false claim counts as correct. "Strict" requires REFUTED for a false claim. Source: `data/kv_factcheck_wide.json`.

| class | n | SUPPORTED | REFUTED | UNKNOWN | 27-rule accuracy | strict accuracy | abstention | Brier (decisive) |
|---|---|---|---|---|---|---|---|---|
| verbatim | 66 | 56 | 10 | 0 | 84.8% | 84.8% | 0.0% | 0.0266 |
| mutated | 66 | 2 | 64 | 0 | 97.0% | 97.0% | 0.0% | 0.0955 |
| fabricated | 10 | 0 | 0 | 10 | 100% | 0.0% | 100% | — |
| all | 142 | 58 | 74 | 10 | 91.5% | 84.5% | 7.0% | 0.0611 |

Per subtype, each 22 verbatim plus 22 mutated claims (44 claims, 27-rule accuracy, abstention 0.0% in all three): table rows 93.2%, hard-wrapped sentences 93.2%, multi-number sentences 86.4%; `data/kv_factcheck_wide.json`.

Two results matter more than the aggregate. The true class is now the weak class: 10 of 66 spans that are in the index come back REFUTED and none come back UNKNOWN, so the endpoint does not say it cannot check them, it says the document is wrong. And all ten fabrications abstain: 100% under the 27-rule, 0/10 under any strict reading, with coverage 0.00 and zero lexical retrieval on every one; `data/kv_factcheck_wide.json`.

## Calibration

Brier over the 132 decisive answers is 0.0611 (0 perfect, 0.25 = always 0.5), against 0.0501 over 22 decisive answers on the 27-claim set; `data/kv_factcheck_wide.json`.

| bin | n | mean p | observed |
|---|---|---|---|
| 0.0-0.2 | 8 | 0.078 | 0.250 |
| 0.2-0.4 | 60 | 0.322 | 0.000 |
| 0.8-1.0 | 64 | 0.984 | 1.000 |

There are three occupied bins and no others, so the confidence model is effectively three-valued. The 0.2-0.4 bin is the REFUTED band and is well calibrated (60 claims, none true). The 0.0-0.2 bin is not: 8 claims, 2 of them true, because two true spans were refuted at p=0.043 and p=0.100. The Brier score looks tolerable only because the ten false refutations sit in two regimes: eight of them carry p between 0.92 and 0.98, which the score rewards, while the verdict on the same record says REFUTED; `data/kv_factcheck_wide.json`.

## Abstentions

10 of 142 claims abstained (7.0%), and the histogram has exactly one bar (`data/kv_factcheck_wide.json`):

- `no_evidence_covering_60pct` — 10, all of them fabricated claims (`data/kv_factcheck_wide.json`)
- numeric disagreement — 0 (`data/kv_factcheck_wide.json`)
- polarity disagreement — 0 (`data/kv_factcheck_wide.json`)
- quantities absent from evidence — 0 (`data/kv_factcheck_wide.json`)

Per class the rate is 0/66 verbatim, 0/66 mutated and 10/10 fabricated, so on this sample the endpoint never abstains on a claim whose evidence it retrieved, and never abstains on a real sentence. Its abstention is reserved for text it cannot retrieve at all, which is the fabricated class and therefore the easiest one; `data/kv_factcheck_wide.json`.

## Comparison with the 27-claim set

The 27-claim result was reproduced in the same run with the same construction and endpoint: 25/27 (92.6%), five abstentions, Brier 0.0501 over 22 decisive answers, matching `tools/kv_factcheck_verify.py`. Splitting that set by class shows where the aggregate comes from; all rows are under `baseline_27` in `data/kv_factcheck_wide.json`.

| set | n | 27-rule | strict | abstention | Brier | true claims supported | mutations caught | fabrications refuted |
|---|---|---|---|---|---|---|---|---|
| 27-claim set | 27 | 92.6% | 77.8% | 18.5% | 0.0501 | 10/12 (83.3%) | 12/12 | 0/3 |
| wide set | 142 | 91.5% | 84.5% | 7.0% | 0.0611 | 56/66 (84.8%) | 64/66 (97.0%) | 0/10 |

Strict accuracy is higher on the wide set only because ten fabricated claims all abstain and the set is five times larger; the rates that describe competence do not improve. True-claim support is 83.3% and then 84.8%, and the false-refutation rate roughly doubles from 8.3% (1 of 12) to 15.2% (10 of 66). With twelve true claims the clean rate is too small to call that a regression in rate, but it is the same mechanism — visible once there and ten times here — and `data/kv_factcheck_wide.json` holds both item lists for that comparison.

## The 10 worst cases

The two mutations that were accepted are listed first, because a changed number passing as SUPPORTED is the dangerous direction; the eight that follow are true spans that were refuted, highest confidence in the wrong verdict first. `data/kv_factcheck_wide.json` stores the same ten records in loss order; full text, evidence sentence and retrieval counts for every one are there.

1. `mutated` SUPPORTED, p=0.332, hedge `about` — "The 82 MB file GitHub warned about contained **18 non-zero bytes**…" (the true span says 73 MB) — `data/kv_factcheck_wide.json`.
2. `mutated` SUPPORTED, p=0.332, hedge `up to` — "Expected after: core clock under load above 4,360 MHz, up to the 4,440-4,625 MHz limit." (true span says 4,000) — `data/kv_factcheck_wide.json`.
3. `verbatim` REFUTED, p=0.043 — "At `r = 812`, `out = 1408`, `in = 2048`: **2.8 M adds, 4,268 multiplies** in place of 2.88 M multiply-adds." Reason: polarity disagreement — `data/kv_factcheck_wide.json`.
4. `verbatim` REFUTED, p=0.100 — "G1 rustc 1.99.1. All 13 crates exit 0; 2,648 tests verified passing." Reason: claim says 1, evidence says 13, 0, 2,648 — `data/kv_factcheck_wide.json`.
5. `verbatim` REFUTED, p=0.924 — "This also fails the test suite: `…::test_legacy_event_stream_phoenix_compliance` asserts `>= 12515` lines and fails at 10,095." Reason: claim says 12515, evidence says 135, 774, 8217 — `data/kv_factcheck_wide.json`.
6. `verbatim` REFUTED, p=0.931 — "Live HTTP `:8022` `POST /cosmos/chunk` executed **10,000 3-step tasks** … `p50 = 0.189 ms`…" Reason: claim says 0.189, evidence says … 0.1893 … — `data/kv_factcheck_wide.json`.
7. `verbatim` REFUTED, p=0.937 — "cargo check --release: exit 0, 0 errors, 1,848 warning lines (lib 11, bin 1,846 with 11 duplicates)." Reason: claim says 1,848, evidence says … 1,857, 1,846 … — `data/kv_factcheck_wide.json`.
8. `verbatim` REFUTED, p=0.953 — "| `TRM-ABX-220_benchmark_docked.pdbqt` (9 models x 21 atoms, C13H12N2O4) | Vina **-7.971** |". Reason: claim says 7.971, evidence says 220, 9, 21, 13 … — `data/kv_factcheck_wide.json`.
9. `verbatim` REFUTED, p=0.953 — "| 1 | document understanding | 200, sections returned |". Reason: claim says 1, evidence says 581 — `data/kv_factcheck_wide.json`.
10. `verbatim` REFUTED, p=0.953 — "The ledger has 9,289 `PARTIAL` and 29,840 `CONFIRMED` records, of which **153 carry `phoenix_status: CONFIRMED`**…". Reason: claim says 9,289, evidence says 153, 2026, 11, 04 … — `data/kv_factcheck_wide.json`.

## Failure mechanisms

**A numeric conflict from a non-winning sentence refutes the claim (9 of the 10 false refutations).** `verify()` records the first evidence unit that covers at least 60% of the claim and lacks one of its numbers, and returns REFUTED for that conflict before the best-covering unit is considered (`trm_uefi_kernel/src/claims.rs`, the `numeric_conflict` latch). The `evidence` field in the response is the best-covering unit, so a record can say REFUTED while showing the claim itself as its evidence. Case 9 is the clearest: the claim says 200, the conflict says 581, and 581 appears nowhere in the claim, so it came from another row in the retrieved set while the sentence returned as evidence is the claim verbatim. In 9 of 10 cases the returned evidence equals the claim, and in 8 of 10 p_support is between 0.92 and 0.98, so the verdict contradicts both the evidence and the confidence on the same record; `data/kv_factcheck_wide.json`.

**Text that is number-shaped becomes a quantity.** `06:45`, `1.99.1`, `-7.971` (sign dropped) and `100.0000%` are all extracted as numbers, so a version string or a timestamp can disagree with a fragment that holds only part of the sentence. That, not the count of numbers, is why multi-number sentences are the worst subtype at 86.4%: `data/kv_factcheck_wide.json`.

**A hedge word anywhere in the claim disables numeric comparison (both false SUPPORTED).** `is_hedged` tests substrings anywhere in the span, so "warned `about`" and "`up to` the … limit" make a changed measurement unfalsifiable. Four sampled claims contain a hedge word and all four came back SUPPORTED, including both mutations; `data/kv_factcheck_wide.json`.

**Fabrications are unrefutable by construction.** With no covering evidence the answer is UNKNOWN, which is honest — silence is not refutation — but it means an invented platform fact is never called false: 0/10 REFUTED, coverage 0.00, lexical retrieval 0 on every one; `data/kv_factcheck_wide.json`.

## Does 25/27 generalise?

Numerically yes: 91.5% against 92.6%, same endpoint, same index, same run, `data/kv_factcheck_wide.json`. Mechanistically no. The clean set is twelve single-number sentences whose two failures were one abstention and one refutation; the wide set is the text the filter excluded, and there the endpoint refutes its own documents at p≈0.95 while returning the matching sentence as the evidence. Three specifics do not survive the wider sample, all in `data/kv_factcheck_wide.json`:

- Mutation detection was 12/12 on the clean set and is 64/66 here; both escapes are SUPPORTED, the dangerous direction, and both come from hedge words the clean filter made rare (`data/kv_factcheck_wide.json`).
- True-claim support is 84.8%, and every failure in that class is an active refutation rather than an abstention (`data/kv_factcheck_wide.json`).
- The fabricated class is 0/10 under a strict reading while the 27-rule scores it 100%, because abstention counts as correct for a false claim. Any single accuracy quoted for this endpoint is quoted under a rule that pays for silence (`data/kv_factcheck_wide.json`).

## Limits

- "True" means verbatim in an indexed chunk, not true of the running platform. Some of the ten refutations are the corpus contradicting itself — an older measurement of the same quantity elsewhere — which is a real hazard for a checker but is not the same as misreading clean evidence.
- 66 claims per class, one run, one index, `k=10`, 22 per subtype; no repeated sampling and no significance claims.
- Mutations cover integers of at least 10 with a +9%/+9 rule and no value collision. Decimals, percentages and the sign of a negative number are exercised only through the verbatim class, so the mutation result should not be read as covering them.
- Read-only against the platform: `POST /kv/factcheck` and `GET /system` only. Nothing was tuned, rebuilt or restarted to produce these numbers.

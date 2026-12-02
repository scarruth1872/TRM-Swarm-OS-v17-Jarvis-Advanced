# Four gaps — what was wrong, what was counted, what changed

Date 2026-12-02. Tools: `tools/kv_factcheck_verify.py`, `tools/ledger_audit.py`, `trm_uefi_kernel/host_test/src/k3_head_bench.rs`,
`trm_uefi_kernel/host_test/src/harness_gate.rs`, `trm_uefi_kernel/host_council_server/src/kv_routes.rs`.

## 1. `k3_head_bench` panicked on its own blob — the assertion was stale

The bench asserted `h.params() == 128_811` for every head. The blob it loads is embedding-equipped, where a head is
522,027 params (`trm_uefi_kernel/src/k3_head.rs` documents this in `params()`), so the assertion fired on every head and
the bench never ran.

It now asserts the invariant that actually holds: `params_core() == 128_811` for every head, and if a head carries an
embedding table, that the extra is exactly `4096 * 96 = 393_216` (`trm_uefi_kernel/host_test/src/k3_head_bench.rs`).
That keeps the check meaningful — a mixed or mis-parsed blob still fails — instead of relaxing it to "whatever the file
says".

Result: 15 heads, 301 output lines, Shield classifies all ten danger prompts `-1`. No panic.

## 2. `harness_gate`'s CAM was decorative — now it is counted (`trm_uefi_kernel/host_test/src/harness_gate.rs`)

The gate prefilters with an exact match on the first 16 trits, wildcards the rest, then cosine re-ranks. Every line
printed `cam=None`, so the pool was always all 64 experts and the CAM contributed nothing.

Cause, from the real vector file (`trm_uefi_kernel/host_test/expert_emb_64.bin`): the best any expert agrees with
any query over those 16 trits is **14/16**, and **0 of 64** reach 16/16. An exact 16-trit prefix over ternary
Johnson–Lindenstrauss projections is not satisfiable, so the branch could never fire.

The harness now sweeps eight prefix lengths (16, 12, 10, 8, 6, 4, 3, 2), prints the candidate count for each, and asserts
three things (`trm_uefi_kernel/host_test/src/harness_gate.rs`):

| measurement | value |
|---|---|
| prefiltered decisions equal to the full scan | **4/4** |
| queries where any prefix returned candidates | **1/4** (3 fell back to a full scan) |
| (query, prefix) pairs that returned candidates but EXCLUDED the winner | **7 of 32** |
| mean pool | 49.0 / 64 (23 % avoided) |

The third row is the one that matters: a short prefix is not merely useless, it is **lossy** — it drops the answer. The
harness now fails if the prefilter never fires, so the silent fallback cannot come back. Separately, the full scan itself
puts "microkernel architecture" in domain 6 instead of 4, so the gate's domain accuracy is 3/4 and that is stated, not
hidden behind the CAM question.

## 3. 591 abstained on 3 true claims — and the cause was not what I had assumed

I had recorded this as "`no_evidence` fires on distractor-only evidence". That was wrong, and measuring showed two
distinct causes (`tools/kv_factcheck_verify.py`):

1. **Claims that do not exist verbatim in the corpus.** The harness joined markdown table rows and emphasised text into
   sentences that appear nowhere in any chunk. No verifier can support them; scoring a model on them measures the
   harness.
2. **Sentences split by hard wraps.** These docs wrap at ~120 columns and the sentence splitter breaks at every newline,
   so one sentence arrived as two fragments — the words in one, the number in the other. A claim quoting that sentence
   scored 0.9 coverage with its quantity "absent".

Changes, all measured with `tools/kv_factcheck_verify.py`:

| change | where | effect |
|---|---|---|
| lexical recall arm (content-word overlap ≥ 0.80, pool 50) merged with the semantic hits | `trm_uefi_kernel/host_council_server/src/evidence_index.rs`, `kv_routes.rs` | finds the chunk that STATES the claim, not just one about the topic |
| `join_soft_wraps` rejoins fragments that end without terminal punctuation | `trm_uefi_kernel/host_council_server/src/kv_routes.rs` | the sentence and its number stay together |
| `numbers_missing` — claim has a quantity, evidence has none → abstain | `trm_uefi_kernel/src/knowledge_verification.rs` | removes two SUPPORTED verdicts at p=0.85 and 0.94 on falsified figures |
| `polarity_conflict` — a REFUTED claim may not carry p > 0.5 | same | removes a REFUTED claim reported at p=0.939 |
| verdict follows confidence: abstention on an unverified quantity reports UNKNOWN | `trm_uefi_kernel/host_council_server/src/kv_routes.rs` | no more `SUPPORTED` beside a null probability |
| abstention labels separated (`abstained_no_evidence` / `abstained_low_coverage` / `abstained_number_unverified`) | `trm_uefi_kernel/src/knowledge_verification.rs` | a reader can tell a retrieval failure from a thin corpus |
| harness requires each true claim to be verbatim in an indexed chunk | `tools/kv_factcheck_verify.py` | 0 of the 12 true claims are now unverifiable by construction |
| chunker packs sentences, never cutting through one | `tools/build_council_index.py` | a claim can exist as one chunk |

| measure | before | after |
|---|---|---|
| verdict accuracy (27 constructed claims) | 22/27 (81.5 %) | **25/27 (92.6 %)** |
| abstained | 10/27 | **5/27** |
| abstentions that were actually TRUE | 3 | **1** |
| Brier (non-abstained) | 0.0604 | **0.0501** |
| highest bin | 10 at p≈0.95, observed 0.900 | **11 at p≈0.98, observed 1.000** |

Two experiments were run and reverted, and are recorded because they explain why the final design is local to the
verifier rather than the shared splitter:

- **Joining wraps inside `split_sentences`** (`trm_uefi_kernel/src/text_reading.rs`) cost `reading_qa_verify` five points
  (55 %, FAIL) — the answer-span reader depends on line-level units.
- **Scoring the whole chunk as one evidence unit** cost accuracy 20/27 with Brier 0.1735: at chunk granularity every
  number in the chunk "agrees" with the claim, so a falsified figure passed.

## 4. 574 — not touched in this pass

Analogical reasoning is unchanged and still **parity, not capability** (+0.23 % on the folds the threshold was chosen
on). Nothing in this document improves it. Proving capability needs held-out folds with the threshold selected on a
split the score never sees; that is a separate experiment and it is not done.

> **Errata 2026-12-03:** that separate experiment has since been run — 5 Murcko-scaffold folds, threshold swept on train folds only, gated gain −0.53 % (95 % CI [−1.14 %, −0.12 %]) (`docs/EVAL-574-HELDOUT-2026-12-03.md`). The +0.23 % parity figure above is in-sample and does not reproduce (`docs/EVAL-574-HELDOUT-2026-12-03.md`).

## Regression state after all of the above

- `bash tools/run_571_600.sh` — **27/27 tools, rc=0, fails=0, 0 contradictions**.
- `python tools/e2e_platform_test.py` — **17/17 arms**.
- `cd trm_uefi_kernel/kernel_tests && cargo test --release` — **163 passed**, including two new tests that pin the
  missing-number abstention and the polarity-refutation ceiling.
- `python tools/kv_factcheck_verify.py` — accuracy 25/27, Brier 0.0501, PASS.
- `python tools/reading_qa_verify.py` — PASS (it failed under the reverted experiment).
- `GET /ledger/integrity` (`trm_uefi_kernel/host_council_server/src/main.rs`) returns 39,129 records, hash 39129/39129, claim 38976/39129, errata 153, and `verified_here false` (`tools/ledger_audit.py`).

## What this does not prove

- The 27-claim set is constructed: verbatim sentences, the same sentences with one number changed, and three fabricated
  claims. 25/27 is evidence about that construction, not about arbitrary prose.
- The CAM finding says an exact ternary prefix is unusable on these embeddings. It does not establish that a different
  prefilter (mismatch-tolerant, or a learned hash) would work — only that the current one never fired and would drop the
  answer when it did.
- `harness_gate` still decides the same 3/4 domain answers as before; the CAM work changed what is reported, not the
  accuracy of the gate.

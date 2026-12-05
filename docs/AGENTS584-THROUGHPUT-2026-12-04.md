# 584 fleet throughput — three-stage triage of the BLOCKING findings

**Document:** `docs/PHASE-6-GAPS.md`, sha256 `1506d78df0f36f8d332526485511df10005eae7b033848ff50d7e8838317b610` — source `docs/PHASE-6-GAPS.md`.
**Baseline:** `data/agents584_summary.json`, run `20261204T183721Z` — source `data/agents584_summary.json`.
**After:** `data/agents584_triage_summary.json`, run `20261205T030111Z`, k=6 — source `data/agents584_triage_summary.json`.
**Tool:** `tools/agents584_triage.py`; per-finding records `data/agents584_triage.json` — source `tools/agents584_triage.py`.
**Batch sweep:** `data/agents584_triage_sweep.json`, run `20261205T024012Z` — source `data/agents584_triage_sweep.json`.
**Model-down proof:** `data/agents584_triage_summary_modeldown.json`, run `20261205T030258Z-modeldown` — source `data/agents584_triage_summary_modeldown.json`.

Run timestamps are UTC.

The question was narrow: the 584 fleet answered 119 ambiguous findings with 119 model calls in 416.93 s — source `data/agents584_summary.json`. Can cheaper stages answer some of them without a model, and can the rest be batched without losing the mapping?

The short answer is that cost fell by 5.95× and the mapping survived, but the number of *findings actually decided* did not rise — source `data/agents584_triage_summary.json`. Stage A decided nothing because every BLOCKING finding is prose. Stage B decided one finding because the document is in the corpus: 111 items retrieve the reviewed document itself and one more retrieves a cross-file duplicate; of those 112, 110 satisfied the verdict-and-confidence test and would have looked decided if the provenance filter were absent — source `data/agents584_triage_summary.json`. Stage C answered all 119 survivors, correctly and in the required shape, with `UNKNOWN|NONE` on every one. The model did not invent a citation. It also did not verify anything.

## Before and after on the same findings

Both runs use the same document sha256, so this is the same finding set, not a different slice — source `data/agents584_summary.json` and `data/agents584_triage_summary.json`.

| metric | before | after (batched) | change | source |
|---|---:|---:|---|---|
| BLOCKING findings | 120 | 120 | same set | `data/agents584_summary.json`, `data/agents584_triage_summary.json` |
| model calls | 119 | 20 | −99 (−83.2%) | `data/agents584_summary.json`, `data/agents584_triage_summary.json` |
| wall clock, s | 416.93 | 100.48 | −316.45 (−75.9%) | `data/agents584_summary.json`, `data/agents584_triage_summary.json` |
| model answers/s | 0.2854 | 1.1843 | ×4.15 | `data/agents584_summary.json`, `data/agents584_triage_summary.json` |
| findings with a model answer | 119 | 119 | 0 | `data/agents584_summary.json`, `data/agents584_triage.json` |
| findings with an adjudicated verdict | 0 audited | 1 | +1 | `data/agents584_triage_summary.json` |
| findings left UNKNOWN | 119 narrative + 1 unserved | 119 | — | `data/agents584_triage_summary.json` |

Two qualifications matter more than the table — source `data/agents584_summary.json`.

- The 416.93 s baseline covered 144 items (120 BLOCKING + 24 structural) — source `data/agents584_summary.json`. The 24 structural items were fast-path calls at 4.5 ms mean, so removing them cannot explain a 316.45 s difference — source `data/agents584_summary.json`.
- "Answers/s" counts model answers, not decisions. The baseline produced 119 narrative answers and audited none of them; this run produced 119 explicit `UNKNOWN` answers and one kernel decision — source `data/agents584_summary.json` and `data/agents584_triage_summary.json`. The throughput gain is real; the resolution gain is one finding — source `data/agents584_triage_summary.json`.

## Per-stage funnel

| stage | in | decided | passed on | what decided the rest | source |
|---|---:|---:|---:|---|---|
| A — structural | 120 | 0 | 120 | all 120 lines are prose; no heading, table row, bare path or bare command | `data/agents584_triage_summary.json` |
| B — kernel `/kv/factcheck` | 120 | 1 | 119 | 112 provenance matches marked, 110 would-be decisions removed; 7 abstentions, 2 inconsistent verdicts | `data/agents584_triage_summary.json` |
| C — model, batched | 119 | 0 | 0 | 119 `UNKNOWN|NONE` answers, 0 parse failures, 0 citations | `data/agents584_triage_summary.json` |

Stage A's zero is not a bug in the classifier. The finding rule is `assertion-without-provenance`; a heading or a bare path cannot carry that finding, so a structural line would have been decidable by shape. The document contains no such line among its BLOCKING findings: all 120 are prose at mean 102 characters, max 347 — source `data/agents584_triage.json`.

Stage A also does not decide table rows, deliberately. A table row can assert a measured value, so passing it to the kernel is the honest choice; only headings, blank lines, bare paths and bare commands are decided by shape — source `tools/agents584_triage.py`.

## Stage B: what the kernel said, and what the self-match filter removed

The kernel's decisive boundary is its own stated invariant (`trm_uefi_kernel/src/knowledge_verification.rs`): `abstention=false`, and `p_support>0.5` for `SUPPORTED` or `p_support<0.5` for `REFUTED` — source `data/agents584_triage_summary.json` (`kernel_decisive_rule`). The endpoint publishes no numeric "decisive threshold" beyond that pairing — source `data/agents584_triage_summary.json`.

| kernel disposition | count | counted as decided | source |
|---|---:|---|---|
| `KERNEL_DECIDED` | 1 | yes | `data/agents584_triage_summary.json` |
| `KERNEL_SELF_MATCH` | 109 | no | `data/agents584_triage_summary.json` |
| `KERNEL_DUPLICATE_EVIDENCE` | 1 | no | `data/agents584_triage_summary.json` |
| `KERNEL_INCONSISTENT` | 2 | no | `data/agents584_triage_summary.json` |
| `KERNEL_UNKNOWN` (abstained) | 7 | no | `data/agents584_triage_summary.json` |

**The self-match filter changed the answer by 110 findings** — source `data/agents584_triage_summary.json`. Without it, 109 self-matches plus 1 cross-document duplicate (110 total) satisfied the verdict and confidence test and would have been reported as decided — source `data/agents584_triage_summary.json`. With it, stage B decides 1 — source `data/agents584_triage_summary.json`. The `self_match` flag is set on 111 records and `duplicate_evidence` on 1 more, for 112 provenance matches; among the 111 self-source records one verdict was UNKNOWN and one was internally inconsistent, so 109 self-matches plus the 1 duplicate are the 110 would-be decisions — source `data/agents584_triage.json`.

Concretely, line 57 of the reviewed document was `SUPPORTED` at p=0.989 because the retrieved evidence was `docs/PHASE-6-GAPS.md` itself — source `data/agents584_triage.json`. That is the trap the task named, and 111 of 120 findings retrieve the reviewed document itself — source `data/agents584_triage_summary.json`. A verdict that a line matches its own text is not evidence the line is true.

Two secondary defects surfaced — source `data/agents584_triage.json`.

- **Two inconsistent kernel verdicts.** Line 7447 came back `REFUTED` with `p_support=0.9576` and line 5668 came back `REFUTED` with `p_support=0.8910` — both pairings the kernel's own code says must not happen — source `data/agents584_triage.json`. Both are recorded as `KERNEL_INCONSISTENT` and not decided. Counting either as a refutation would let a claim the kernel itself scores as 89–96% supported pass as refuted — source `data/agents584_triage.json`.
- **The one accepted decision is a numeric mismatch, not a semantic audit.** Line 8124 says `105 passed`; `evidence/G1_TOOLCHAIN_UPGRADE_MEASURED.txt` records `289 passed` for a run; the kernel calls that a numeric disagreement and returns `REFUTED` at p=0.1375 — source `data/agents584_triage.json`. The artifact may belong to a different crate, so this is the kernel's comparison, not a verified refutation of the line. It is one finding, and it is labelled as the kernel's verdict.

## Stage C: batching, parsing, and citations

The prompt requires one line per claim, `<n>|VERDICT|path:line or NONE|<one sentence>`, every index exactly once — source `tools/agents584_triage.py`. The parser rejects the whole batch on a missing/duplicate index, an unknown verdict, a malformed evidence field, or an empty sentence — source `tools/agents584_triage.py`. This run parsed all 119 answers with 0 unparsed items — source `data/agents584_triage_summary.json`.

| k | calls | stage C wall, s | answered | decided | unparsed items | unparsed batches | citations offered | answers/s | source |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 3 | 40 | 120.16 | 119 | 0 | 0 | 0 | 0 | 0.9904 | `data/agents584_triage_sweep.json` |
| 6 | 20 | 96.56 | 119 | 0 | 0 | 0 | 0 | 1.2325 | `data/agents584_triage_sweep.json` |
| 12 | 10 | 88.70 | 119 | 0 | 0 | 0 | 0 | 1.3416 | `data/agents584_triage_sweep.json` |

**Quality held across k in the only sense this model offers: every batch parsed, every answer was `UNKNOWN|NONE`, and no batch produced a different decision** — source `data/agents584_triage_sweep.json`. The k=6 sweep row is a separate run from the main k=6 result; its stage C wall is 96.56 s against 88.04 s in the main run, a 9.7% run-to-run difference on the same endpoint — source `data/agents584_triage_sweep.json` and `data/agents584_triage_summary.json`. The wall clock does not fall proportionally with calls, because per-request latency grows with the number of claims: 3.0 s/call at k=3, 4.8 s/call at k=6, 8.9 s/call at k=12 — source `data/agents584_triage_sweep.json`. Doubling k from 6 to 12 halves calls but buys only 8.1% of stage C wall time — source `data/agents584_triage_sweep.json`.

The prompt is brittle at low reasoning effort — source `data/agents584_triage_sweep.json`. An earlier variant without a per-item anti-copy example caused the model to drop the reason field entirely; 28 of 40 k=3 batches were `BATCH_UNPARSED` in that variant, which is not saved. With the example and "do not copy it" instruction, all 119 parsed — source `data/agents584_triage_sweep.json`. The strict parser did its job: it reported the malformed batches rather than mapping three-field answers onto claims — source `tools/agents584_triage.py`.

### Citations

| citation measure | count | source |
|---|---:|---|
| stage C answers offering a `path:line` | 0 of 119 | `data/agents584_triage_summary.json` |
| cited paths that exist and whose line exists | 0 | `data/agents584_triage_summary.json` |
| cited paths that do not exist (invented) | 0 | `data/agents584_triage_summary.json` |
| invented-citation rate | undefined (0/0), not 0% | `data/agents584_triage_summary.json` |

The model did not invent a citation; it declined to cite — source `data/agents584_triage_summary.json`. Reporting that as a clean 0% would overstate the result: there were no citation attempts to audit. What can be said is that under this prompt the model abstained on 119 of 119 claims rather than fabricate evidence — source `data/agents584_triage_summary.json`. The detector is not toothless: `--selftest` passes 12 checks, including a nonexistent path, an out-of-range line, an unrelated real line, a duplicate index, a malformed evidence field and a cross-file verbatim duplicate — source `tools/agents584_triage.py`.

The baseline was worse on this axis in a way that is measurable — source `data/agents584_work.jsonl`. Of its 119 narrative answers, 4 contained a file-like citation, and 0 of the 4 resolved at the path given — source `data/agents584_work.jsonl`. Examples: line 57 cited `config.json` with no directory; line 753 cited `evidence/SSM_LABELS_LEXGATE2.json` when the real file is `.jsonl`; line 2260 cited `/var/log/yourapp.log`; line 5779 cited `served/verb-holdout.json`, which does not exist — source `data/agents584_work.jsonl`. Four attempts, four unusable citations — source `data/agents584_work.jsonl`. The triage stage is not a regression on invention; it is a regression on initiative.

## Failing correctly when the model is down

`--simulate-model-down` points stage C at a dead port and attempts the connection — source `tools/agents584_triage.py`. The result is explicit, not a refusal to comment — source `data/agents584_triage_summary_modeldown.json`.

| model-down measure | value | source |
|---|---:|---|
| stage C items attempted | 119 | `data/agents584_triage_summary_modeldown.json` |
| stage C items `UNMODELED_MODEL_DOWN` | 119 | `data/agents584_triage_summary_modeldown.json` |
| stage C items with a verdict | 0 | `data/agents584_triage_summary_modeldown.json` |
| decided by stage B | 1 | `data/agents584_triage_summary_modeldown.json` |
| findings still undecided | 119 | `data/agents584_triage_summary_modeldown.json` |

Every stage C record carries `model_attempted=true`, `model_consulted=false`, `final_verdict=UNMODELED_MODEL_DOWN`, `decided=false`, and the connection error — source `data/agents584_triage_modeldown.json`. The summary prints `undecided_findings=119` rather than a low-confidence pass — source `data/agents584_triage_summary_modeldown.json`.

## What improved and what did not

**Improved** — sources in each line.

- Model calls fell from 119 to 20 at k=6, and to 10 at k=12 — source `data/agents584_summary.json` and `data/agents584_triage_sweep.json`.
- Wall clock fell from 416.93 s to 100.48 s at k=6 (75.9% less) — source `data/agents584_summary.json` and `data/agents584_triage_summary.json`.
- Model answers/s rose from 0.2854 to 1.1843 (×4.15) — source `data/agents584_summary.json` and `data/agents584_triage_summary.json`.
- Batch mapping survived at every k: 119 of 119 answers parsed at k=3, 6 and 12 — source `data/agents584_triage_sweep.json`.
- The self-match trap is now explicitly marked and not counted: 112 provenance matches marked (111 self-source + 1 duplicate), 110 would-be decisions removed, 1 decision kept — source `data/agents584_triage_summary.json`.
- A down model is distinguishable from a refusal: 119 `UNMODELED_MODEL_DOWN`, no verdict — source `data/agents584_triage_summary_modeldown.json`.

**Did not improve** — sources in each line.

- Findings actually decided: 1 of 120, all from stage B; stage C decided 0 of 119 — source `data/agents584_triage_summary.json`.
- Stage A contributed 0 decisions because 100% of the BLOCKING set is prose — source `data/agents584_triage_summary.json`.
- Stage B is unusable as an independent checker on this document: 112 of 120 items retrieve the document itself or a cross-file duplicate — source `data/agents584_triage_summary.json`.
- Stage C produces no verdict and no evidence. It names what is missing per line, which is a triage note, not an adjudication — source `data/agents584_triage.json`.
- The cost saving is sublinear in k: 2× fewer calls from k=6 to k=12 bought 8.1% less stage C wall time — source `data/agents584_triage_sweep.json`.

## Verdict: can 584 be the action layer for prose work?

No — not from this evidence, and not as a model-only judge — source `data/agents584_triage_summary.json`.

The fleet can be a cheap **routing and abstention layer** — source `data/agents584_triage_summary.json`. It cut 119 model calls to 20 without misaligning a single answer, it marks self-citation, and it fails visibly when the model is down — source `data/agents584_triage_summary.json` and `data/agents584_triage_summary_modeldown.json`.

It cannot be the **action layer** that resolves prose findings — source `data/agents584_triage_summary.json`. The only authority that decided anything was the kernel, on 1 of 120 items. The model answered 119 of 119 and decided none, because the task is to check a prose claim against repository artifacts and the model has neither the artifacts nor a retrieval step that can distinguish a real file from an invented one. Batching made that non-answer cheap; it did not make it an answer.

The condition under which this changes is specific: give stage C a retrieval step over the repository, require it to quote the cited line, and accept only citations whose line content overlaps the claim — source `tools/agents584_triage.py`. The tool already enforces the last two checks (`citation_line_valid`, `citation_unrelated`), but nothing in this run exercised them because the model offered no citation — source `data/agents584_triage_summary.json`. Until a run produces citations that pass those checks, 584 is a fast triage front-end, not an action layer.

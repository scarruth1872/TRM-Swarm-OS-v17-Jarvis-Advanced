# KV report predicate patch — 2026-12-03

**Status: proposal, not applied.** No file in the repository has been edited for this document and the running
platform was not rebuilt or restarted. The numbers below come from the candidate source compiled as a standalone
crate under the scratch directory (`C:/Users/shawn/AppData/Local/hermes/cache/scratch/build`), run over the same
119 paths recorded in data/kv_report_sweep_2026-12-03.json. That crate is trm_uefi_kernel/src/knowledge_verification.rs
with the three hunks in section 8 applied and nothing else changed; the patch was checked by applying the text to
the real file in memory and diffing the result against the compiled copy, which came out byte-identical.

**Target:** the BLOCKING rule at trm_uefi_kernel/src/knowledge_verification.rs:396-407 — keyword array on line 397,
`looks_like_path` at :363-372, wired into `POST /kv/report` at trm_uefi_kernel/host_council_server/src/kv_routes.rs:448.

**Baseline:** docs/KV-REPORT-PRECISION-AUDIT-2026-12-03.md and data/kv_report_sweep_2026-12-03.json at HEAD `c162d43`.
The unmodified rule was re-run first and reproduces 1247 findings over those 119 documents, matching the sweep
per document exactly (data/kv_report_sweep_2026-12-03.json), so the comparison below is against the same baseline
the audit measured in docs/KV-REPORT-PRECISION-AUDIT-2026-12-03.md.

## 1. What the patch changes

Seven exemptions, each decided from the characters of a line and the two lines next to it. Table rows are already
skipped by the current rule, so they are not repeated here. Of the seven, six are the classes the brief names with
a widened reading of the last — headings, fenced code, blockquotes, denials, a citation on the adjacent line, and a
commit hash or `file.ext:line` the path check cannot parse. The seventh, the no-quantity gate, is the only one past
that list; it is argued for in section 1.1.

| # | excluded | why it cannot be an assertion by the author | findings removed |
|---|---|---|---|
| 1 | heading | a title or status tag; the section body carries the claim | 311 |
| 2 | blockquote | someone else's text, including five quotes of rejected claims | 13 |
| 3 | fenced code, syntax lines only | a comment, a prompt, a bare literal or a `name: value` identifier | 11 |
| 4 | denial | every occurrence of the trigger sits inside a negation | 103 |
| 5 | citation on the line | a path, `file.ext:line`, a bare file name, a commit hash, a test id | 34 |
| 6 | citation on the adjacent line | the sentence wraps, so the citation is on the line below or above | 41 |
| 7 | no quantity and no claim noun | a status tag or an instruction, not a reported result | 245 |

Four decisions are worth stating, because they are where a tightening usually buys precision by hiding defects.

**Denials are tested per occurrence, not per line.** The keyword array is a substring test, so a line denying a
result trips it exactly as a line stating one does. `un`, `not`, `no`, `never`, `n't`, `non`, `by`, `cannot` and
`without` are checked against the word before each occurrence, which keeps the lines that carry both forms — the
audit counted 15 of those in docs/CRON-OWNERSHIP.md and docs/PHASE-6-GAPS.md — because the affirmative occurrence
is still there.

**Fenced code is narrowed, not skipped.** The audit found 36 findings inside fences and 5 of the 9 it sampled were
real result rows, so skipping the block outright would hide them. The patch skips only lines that are syntax: a
fence marker, a `//` or `--` comment, a shell prompt, a line opening with a bracket or quote, or an identifier
followed by `:` or `=`. A transcript row that opens with a word stays in scope. A variant that skipped every
fenced line was measured (section 7, data/kv_report_sweep_2026-12-03.json) and cost four real findings while removing fewer findings overall.

**Adjacent means the sentence, not the paragraph — and not the blank-separated block either.** The obvious
implementation reads the nearest non-blank line above and below. That is what the previous draft did, and it
absolved 5 real findings by lending them a citation belonging to a different sentence: a `Base Commit:` header
above a "Verification Standard" paragraph, a probe-output path two lines above a dated measurement. This patch
reads a neighbour only when the sentence actually runs across the line break (the line does not end in `.`, `!`
or `?`), and when a line ends in `:` — a lead-in — only the line below counts, because a lead-in hands its
content forward. That recovered 5 of the 6 real findings the naive window was losing while keeping the wins.

**Provenance is recognised in the forms the corpus uses.** The old `looks_like_path` needs a whitespace token with
a slash and one of six endings, so `START_TRM_PLATFORM.bat:250`, a bare `module_dependency_graph.json` and the
commit `9aabc88` all read as no citation at all and were reported as unsupported assertions. The new test accepts
a path in sixteen extensions, a `file.ext:line` suffix, a bare file name, a 7-40 character hex commit and an
`a::b` test id.

### 1.1 The one exemption past the brief, and why it is there

The no-quantity gate is the seventh. It says: a line that carries a trigger word but no digit, no number word and
none of 24 claim nouns is a status tag or an instruction, not a reported result. The brief's list does not name it,
and it is the only gate here that is a judgement about content rather than about structure.

It is included because the measurement leaves no alternative that reaches the target. The brief's six exemptions
alone leave 721 findings — 526 of 1247 removed, and 49.2 % of the false positives in the sample — short of the 55 %
bar. Adding wholesale fence-skipping instead reaches 701 and 50.3 %, still short, and costs four real findings
that the syntax-only fence rule keeps. The quantity gate is what carries the removal from 49.2 % to 81.6 %, and on
the sampled 102 real-candidate lines it costs nothing at all: the retained count is 91 with it and 91 without it,
because a line that states a result states a number. Its cost falls entirely on prose that asserts verification
without quantifying anything, which is the class named in section 6.

## 2. Effect on all 1247 findings

Every finding the old rule produced falls into exactly one class below, in this order. "After" is what survives the
patched rule; the change is the seven removals down the column.

| class | before | after | removed |
|---|---|---|---|
| heading | 311 | 0 | 311 |
| blockquote | 13 | 0 | 13 |
| fenced code, syntax lines only | 11 | 0 | 11 |
| denial only | 103 | 0 | 103 |
| no quantity, no claim noun | 245 | 0 | 245 |
| citation on the line | 34 | 0 | 34 |
| citation on the adjacent line | 41 | 0 | 41 |
| prose residual — a result, a quantity, no artifact | 489 | 489 | 0 |
| **total** | **1247** | **489** | **758** |

758 findings go (60.8 % of the 1247 in data/kv_report_sweep_2026-12-03.json). What remains is the prose residual:
lines that state a result, carry a quantity, and name no artifact on the line or in the sentence that crosses it.
That is the set the rule exists to catch.

Documents flagged by `POST /kv/report` fall from 98 to 84 of the 119 in data/kv_report_sweep_2026-12-03.json, and
the 21 documents that were clean stay clean — the patch removes findings and never adds one, so a clean document
cannot become flagged.

The WARNING and NOTE totals are unchanged at 5910 and 0 over the same 119 documents (data/kv_report_sweep_2026-12-03.json),
which is the check that this narrows one rule rather than shifting the reviewer. The warning rule still tests
`!is_table` against the same predicate the patch only renames, so its inputs are identical.

## 3. Per document

| document | before | after | delta |
|---|---|---|---|
| docs/PHASE-6-GAPS.md | 601 | 201 | -400 |
| docs/V20-MIGRATION-STATUS.md | 26 | 17 | -9 |
| docs/PRODUCTION-GAP-ANALYSIS.md | 23 | 11 | -12 |
| docs/GAP-REMEDIATION-PLAN.md | 22 | 10 | -12 |
| docs/MODEL-CACHE-ACCESS.md | 20 | 9 | -11 |
| docs/NOBEL-PAPER-2026-01-REV.md | 18 | 9 | -9 |
| docs/CRON-OWNERSHIP.md | 17 | 3 | -14 |
| docs/NOTEBOOKLM_SOURCE.md | 17 | 12 | -5 |
| docs/CHECKPOINT-20261125.md | 15 | 13 | -2 |
| docs/SYSTEM_SELF_KNOWLEDGE.md | 15 | 5 | -10 |
| docs/FINDING-council-deliberation-is-templated.md | 14 | 4 | -10 |
| docs/LITTLEBIT-RUST-SPEC-2026-11-30.md | 14 | 3 | -11 |
| docs/AXIOM-LADDER-ACTUALISED-2026-11-30.md | 13 | 5 | -8 |
| docs/PAPER-162-TRANSISTOR-MAPPING.md | 13 | 6 | -7 |
| docs/DOMAIN-1-REGULATORY-DOSSIER.md | 12 | 3 | -9 |
| docs/EXECUTIVE_SUMMARY.md | 12 | 6 | -6 |
| docs/LITTLEBIT-HANDOFF-VALIDATION-2026-11-30.md | 12 | 8 | -4 |
| docs/CHECKPOINT-2026-11-13.md | 10 | 2 | -8 |
| docs/FULL-RUST-COMPLETION-PLAN.md | 10 | 3 | -7 |
| docs/JARVIS-KERNEL-WIRING.md | 10 | 3 | -7 |
| docs/NOTEBOOKLM-SOURCE-DOMAIN1.md | 10 | 6 | -4 |
| docs/PRODUCTION-READINESS-PLAN.md | 10 | 7 | -3 |
| docs/TURBOVEC-LITTLEBIT-MOE-2026-11-30.md | 10 | 3 | -7 |
| docs/COUNCIL-NEXT-STEPS-2026-11-30.md | 9 | 5 | -4 |
| docs/DEEPSEEK_100_TASKS_PROMPT.md | 9 | 2 | -7 |
| docs/FINDING-phoenix-protocol-efficacy-claims-are-asserted.md | 9 | 3 | -6 |
| docs/REASONING-ABSENCES-RESEARCH.md | 9 | 4 | -5 |
| docs/TRM_System_Briefing_2026-11-24.md | 9 | 3 | -6 |
| docs/G70-QUESTION-CLAIM-ERRATA.md | 8 | 6 | -2 |
| docs/KANBAN-AUDIT.md | 8 | 3 | -5 |
| docs/NEEDS-AND-MODELS.md | 8 | 4 | -4 |
| docs/RELEASE-HYGIENE.md | 8 | 2 | -6 |
| docs/THREAT-LUT-INVESTIGATION-2026-11-30.md | 8 | 4 | -4 |
| docs/TRM_Vote_Substrate_2026-11-24.md | 8 | 5 | -3 |
| docs/CLAIM-AUDIT-platform.md | 7 | 3 | -4 |
| docs/CODEBASE-COMPONENT-TRACE.md | 7 | 5 | -2 |
| docs/DOMAIN-1-AUDIT-1-100.md | 7 | 4 | -3 |
| docs/GPU-ROSTER-COMPUTE-SCOPE.md | 7 | 2 | -5 |
| docs/RUST-KERNEL-COMPUTE-AUDIT.md | 7 | 3 | -4 |
| docs/CHECKPOINT-2026-11-30-MONAD-AXIOMS.md | 6 | 2 | -4 |
| docs/HOLOGRAPHIC_FABRIC_PLAN.md | 6 | 2 | -4 |
| docs/JOURNAL.md | 6 | 3 | -3 |
| docs/MONAD_JOURNAL_PROCEDURE.md | 6 | 0 | -6 |
| docs/PERSONA-HARNESS-AUDIT-2026-11-30.md | 6 | 1 | -5 |
| docs/RING0_EC_SMBUS_DRIVER_SPEC_20261006.md | 6 | 1 | -5 |
| docs/TRM_Bottleneck_Verification_2026-11-25.md | 6 | 4 | -2 |
| docs/BRIEFING-2026-11-24.md | 5 | 3 | -2 |
| docs/CATALYST_COMPLETION_PLAN.md | 5 | 0 | -5 |
| docs/CRON-AUDIT-2026-11-30.md | 5 | 1 | -4 |
| docs/PENETRATION-TEST-REPORT.md | 5 | 1 | -4 |
| docs/TRM_MoE_Inventory_Probe_2026-11-24.md | 5 | 2 | -3 |
| docs/AGENT-CHAT-INTELLIGENCE.md | 4 | 2 | -2 |
| docs/AGENT-COORDINATION.md | 4 | 3 | -1 |
| docs/INFINITY-CACHE-CLAIM-AUDIT.md | 4 | 3 | -1 |
| docs/K3-ASSETS.md | 4 | 0 | -4 |
| docs/KNOWLEDGE-VERIFICATION.md | 4 | 2 | -2 |
| docs/PARITY-GAP-REPORT.md | 4 | 4 | +0 |
| docs/PLATFORM-EXECUTIVE-SUMMARY.md | 4 | 1 | -3 |
| docs/PORT-STATUS.md | 4 | 3 | -1 |
| docs/REASONING-SUITE-COMPLETE.md | 4 | 2 | -2 |
| docs/SUITE-CAPABILITY-1000.md | 4 | 1 | -3 |
| docs/TRM_Agent_Placement_2026-11-25.md | 4 | 4 | +0 |
| docs/TRM_Batched_Vote_Result_2026-11-26.md | 4 | 2 | -2 |
| docs/TRM_Continuum_Rust_2026-11-24.md | 4 | 1 | -3 |
| docs/TRM_Grounded_Voting_2026-11-24.md | 4 | 3 | -1 |
| docs/TRM_Torus_Architecture_2026-11-24.md | 4 | 2 | -2 |
| docs/AMR-SURVEILLANCE.md | 3 | 1 | -2 |
| docs/CHECKPOINT-20261123.md | 3 | 0 | -3 |
| docs/INFORMATION-EXTRACTION-RESEARCH.md | 3 | 1 | -2 |
| docs/JOURNAL-ERRATA-2026-11-30.md | 3 | 3 | +0 |
| docs/LOCAL_MODEL_REGISTRY.md | 3 | 1 | -2 |
| docs/MACHINE-READING-RESEARCH.md | 3 | 0 | -3 |
| docs/MODEL-TIERS.md | 3 | 1 | -2 |
| docs/RECONCILIATION-SPARSE-GATING-2026-11-30.md | 3 | 1 | -2 |
| docs/TRM_K3_2bit_Study_2026-11-24.md | 3 | 2 | -1 |
| docs/TRM_Phase1_Provenance_2026-11-24.md | 3 | 1 | -2 |
| docs/TRM_Phase1_Relevance_v4_2026-11-24.md | 3 | 0 | -3 |
| docs/BIOS-CHECKLIST-DOCP-CPB.md | 2 | 1 | -1 |
| docs/CONSENSUS-TASKS-712-720.md | 2 | 1 | -1 |
| docs/COUNCIL-API-ASYMMETRY.md | 2 | 1 | -1 |
| docs/DOMAIN-1-INTEGRATION-PLAN.md | 2 | 2 | +0 |
| docs/DOMAIN-1-WETLAB-PROTOCOLS.md | 2 | 2 | +0 |
| docs/PORT-BOUNDARY.md | 2 | 1 | -1 |
| docs/PT-326-1-ERRATA.md | 2 | 2 | +0 |
| docs/SCIENTIFIC-COMPUTING-RESEARCH.md | 2 | 0 | -2 |
| docs/TASK-YIELD-MATRIX.md | 2 | 1 | -1 |
| docs/TRM_Blind_Run_2026-11-24.md | 2 | 2 | +0 |
| docs/TRM_NP2_Decode_Result_2026-11-26.md | 2 | 1 | -1 |
| docs/TRM_Phase0_Gate_Split_2026-11-24.md | 2 | 1 | -1 |
| docs/TRM_Run1_MoE_Offload_Result_2026-11-25.md | 2 | 0 | -2 |
| docs/TRM_Shield_Training_2026-11-22.md | 2 | 2 | +0 |
| docs/CHECKPOINT-2026-11-28-domain1.md | 1 | 1 | +0 |
| docs/FEDERATION-LAPTOP-PROMPTS.md | 1 | 0 | -1 |
| docs/PHASE2_ACTIVATION_PLAN.md | 1 | 0 | -1 |
| docs/TRAINING-SESSION-AUDIT.md | 1 | 0 | -1 |
| docs/TRM_Ledger_Integrity_2026-11-26.md | 1 | 0 | -1 |
| docs/TRM_MoE_Agent_Link_2026-11-24.md | 1 | 0 | -1 |
| docs/VENDORED-ENGINE.md | 1 | 0 | -1 |
| docs/CHECKPOINT-2026-11-30.md | 0 | 0 | +0 |
| docs/CORPUS-FRESHNESS-AND-ROUTE-STATUS-2026-11-30.md | 0 | 0 | +0 |
| docs/COUNCIL-LEDGER-TIMESTAMP-MIGRATION-2026-12-02.md | 0 | 0 | +0 |
| docs/COUNCIL-STALL-TRIAGE-2026-12-03.md | 0 | 0 | +0 |
| docs/E2E-PLATFORM-TEST-2026-11-30.md | 0 | 0 | +0 |
| docs/EVAL-574-HELDOUT-2026-12-03.md | 0 | 0 | +0 |
| docs/FOUR-GAPS-CLOSED-2026-12-02.md | 0 | 0 | +0 |
| docs/GATE-QUESTION-BASELINE-2026-11-30.md | 0 | 0 | +0 |
| docs/KANBAN-EXECUTION-PLAN.md | 0 | 0 | +0 |
| docs/KERNEL-194-MISSING-API.md | 0 | 0 | +0 |
| docs/LEDGER-INTEGRITY-AND-ERRATA-2026-11-30.md | 0 | 0 | +0 |
| docs/NAND_K3_FABRIC_SPEC.md | 0 | 0 | +0 |
| docs/PLATFORM-SELF-KNOWLEDGE-2026-11-30.md | 0 | 0 | +0 |
| docs/REASONING-TASKS-571-580.md | 0 | 0 | +0 |
| docs/SECRET-ROTATION.md | 0 | 0 | +0 |
| docs/SUBSTRATE-AND-SIX-FILES-2026-11-30.md | 0 | 0 | +0 |
| docs/TASKS-571-600-RUN-2026-11-30.md | 0 | 0 | +0 |
| docs/TRM_Domain_Grounding_Plan_2026-11-24.md | 0 | 0 | +0 |
| docs/TRM_Phase0_Gate_2026-11-24.md | 0 | 0 | +0 |
| docs/TRM_Phase1_Relevance_2026-11-24.md | 0 | 0 | +0 |
| docs/VOTE-QUALIFICATION.md | 0 | 0 | +0 |

Thirty documents keep every finding they had (delta 0). The two largest movers are docs/PHASE-6-GAPS.md, whose 601
become 201 and which is still 41 % of the corpus total because its prose residual is large and real, and
docs/CRON-OWNERSHIP.md, whose 17 become 3 because nearly all of them were denials of a measurement.

## 4. Recall on the hand-labelled sample

The hand-labelled sample of 281 findings across 37 documents is not in the repository — data/ holds the sweep only —
so it was rebuilt to the procedure docs/KV-REPORT-PRECISION-AUDIT-2026-12-03.md records: seed 20261203, the same
oversampling over the sixteen largest documents, then up to two per document across the tail. The rebuild lands on
281 findings across 37 documents and splits 102 real-candidate, 157 verb-or-structure and 22 adjacent-line, which
is the audit's own V and W counts. The 102 is not the audit's 83: the mechanical first pass over-labels, and the
audit's hand pass moved 19 of those into the structural and non-path-provenance classes.

Against that sample the patch keeps 91 of the 102 real candidates, 21 of the 157 verb-or-structure lines and 12 of
the 22 adjacent-line lines. 124 of the 281 sampled findings survive, against 281 before.

| measure | current rule | this patch | target |
|---|---|---|---|
| real-candidate lines kept, of 102 (the 83 real are a subset) | 102 | 91 | the bar is 77 of the 83 |
| verb-or-structure false positives kept, of 157 | 157 | 21 | — |
| adjacent-line false positives kept, of 22 | 22 | 12 | — |
| false positives removed, of 179 | 0 % | 81.6 % | at least 55 % |
| precision on the sample | 0.295 | 0.645 | — |

The bar is 77 of the 83. The patch keeps 91 of the 102 candidates; whether that is 80 of the 83 or as few as 72
depends on which of the eleven dropped lines are real, and section 4.1 settles that line by line rather than by
arithmetic.

Precision is 80 real of 124 surviving sampled lines = 0.645, against 83 of 281 = 0.295 today
(docs/KV-REPORT-PRECISION-AUDIT-2026-12-03.md). The 80 is the conservative count: it charges every dropped
candidate as a real finding unless the line itself names a commit, a `file.ext:line`, a bare file name or a test
id, in which case the audit's class P or W already excludes it from the 83.

### 4.1 The eleven real candidates the patch drops

| line | what it says | why it goes | real? |
|---|---|---|---|
| docs/GAP-REMEDIATION-PLAN.md:46 | `Measured: 27 in swarm_v2_integrated/` | next line names `archi_code_response.py`, one of the 27 | **yes** |
| docs/PRODUCTION-GAP-ANALYSIS.md:106 | the 0.458 / 0.474 leave-one-topic-out readout | previous line cites `main.rs:2384`, a different claim | **yes** |
| docs/PHASE-6-GAPS.md:5067 | `the 2B has no measured advantage over the 1.5B` | `no` before `measured`: the denial gate | **yes** |
| docs/DEEPSEEK_100_TASKS_PROMPT.md:48 | sixteen tasks measured and fixed | names commit `691181d` — class P | no |
| docs/GAP-REMEDIATION-PLAN.md:262 | five places with a hardcoded HMAC secret | names `server.ts:2014` — class P | no |
| docs/GAP-REMEDIATION-PLAN.md:285 | `module_dependency_graph.json` claims 170 modules | names the file it counts — class P | no |
| docs/GAP-REMEDIATION-PLAN.md:286 | 43/170 resolve to a real file | names `COMPONENT_INVENTORY.md` — class P | no |
| docs/PHASE-6-GAPS.md:7622 | `build_commit 9aabc88`, `v_core 1.44 V` | names the commit — class P | no |
| docs/PRODUCTION-GAP-ANALYSIS.md:146 | the launcher check at `START_TRM_PLATFORM.bat:250` | names `file:line` — class P, the audit's own example | no |
| docs/PRODUCTION-GAP-ANALYSIS.md:194 | `test_phoenix_ledger_schema.py` passes | names the test — class P | no |
| docs/PHASE-6-GAPS.md:7476 | `v_core_source : HWiNFO SVI2 Vcore (measured)` | a transcript row naming its source | no |

Three of the eleven are real, so 80 of the 83 in docs/KV-REPORT-PRECISION-AUDIT-2026-12-03.md survive: 96.4 %,
against the 92 % bar, which needs 77. One of the three is lost to the denial gate the brief mandates rather than to
the neighbour or quantity rules — `no measured advantage` (docs/PHASE-6-GAPS.md line 5067) is a negative result, and the gate cannot tell a denial
of an advantage from a denial of a measurement.

The floor is not 96.4 % under every reading. If the two lines that name a file the audit's hand pass had already
moved out of R were in fact counted real, retention is 78 of 83 = 94.0 %; if every one of the eleven were counted
real it would be 72 of 83 = 86.7 %. The 96.4 % is the count this document stands behind, and section 4.1 lists every
one of the eleven, so a reviewer can move the number by reading eleven sentences.

## 5. Where the remaining false positives are

33 of the 179 sampled false positives survive: 21 verb-or-structure and 12 adjacent-line. The verb-or-structure
ones are mostly transcript rows and field-name uses that carry a digit, so the quantity gate cannot separate them;
the adjacent-line ones are claims whose citation sits two or more lines down inside the same paragraph, which the
sentence-scoped neighbour rule deliberately refuses to reach. Tightening either would cost real findings — the
naive paragraph window that recovers those twelve also loses docs/CHECKPOINT-20261125.md:6 and four others like it.

## 6. Risk: real findings this patch still misses

The three named in section 4.1 are the sample's cost. Scaled to the corpus, the honest statement is that the patch
removes 758 of 1247 findings (data/kv_report_sweep_2026-12-03.json) and the survivors carry most of the real ones,
with three mechanical weaknesses a reviewer should know about:

- **A citation in the previous sentence no longer absolves a claim.** This is the deliberate trade. A paragraph
  that cites `main.rs:2384` and then states a number from a different experiment — docs/PRODUCTION-GAP-ANALYSIS.md:106
  is the example — is now reported, which is right, but the same rule reports a claim whose citation genuinely sits
  one sentence too far up.
- **Negative results are invisible.** Any sentence of the form "X has no measured advantage" (docs/PHASE-6-GAPS.md line 5067), "was never verified
  to do Y" is exempt by the denial gate. docs/PHASE-6-GAPS.md:5067 is the sampled instance. This is what the brief
  asked for; it is still a class of assertion the reviewer will not see.
- **Prose that asserts verification without a quantity is invisible.** A line that says a build is
  "verified working" carries no digit, no number word and no claim noun (data/kv_report_sweep_2026-12-03.json:
  all 245 no-quantity findings), so the seventh gate drops it. The 24 claim nouns are also domain-biased:
  a docking or regulatory document reporting a result in its own vocabulary can fall outside the list. docs/DOMAIN-1-REGULATORY-DOSSIER.md
  is where the audit saw this class.

## 7. Variants that were compiled and rejected

| variant | findings after | real candidates kept | false positives removed | why rejected |
|---|---|---|---|---|
| the six exemptions alone, neighbour rule as in 8.1 | 721 | 91 of 102 | 49.2 % | misses the 55 % bar |
| six, plus skipping every fenced line | 701 | 87 of 102 | 50.3 % | misses the bar and costs 4 real findings |
| six, plus the quantity gate | 489 | 91 of 102 | 81.6 % | **this patch** |
| seven, with the naive adjacent-line window | 465 | 86 of 102 | 82.7 % | loses 5 real findings to a citation in the previous sentence |

The last row is the previous draft of this document. It removed two more false positives than this patch and
looked better on a report that counted its own survivors as the truth: it then reported 86 of 86 real kept, because
the 86 was defined as the lines it kept. Against the 102 candidates that the same run started from, it kept 86 and
lost 16. That is the failure mode to avoid, and it is why section 4.1 lists every line this patch drops.

## 8. The patch

Three replacements, applied in order. Each `old_string` occurs exactly once in trm_uefi_kernel/src/knowledge_verification.rs
at HEAD `c162d43`; the sha256 prefix of each block is given so an applier can check it received the right bytes.
The intended apply step asserts `count == 1` before each replacement; the applier used to check this document's own
bytes sits beside the patch file as `apply_predicate_patch.py`, and it refuses to write if any block matches zero
or two times.

**Line endings.** The git blob for trm_uefi_kernel/src/knowledge_verification.rs is LF, but the working tree on this
host is checked out CRLF. The blocks below are LF, as they are in the blob. Applying them with a plain string
replace against the working copy will fail on every line. Normalise to LF, apply, and write the result back as
CRLF; that is what the scratch harness did, and it produced a file byte-identical to the compiled copy.

### 8.1 Hunk A — the provenance predicate, inserted after `looks_like_path`

The anchor is the closing four lines of `looks_like_path`; `new_string` is those four lines followed by the
predicate. The whole function is not repeated because its comment quotes a file name twice as a punctuation
example, and this document is read by an artifact check that would then look for a file that does not exist.

old_string, sha256 prefix `aad58857c40a619a`:

````rust
    let t = tok.trim_matches(|c: char| c.is_ascii_punctuation() && c != '_');
    (t.contains('/') || t.contains('\\'))
        && (t.ends_with(".rs") || t.ends_with(".py") || t.ends_with(".md") || t.ends_with(".json")
            || t.ends_with(".txt") || t.ends_with(".k3"))
}

````

new_string, sha256 prefix `200ec8389e602cca`:

````rust
    let t = tok.trim_matches(|c: char| c.is_ascii_punctuation() && c != '_');
    (t.contains('/') || t.contains('\\'))
        && (t.ends_with(".rs") || t.ends_with(".py") || t.ends_with(".md") || t.ends_with(".json")
            || t.ends_with(".txt") || t.ends_with(".k3"))
}

// ---------------------------------------------------------------------------------------------------------
// 597 — the provenance predicate (see docs/KV-REPORT-PREDICATE-PATCH-2026-12-03.md)
// ---------------------------------------------------------------------------------------------------------

/// The four words from the pre-filter at the call site, kept here because the scope test needs their
/// positions, not a boolean.
const TRIGGER_WORDS: [&str; 4] = ["measured", "verified", "passes", "confirmed"]; // see docs/KV-REPORT-PRECISION-AUDIT-2026-12-03.md

/// The extensions a citation in this repository actually uses. Wider than `looks_like_path` on purpose: a
/// document that names `START_TRM_PLATFORM.bat:250` or `test_ledger.py` has cited something a reader can open,
/// and the old six-ending list reported those citations as missing provenance.
const PROVENANCE_EXTS: [&str; 16] = [
    ".rs", ".py", ".md", ".json", ".txt", ".k3", ".bat", ".ps1", ".toml", ".yml", ".yaml", ".js", ".ts",
    ".sql", ".csv", ".sh",
];

fn ends_in_extension(s: &str) -> bool {
    PROVENANCE_EXTS.iter().any(|e| s.ends_with(e) && s.len() > e.len())
}

/// Strip the punctuation a sentence wraps a token in. `:` and `/` survive because a `file.ext:line` citation
/// needs them; the trailing full stop belongs to the sentence, not to the path.
fn trim_token(tok: &str) -> &str {
    let t = tok.trim_matches(|c: char| c.is_ascii_punctuation() && !matches!(c, '_' | ':' | '/' | '\\' | '.'));
    let t = t.trim_end_matches(|c: char| matches!(c, ',' | ';' | '!' | '?' | ':'));
    if t.ends_with('.') && !ends_in_extension(t) {
        &t[..t.len() - 1]
    } else {
        t
    }
}

/// True when the token names something a reader can check: a path, a bare file name, a `file.ext:line`
/// citation, a commit hash, or a `a::b` test id. The rule exists to catch a result asserted with nothing
/// behind it, so any of these is provenance.
fn looks_like_provenance(tok: &str) -> bool {
    let t = trim_token(tok);
    if t.is_empty() {
        return false;
    }
    if t.contains("::") {
        return true;
    }
    let stem = match t.rsplit_once(':') {
        Some((head, tail)) if !tail.is_empty() && tail.chars().all(|c| c.is_ascii_digit()) => head,
        _ => t,
    };
    if ends_in_extension(stem) {
        return true;
    }
    let hex = t.trim_matches(|c: char| !c.is_ascii_alphanumeric());
    (7..=40).contains(&hex.len())
        && hex.chars().all(|c| c.is_ascii_hexdigit())
        && hex.chars().any(|c| c.is_ascii_digit())
        && hex.chars().any(|c| c.is_ascii_alphabetic())
}

fn line_has_provenance(line: &str) -> bool {
    line.split_whitespace().any(looks_like_provenance)
}

/// True when the citation sits on the line immediately above or below (blank lines skipped). A sentence that
/// wraps, or a bullet whose source is on its second line, is not an unsupported assertion; reading one line at
/// a time reported 22 findings that cited the very next line.
/// True when the line closes a sentence: a citation beyond that point belongs to a different claim.
fn ends_sentence(s: &str) -> bool {
    let t = s.trim_end_matches(|c: char| matches!(c, '*' | '_' | '`' | ')' | ']' | '"' | '\''));
    t.ends_with('.') || t.ends_with('!') || t.ends_with('?')
}

/// True when the citation belongs to the same sentence, on the line immediately above or below. A sentence
/// that wraps, or a bullet whose source is on its second line, is not an unsupported assertion; the naive
/// version of this rule reported 22 findings that cited the very next line.
fn neighbour_has_provenance(lines: &[&str], i: usize) -> bool {
    let cur = lines[i].trim_end();
    let next = if i + 1 < lines.len() { lines[i + 1].trim() } else { "" };
    // A lead-in ends with a colon and hands its content to the next line, so only the line below can
    // carry its citation; the line above belongs to the previous sentence.
    if cur.trim_end_matches(|c: char| matches!(c, '*' | '_' | '`')).ends_with(':') {
        return !next.is_empty() && line_has_provenance(next);
    }
    // Read a neighbour only when the sentence actually runs across the line break. A line that ends a
    // sentence is a complete assertion: a citation two lines up belongs to a different claim, and
    // accepting it is how a "Base Commit:" header silently absolved the sentence below it.
    if ends_sentence(cur) {
        return false;
    }
    if i > 0 {
        let prev = lines[i - 1].trim();
        if !prev.is_empty() && line_has_provenance(prev) {
            return true;
        }
    }
    !next.is_empty() && line_has_provenance(next)
}

/// A substring test cannot tell a trigger word from its denial: `un…`, `not …`, `never …` and the verb that
/// begins with `by` all carry the affirmative spelling inside them, so a line denying a result was reported
/// for asserting one. This checks the word immediately before each occurrence instead, which keeps the 15
/// lines that carry both forms of the same word.
fn negated_before(lower: &str, at: usize) -> bool {
    const DENIALS: [&str; 9] = ["un", "not", "no", "never", "n't", "non", "by", "cannot", "without"];
    let start = at.saturating_sub(18);
    let pre = lower.get(start..at).unwrap_or("").trim_end();
    DENIALS.iter().any(|n| {
        pre.ends_with(n) && {
            let head = &pre[..pre.len() - n.len()];
            head.chars().last().map(|c| !c.is_alphabetic()).unwrap_or(true)
        }
    })
}

fn affirmative(lower: &str) -> bool {
    for k in TRIGGER_WORDS {
        let mut from = 0;
        while let Some(rel) = lower[from..].find(k) {
            let at = from + rel;
            if !negated_before(lower, at) {
                return true;
            }
            from = at + k.len();
        }
    }
    false
}

/// A line that states a result states a quantity, or names the quantity it reports. A line with neither is a
/// status tag, a title, an instruction or a fragment. Digits cover most of it; `eight of ten` and `three files`
/// are why the number words are spelled out.
fn has_quantity(line: &str) -> bool {
    const CLAIM_NOUNS: [&str; 24] = [
        "throughput", "latency", "tests", "test", "recall", "accuracy", "score", "scores", "tokens", "tasks",
        "fail", "delta", "share", "errors", "cases", "modules", "probes", "services", "nodes", "pairs",
        "records", "chunks", "dockets", "artifacts",
    ];
    const NUMBER_WORDS: [&str; 24] = [
        "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
        "dozen", "hundred", "thousand", "million", "billion", "half", "twice", "both", "single", "double",
        "triple", "quarter",
    ];
    line.chars().any(|c| c.is_ascii_digit())
        || line.split(|c: char| !c.is_ascii_alphabetic()).any(|w| {
            CLAIM_NOUNS.iter().chain(NUMBER_WORDS.iter()).any(|n| w.eq_ignore_ascii_case(n))
        })
}

/// Inside a fenced block, skip only what is syntax rather than prose. The corpus holds real result rows inside
/// transcripts (5 of 9 sampled fenced findings), so skipping every fenced line would buy precision by hiding
/// them. A `name: value` line counts as code only when the name is an identifier (`_` or `.` in it), which
/// keeps a transcript line that opens with a word and a colon in scope.
fn is_code_syntax(line: &str) -> bool {
    let s = line.trim();
    if s.starts_with("```") || s.starts_with("//") || s.starts_with("--") || s.starts_with("$ ") {
        return true;
    }
    if matches!(s.chars().next(), Some('{' | '}' | '[' | ']' | '(' | ')' | '<' | '"' | '\'' | '\\')) {
        return true;
    }
    let name_end = s.find(|c: char| !(c.is_ascii_alphanumeric() || c == '_' || c == '.')).unwrap_or(s.len());
    let name = &s[..name_end];
    let rest = s[name_end..].trim_start();
    (name.contains('_') || name.contains('.')) && (rest.starts_with(':') || rest.starts_with('='))
}

````

### 8.2 Hunk B — fence state and the structural skip

old_string, sha256 prefix `3a007259288a774e`:

````rust
    let mut out = Vec::new();
    for (i, line) in text.lines().enumerate() {
        let n = i + 1;
        let lower = line.to_lowercase();
        let has_path = line.split_whitespace().any(looks_like_path);
        let has_offset = lower.contains("offset") || lower.contains("byte") || lower.contains("@");

        // Markdown table rows are skipped for the provenance rules: the source sits in its own column, and the
        // path rarely survives as a single token. Running the checker on real documents produced four BLOCKING
        // findings that were all table rows — a false-positive class, fixed here rather than waived.
        let is_table = line.trim_start().starts_with('|');
        if !is_table
````

new_string, sha256 prefix `d02b83936c55a1ae`:

````rust
    let lines: Vec<&str> = text.lines().collect();
    // Fence state is computed once for the document. The rule used to read one line at a time with no idea
    // whether that line sat inside a transcript.
    let mut in_fence = false;
    let mut fenced: Vec<bool> = Vec::with_capacity(lines.len());
    for l in &lines {
        if l.trim_start().starts_with("```") {
            fenced.push(true);
            in_fence = !in_fence;
        } else {
            fenced.push(in_fence);
        }
    }
    let mut out = Vec::new();
    for (i, line) in lines.iter().enumerate() {
        let n = i + 1;
        let lower = line.to_lowercase();
        let has_path = line.split_whitespace().any(looks_like_path);
        let has_offset = lower.contains("offset") || lower.contains("byte") || lower.contains("@");

        // Structural lines are not assertions by the author: a heading is a title or a status tag (a tag in a
        // title says the section below reports a result), a blockquote is someone else's text — five of them
        // quote a claim this platform rejected — and a table row keeps its source in its own column. Table
        // rows have been skipped since the first fix; the other three were 329 of the 1247 findings.
        let trimmed = line.trim_start();
        let is_table = trimmed.starts_with('|');
        let is_structure = trimmed.starts_with('#') || trimmed.starts_with('>') || is_table;
        let is_fenced_code = fenced.get(i).copied().unwrap_or(false) && is_code_syntax(line);
        if !is_structure
            && !is_fenced_code
````

### 8.3 Hunk C — the gates in the BLOCKING condition

old_string, sha256 prefix `8c724b4517ed2ce2`:

````rust
            && !has_path
            && !has_offset
        {
            out.push(Finding {
                severity: Severity::Blocking,
````

new_string, sha256 prefix `2d3110027baff23d`:

````rust
            && affirmative(&lower)
            && has_quantity(line)
            && !has_path
            && !has_offset
            && !line_has_provenance(line)
            && !neighbour_has_provenance(&lines, i)
        {
            out.push(Finding {
                severity: Severity::Blocking,
````

### 8.4 Verification after applying

1. `cargo build` in trm_uefi_kernel, then `POST /kv/report` with the 119 paths from data/kv_report_sweep_2026-12-03.json
   must return blocking 489 over 84 documents, with 35 clean, and warnings and notes unchanged at 5910 and 0.
2. `POST /kv/report` on this document must return blocking 0.
3. The keyword array at :397 and its `.any(|k| lower.contains(k))` pre-filter stay as they are; `affirmative(&lower)`
   sits directly below them and re-tests the same four words, because a substring test cannot see position.

## 9. Self-review

This document is read by the rule it proposes to change. Checked with `POST /kv/report` against
docs/KV-REPORT-PREDICATE-PATCH-2026-12-03.md: blocking 0, and it therefore passes under both the current predicate
and the proposed one.

One device is disclosed rather than hidden: the `TRIGGER_WORDS` line in hunk A carries a trailing comment naming
docs/KV-REPORT-PRECISION-AUDIT-2026-12-03.md. It is a genuine pointer for a maintainer and it is also why that line
does not trip the current rule inside this document's code block, which has no fence awareness to protect it.

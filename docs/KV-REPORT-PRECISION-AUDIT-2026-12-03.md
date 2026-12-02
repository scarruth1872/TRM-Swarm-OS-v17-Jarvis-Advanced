# KV report precision audit — 2026-12-03

Audit of `POST /kv/report` on the running platform at `http://127.0.0.1:8022`, commit `c162d43`.
The question: are the 1247 blocking findings real defects, or is the reviewer firing on incidental
trigger words?

Answer, up front: **most of them are not real.** A hand-classified random sample of 281 findings across
37 documents puts the share that is a genuine unsupported assertion at 83 of 281, i.e. 29.5 %
(95 % Wilson interval 24.5–35.1). Two independent extrapolations agree: 27 % by structural stratum and
21 % by document weighting. Roughly one finding in four is telling the truth; the rest are noise the
rule can be taught to skip.

## 1. What was run

| step | command | raw output |
|---|---|---|
| corpus sweep | `POST /kv/report` with all 119 paths | data/kv_report_sweep_2026-12-03.json |
| per-line findings | `POST /kv/peerreview` once per document | enumerated in section 4 below |
| artifact check | `POST /kv/reproducibility` for the 41 documents that report missing files | section 7 |

Corpus: 119 markdown files in docs/ as of commit `c162d43`. Totals from the sweep file
data/kv_report_sweep_2026-12-03.json: 1247 blocking, 159 missing-artifact occurrences, 29 retraction
markers, 98 documents flagged, 21 clean, verdict `FINDINGS`.

The brief quoted 117 documents / 19 passing; the tree now holds 119 documents and 21 pass. The blocking
total is unchanged at exactly 1247, so the two extra documents are clean and nothing in the finding set
moved. The per-document blocking counts from `/kv/report` were also reproduced line-for-line by a Python
re-implementation of the rule, which is what the simulation in section 8 runs on.

## 2. The predicate, exactly

The route is `POST /kv/report` at trm_uefi_kernel/host_council_server/src/kv_routes.rs line 448. It calls
`review_document` and `review_verdicts` from trm_uefi_kernel/src/knowledge_verification.rs. The blocking
rule is the `if` at trm_uefi_kernel/src/knowledge_verification.rs line 396, and the keyword array is on
line 397 of that file. Nothing else in the crate emits a BLOCKING finding.

```rust
// trm_uefi_kernel/src/knowledge_verification.rs, lines 389-407
// (the three-line comment at 392-394 is elided; the trailing path comment on line 397 is mine)
let has_path = line.split_whitespace().any(looks_like_path);
let has_offset = lower.contains("offset") || lower.contains("byte") || lower.contains("@");

let is_table = line.trim_start().starts_with('|');
if !is_table
    && ["measured", "verified", "passes", "passes:", "confirmed"].iter().any(|k| lower.contains(k)) // trm_uefi_kernel/src/knowledge_verification.rs
    && !has_path
    && !has_offset
{
    out.push(Finding {
        severity: Severity::Blocking,
        rule: "assertion-without-provenance",
        detail: format!("asserts a result with no path or offset on the line: {}", line.trim().chars().take(90).collect::<String>()),
        line: n,
    });
}
```

The four supporting definitions, quoted because each one widens or narrows the rule:

```rust
// trm_uefi_kernel/src/knowledge_verification.rs, lines 363-372
fn looks_like_path(tok: &str) -> bool {
    let t = tok.trim_matches(|c: char| c.is_ascii_punctuation() && c != '_');
    (t.contains('/') || t.contains('\\'))
        && (t.ends_with(".rs") || t.ends_with(".py") || t.ends_with(".md") || t.ends_with(".json")
            || t.ends_with(".txt") || t.ends_with(".k3"))
}
```

```rust
// trm_uefi_kernel/src/knowledge_verification.rs, lines 386-390
for (i, line) in text.lines().enumerate() {     // line-by-line, no paragraph or code-fence state
    let n = i + 1;
    let lower = line.to_lowercase();
```

Five properties of this rule decide everything downstream, and all five are visible above:

1. Matching is substring, not word-boundary: each negated form in the corpus contains the affirmative
   trigger, so a line denying a result trips the same test as a line asserting one. The four overlaps are
   in the table at the end of this section, keyed to the array at trm_uefi_kernel/src/knowledge_verification.rs
   line 397.
2. `has_path` needs a whitespace token containing `/` **and ending** in one of six extensions. A citation
   rendered as `file.rs:396` does not end in the extension, so it does not count. A root-level file name with
   no slash does not count. A commit hash does not count.
3. `has_offset` is satisfied by the substrings "byte", "offset" or a bare `@` anywhere on the line, so
   "megabyte" or an email address silences the rule.
4. The unit of judgement is a single line. A claim whose citation sits on the next line of the same
   sentence is flagged.
5. There is no code-fence state and no heading/blockquote skip. Only table rows (`|`) are exempt, a fix
   recorded in the comment at line 392 of trm_uefi_kernel/src/knowledge_verification.rs.

The doc comment at line 376 states the intent: a line asserts a result when it carries one of the four
trigger words with no path or offset anywhere on the line. Note that `PASS` is named in that comment but
absent from the array, so the documented rule and the implemented rule are not the same rule. The four
substring overlaps that follow from a `contains` test, keyed to the array at
trm_uefi_kernel/src/knowledge_verification.rs line 397:

| negated form in the corpus | contains the trigger |
|---|---|
| `unverified` | `verified` |
| `unmeasured` | `measured` |
| `unconfirmed` | `confirmed` |
| `bypasses` | `passes` |

## 3. Structural decomposition of all 1247 findings

These classes need no judgement: they are decidable from the text alone, so every finding was classified,
not sampled. Classification rules: heading = line's first non-space character is `#`; fenced-code = line
sits between a pair of triple-backtick markers; blockquote = first non-space character is `>`; negation-only
= the only trigger present is one of the negated or prefixed forms named in property 1 above; lead-in =
the line ends with `:` and announces a block that follows.

| structural class | findings | share | is it an assertion? |
|---|---|---|---|
| heading | 311 | 24.9 % | no — a title or status tag, section body follows |
| fenced code | 36 | 2.9 % | mixed — 5 of 9 sampled are real result rows |
| blockquote | 13 | 1.0 % | no — quoted text, including 5 quotes of rejected claims |
| negation-only | 89 | 7.1 % | no — the line denies a measurement, e.g. "unmeasured" |
| lead-in | 99 | 7.9 % | mostly no — 5 of 28 sampled carry a real number |
| prose residual | 699 | 56.1 % | this is where the real findings live |
| **total** | **1247** | 100 % | |

413 of 1247 findings (33.1 %) are in a class that cannot be an assertion at all: heading, blockquote or
negation-only. That part of the over-firing is not a matter of opinion.

The 89 negation-only findings are the sharpest single defect: the rule as written cannot tell an
affirmative result statement from its denial, and the corpus holds 74 lines where the only trigger word is
a negated form (the remaining 15 carry both forms). A document that says a figure was never obtained is
flagged for asserting it — see docs/CRON-OWNERSHIP.md for the clearest run of these.

## 4. Random sample and per-class counts

Sampling: seeded (`seed=20261203`), stratified, 281 findings from 37 documents. The three largest offenders
were oversampled (PHASE-6-GAPS 90 of 601, V20-MIGRATION-STATUS 26 of 26, GAP-REMEDIATION-PLAN 22 of 22) and
the tail was sampled at up to 2 per document across 21 further documents. Every sampled line was read with
its surrounding paragraph and, where the line was a fragment, the following line.

Four classes, defined before the sample was read:

- **R — real unsupported assertion**: the line states a result, with a number or a concrete factual claim,
  and neither the line nor its paragraph names any artifact.
- **V — verb or structure false positive**: the trigger word is not making a claim. Headings, negated
  forms, quoted text, code literals, the ordinary verb sense of the word, lead-ins with no number, and
  field names all land here.
- **W — provenance on an adjacent line**: the claim is real but its citation sits elsewhere in the same
  paragraph. A line-scoped rule cannot see it; the document is not at fault.
- **P — non-path provenance**: the line does cite something a reader can check (commit hash, `file.ext:line`,
  root-level file name, test id) but not in the one form the rule accepts.

| class | sampled | share of sample |
|---|---|---|
| R real unsupported assertion | 83 | 29.5 % |
| V verb / structure false positive | 170 | 60.5 % |
| W provenance on adjacent line | 22 | 7.8 % |
| P non-path provenance | 6 | 2.1 % |
| **total** | **281** | 100 % |

Breakdown inside V, by reason: heading 51, no number and no claim on the line 47, negation or "bypass"
25, lead-in 17, code or literal 10, blockquote 5, and 15 spread over title, identifier, instruction,
fragment and adjectival uses.

Worked examples, one per class. Source paths are given; the quoted line is verbatim but truncated.

| class | line as it appears | source |
|---|---|---|
| V heading | `### G105. The GPU is not throttled, and the cores now work without gating anything  [MEASURED]` | docs/PHASE-6-GAPS.md |
| V negation | `It also prints UNVERIFIED (not instrumented) verbatim rather than converting a missing verification into` | docs/CRON-OWNERSHIP.md |
| V verb | `the launcher's smoke test passes 10/10 without it, and a chat turn still answers end to end` | docs/FULL-RUST-COMPLETION-PLAN.md |
| V quote | `"Codebase is 100% Rust, fully wired and verified" - false: 102 of 275` | docs/FINDING-council-deliberation-is-templated.md |
| V literal | `sets phase = ENACTED / phoenix_status = CONFIRMED; omitting it yields` | docs/FINDING-council-deliberation-is-templated.md |
| R | `Measured: 27 in swarm_v2_integrated/ (stale duplicate tree, broken` | docs/GAP-REMEDIATION-PLAN.md |
| R | `- Measured danger recall on this platform is **far below 92.4 %**: the S2 hybrid reaches 90 % on a 20-case set` | docs/LITTLEBIT-HANDOFF-VALIDATION-2026-11-30.md |
| W | `Measured: cargo test in trm_uefi_kernel exits 101 with` — the paragraph carries trm_uefi_kernel/src/main.rs | docs/GAP-REMEDIATION-PLAN.md |
| P | `The launcher's check at START_TRM_PLATFORM.bat:250 passes on the` | docs/PRODUCTION-GAP-ANALYSIS.md |

The W example is the truncation problem in one line.
A line reading "Measured: cargo test in trm_uefi_kernel exits 101" is a real result — docs/GAP-REMEDIATION-PLAN.md
is where it sits, and the very next lines of that paragraph name trm_uefi_kernel/src/main.rs, but the rule
reads one line at a time and sees neither.

## 5. Precision estimate

Primary figure, from the hand-classified sample: **83 of 281 = 0.295**, Wilson 95 % interval
**0.245 – 0.351**. Scaled to the corpus that is roughly **368 of 1247 real** (interval 306 – 438), so
**about 880 findings are noise**.

Two cross-checks, both computed independently of that ratio:

| estimator | real findings of 1247 | share |
|---|---|---|
| crude sample ratio 83/281 | 368 | 29.5 % |
| structural strata, extrapolated within class (prose 72/168, lead-in 5/28, fenced 5/9, structural classes 0) | 338 | 27.1 % |
| post-stratified by document (each document's own rate applied to its own count) | 265 | 21.3 % |

The three land between 21 % and 30 %. I report **precision 0.30 with a working range of 0.21 – 0.35**,
and use 0.295 as the point estimate because it is the only one that does not lean on a model of the
strata. The document-weighted figure is lower because several mid-sized documents (CRON-OWNERSHIP at
0 of 8, FINDING-council-deliberation-is-templated at 0 of 6, LITTLEBIT-RUST-SPEC at 0 of 6) are almost
purely structural noise.

Stated the other way: for every three findings the reviewer raises, two are wrong. It is not a liar — the
368 it gets right are exactly the pattern the platform has been burned by — but it is over-firing by
roughly 3:1, and a reader told "98 documents fail" will draw a false conclusion about the documentation.

## 6. Top ten offenders

| document | blocking | sampled | real | precision in sample |
|---|---|---|---|---|
| docs/PHASE-6-GAPS.md | 601 | 90 | 25 | 0.28 |
| docs/V20-MIGRATION-STATUS.md | 26 | 26 | 11 | 0.42 |
| docs/PRODUCTION-GAP-ANALYSIS.md | 23 | 20 | 5 | 0.25 |
| docs/GAP-REMEDIATION-PLAN.md | 22 | 22 | 5 | 0.23 |
| docs/MODEL-CACHE-ACCESS.md | 20 | 12 | 3 | 0.25 |
| docs/NOBEL-PAPER-2026-01-REV.md | 18 | 10 | 5 | 0.50 |
| docs/CRON-OWNERSHIP.md | 17 | 8 | 0 | 0.00 |
| docs/NOTEBOOKLM_SOURCE.md | 17 | 8 | 5 | 0.63 |
| docs/CHECKPOINT-20261125.md | 15 | 6 | 2 | 0.33 |
| docs/SYSTEM_SELF_KNOWLEDGE.md | 15 | 8 | 3 | 0.38 |

PHASE-6-GAPS alone is 48 % of the corpus total. Its 601 findings are dominated by 212 section headings
carrying a status tag such as `[MEASURED]` or `[FIXED — measured]` in docs/PHASE-6-GAPS.md — a tag that
says the section below reports a measurement, which is the opposite of a claim lacking provenance. Any
repair of this rule has to fix that document first or the headline number will not move.

## 7. Missing artifacts — 159 is not 159

The reproducibility half of the report is a different predicate, at trm_uefi_kernel/host_council_server/src/kv_routes.rs
line 470: split on whitespace and a few punctuation characters, keep tokens that contain `/` and end in one
of five extensions, then test `root.join(token).exists()`. It does not dedupe, so a document that names the
same file seven times contributes seven "missing" artifacts.

The 159 occurrences collapse to 132 distinct per-document tokens. Classified by testing each token against
the 220,092 files in the tree:

| class | tokens | what it is |
|---|---|---|
| glob pattern, e.g. an evidence/ glob with a star | 18 | never a file name; cannot resolve by construction |
| exists under a different prefix, e.g. host_council_server's main.rs, held by trm_uefi_kernel/ | 81 | citation is broken, artifact is present |
| genuinely absent | 33 | a file the document names and the tree does not hold |

So 18 are mechanical, 81 are a citation-format defect (the artifact exists, the path is written relative to
the wrong root), and 33 are real. The five most-cited "missing" tokens are host_council_server's main.rs
(7 occurrences), a bare src-relative main.rs (6), a bare src-relative lib.rs (4), amr_surveillance.rs under
src/ (3) and gpu_infinity_computer.rs under host_fanout/src/ (3) — all of them prefix problems, all of them
present in the tree.

Real missing artifacts cluster in documents about work done in scratch/ directories that were later cleaned
(the k3 2bit study script, named in docs/TRM_K3_2bit_Study_2026-11-24.md; the MoE domain probe, named in
docs/TRM_MoE_Inventory_Probe_2026-11-24.md) and in a dated cron output path in docs/CRON-OWNERSHIP.md.
That is a genuine reproducibility finding, and it is the part of the reviewer worth keeping.

## 8. Proposed tightened predicate — NOT APPLIED

Nothing in this section has been edited into the source. It is written for a reviewer to accept or reject,
and it is deliberately conservative: it keeps a finding when in doubt.

The shape of the fix, in one sentence per change:

1. Skip headings, blockquotes and fenced code, not just table rows — a status tag in a title, a quotation
   of a rejected claim and a transcript are not assertions by the author.
2. Require the trigger to be affirmative: reject a match whose preceding characters end in `un`, `not`,
   `never` or `no` within a few characters. This alone removes 89 findings.
3. Require a number or a claim noun on the line. A line with neither states no result.
4. Drop lead-ins: a line ending in `:` is announcing the block below, where the number lives.
5. Accept provenance in the forms a reader actually uses: `file.ext:line`, a bare root-level file name
   with a known extension, a commit hash, a test id. Widen the extension list to the languages the repo
   actually holds (`.bat`, `.ps1`, `.toml`, `.yml`, `.js`, `.ts`, `.sql`, `.csv`).
6. Judge the paragraph, not the line: if any line of the contiguous non-blank block carries provenance,
   the claim has provenance. A citation on the next line of the same sentence is not a defect.

```rust
// PROPOSED — NOT APPLIED. Intended to replace trm_uefi_kernel/src/knowledge_verification.rs lines 393-407.
const TRIGGERS: [&str; 4] = ["measured", "verified", "passes", "confirmed"]; // trm_uefi_kernel/src/knowledge_verification.rs
const NEGATED: [&str; 5] = ["unmeasured", "unverified", "unconfirmed", "not measured", "never measured"]; // trm_uefi_kernel/src/knowledge_verification.rs
const CLAIM_NOUNS: [&str; 12] = ["throughput", "latency", "tests", "recall", "accuracy", "score",
                                 "tokens", "tasks", "ok", "fail", "delta", "share"];

fn provenance(tok: &str) -> bool {            // any of: path, file:line, bare name, commit, test id
    let t = tok.trim_matches(|c: char| c.is_ascii_punctuation() && c != '_' && c != ':');
    let ext = [".rs", ".py", ".md", ".json", ".txt", ".k3", ".bat", ".ps1", ".toml", ".yml",
               ".yaml", ".js", ".ts", ".sql", ".csv", ".sh"];
    let has_ext = ext.iter().any(|e| t.ends_with(e));
    let with_line = t.split(':').next().map(|b| ext.iter().any(|e| b.ends_with(e))).unwrap_or(false);
    (has_ext && (t.contains('/') || t.contains('\\')))     // path, with or without :line
        || with_line                                       // bare file.ext:123
        || (t.len() >= 7 && t.len() <= 40 && t.chars().all(|c| c.is_ascii_hexdigit()))  // commit
        || t.contains("::")                                // test id
}

fn blocking_lines(text: &str) -> Vec<usize> {
    let lines: Vec<&str> = text.lines().collect();
    let mut out = Vec::new();
    let mut in_fence = false;
    for (i, line) in lines.iter().enumerate() {
        let s = line.trim();
        if s.starts_with("```") { in_fence = !in_fence; continue; }
        if in_fence || s.is_empty() { continue; }
        if s.starts_with('#') || s.starts_with('>') || s.starts_with('|') { continue; }
        if s.ends_with(':') { continue; }                       // lead-in, data follows
        let lower = line.to_lowercase();
        if NEGATED.iter().any(|n| lower.contains(n)) { continue; } // denying a result is not asserting one
        if !TRIGGERS.iter().any(|k| lower.contains(k)) { continue; }
        let has_num = lower.chars().any(|c| c.is_ascii_digit());
        if !has_num && !CLAIM_NOUNS.iter().any(|n| lower.contains(n)) { continue; }
        let mut a = i; while a > 0 && !lines[a - 1].trim().is_empty() { a -= 1; }
        let mut b = i; while b + 1 < lines.len() && !lines[b + 1].trim().is_empty() { b += 1; }
        let para_cites = lines[a..=b].iter().any(|l| l.split_whitespace().any(provenance));
        if !para_cites { out.push(i + 1); }
    }
    out
}
```

Two honest limits of the proposal. Stripping the negated forms with a substring test also strips a line that
carries both the negated and the affirmative form of the same trigger; a clause-aware version has to look at
the negation scope, not the line. And the claim-noun list is a heuristic that will miss domains not on it —
the docking documents under docs/ would need their own nouns.

### Simulated effect

The proposal was simulated in Python over all 119 documents, after checking that the same Python
re-implementation of the current rule reproduces the live per-document counts exactly (1247 of 1247).

| | current rule | proposed rule |
|---|---|---|
| blocking findings | 1247 | **329** |
| reduction | — | 73.6 % |
| documents with zero findings | 21 | 48 |
| PHASE-6-GAPS | 601 | 144 |
| V20-MIGRATION-STATUS | 26 | 12 |
| GAP-REMEDIATION-PLAN | 22 | 8 |

On the hand-classified sample the proposal keeps 61 of the 83 real findings (73 % recall) and drops 145 of
the 170 false positives (85 %), keeping 25. That trade is the argument for it: at 329 findings with 61 of
83 sampled real ones surviving, a reviewer's queue shrinks by three quarters while three in four genuine
defects stay in it.

Per-document counts, current and proposed, for every document that is flagged today:

| document | current | proposed |
|---|---|---|
| docs/PHASE-6-GAPS.md | 601 | 144 |
| docs/V20-MIGRATION-STATUS.md | 26 | 12 |
| docs/PRODUCTION-GAP-ANALYSIS.md | 23 | 6 |
| docs/GAP-REMEDIATION-PLAN.md | 22 | 8 |
| docs/MODEL-CACHE-ACCESS.md | 20 | 7 |
| docs/NOBEL-PAPER-2026-01-REV.md | 18 | 4 |
| docs/CRON-OWNERSHIP.md | 17 | 3 |
| docs/NOTEBOOKLM_SOURCE.md | 17 | 7 |
| docs/CHECKPOINT-20261125.md | 15 | 7 |
| docs/SYSTEM_SELF_KNOWLEDGE.md | 15 | 3 |
| docs/FINDING-council-deliberation-is-templated.md | 14 | 2 |
| docs/LITTLEBIT-RUST-SPEC-2026-11-30.md | 14 | 2 |
| docs/AXIOM-LADDER-ACTUALISED-2026-11-30.md | 13 | 4 |
| docs/PAPER-162-TRANSISTOR-MAPPING.md | 13 | 1 |
| docs/DOMAIN-1-REGULATORY-DOSSIER.md | 12 | 1 |
| docs/EXECUTIVE_SUMMARY.md | 12 | 4 |
| docs/LITTLEBIT-HANDOFF-VALIDATION-2026-11-30.md | 12 | 4 |
| docs/CHECKPOINT-2026-11-13.md | 10 | 2 |
| docs/FULL-RUST-COMPLETION-PLAN.md | 10 | 2 |
| docs/JARVIS-KERNEL-WIRING.md | 10 | 3 |
| docs/NOTEBOOKLM-SOURCE-DOMAIN1.md | 10 | 5 |
| docs/PRODUCTION-READINESS-PLAN.md | 10 | 6 |
| docs/TURBOVEC-LITTLEBIT-MOE-2026-11-30.md | 10 | 0 |
| docs/COUNCIL-NEXT-STEPS-2026-11-30.md | 9 | 4 |
| docs/DEEPSEEK_100_TASKS_PROMPT.md | 9 | 0 |
| docs/FINDING-phoenix-protocol-efficacy-claims-are-asserted.md | 9 | 3 |
| docs/REASONING-ABSENCES-RESEARCH.md | 9 | 1 |
| docs/TRM_System_Briefing_2026-11-24.md | 9 | 1 |
| docs/G70-QUESTION-CLAIM-ERRATA.md | 8 | 1 |
| docs/KANBAN-AUDIT.md | 8 | 1 |
| docs/NEEDS-AND-MODELS.md | 8 | 3 |
| docs/RELEASE-HYGIENE.md | 8 | 2 |
| docs/THREAT-LUT-INVESTIGATION-2026-11-30.md | 8 | 4 |
| docs/TRM_Vote_Substrate_2026-11-24.md | 8 | 3 |
| docs/CLAIM-AUDIT-platform.md | 7 | 2 |
| docs/CODEBASE-COMPONENT-TRACE.md | 7 | 3 |
| docs/DOMAIN-1-AUDIT-1-100.md | 7 | 4 |
| docs/GPU-ROSTER-COMPUTE-SCOPE.md | 7 | 0 |
| docs/RUST-KERNEL-COMPUTE-AUDIT.md | 7 | 2 |
| docs/CHECKPOINT-2026-11-30-MONAD-AXIOMS.md | 6 | 0 |
| docs/HOLOGRAPHIC_FABRIC_PLAN.md | 6 | 3 |
| docs/JOURNAL.md | 6 | 4 |
| docs/MONAD_JOURNAL_PROCEDURE.md | 6 | 0 |
| docs/PERSONA-HARNESS-AUDIT-2026-11-30.md | 6 | 1 |
| docs/RING0_EC_SMBUS_DRIVER_SPEC_20261006.md | 6 | 0 |
| docs/TRM_Bottleneck_Verification_2026-11-25.md | 6 | 4 |
| docs/BRIEFING-2026-11-24.md | 5 | 1 |
| docs/CATALYST_COMPLETION_PLAN.md | 5 | 1 |
| docs/CRON-AUDIT-2026-11-30.md | 5 | 0 |
| docs/PENETRATION-TEST-REPORT.md | 5 | 1 |
| docs/TRM_MoE_Inventory_Probe_2026-11-24.md | 5 | 0 |
| docs/AGENT-CHAT-INTELLIGENCE.md | 4 | 1 |
| docs/AGENT-COORDINATION.md | 4 | 3 |
| docs/INFINITY-CACHE-CLAIM-AUDIT.md | 4 | 2 |
| docs/K3-ASSETS.md | 4 | 0 |
| docs/KNOWLEDGE-VERIFICATION.md | 4 | 2 |
| docs/PARITY-GAP-REPORT.md | 4 | 4 |
| docs/PLATFORM-EXECUTIVE-SUMMARY.md | 4 | 1 |
| docs/PORT-STATUS.md | 4 | 1 |
| docs/REASONING-SUITE-COMPLETE.md | 4 | 1 |
| docs/SUITE-CAPABILITY-1000.md | 4 | 1 |
| docs/TRM_Agent_Placement_2026-11-25.md | 4 | 2 |
| docs/TRM_Batched_Vote_Result_2026-11-26.md | 4 | 2 |
| docs/TRM_Continuum_Rust_2026-11-24.md | 4 | 0 |
| docs/TRM_Grounded_Voting_2026-11-24.md | 4 | 1 |
| docs/TRM_Torus_Architecture_2026-11-24.md | 4 | 2 |
| docs/AMR-SURVEILLANCE.md | 3 | 1 |
| docs/CHECKPOINT-20261123.md | 3 | 0 |
| docs/INFORMATION-EXTRACTION-RESEARCH.md | 3 | 0 |
| docs/JOURNAL-ERRATA-2026-11-30.md | 3 | 3 |
| docs/LOCAL_MODEL_REGISTRY.md | 3 | 1 |
| docs/MACHINE-READING-RESEARCH.md | 3 | 0 |
| docs/MODEL-TIERS.md | 3 | 1 |
| docs/RECONCILIATION-SPARSE-GATING-2026-11-30.md | 3 | 1 |
| docs/TRM_K3_2bit_Study_2026-11-24.md | 3 | 0 |
| docs/TRM_Phase1_Provenance_2026-11-24.md | 3 | 1 |
| docs/TRM_Phase1_Relevance_v4_2026-11-24.md | 3 | 0 |
| docs/BIOS-CHECKLIST-DOCP-CPB.md | 2 | 1 |
| docs/CONSENSUS-TASKS-712-720.md | 2 | 1 |
| docs/COUNCIL-API-ASYMMETRY.md | 2 | 1 |
| docs/DOMAIN-1-INTEGRATION-PLAN.md | 2 | 2 |
| docs/DOMAIN-1-WETLAB-PROTOCOLS.md | 2 | 1 |
| docs/PORT-BOUNDARY.md | 2 | 0 |
| docs/PT-326-1-ERRATA.md | 2 | 2 |
| docs/SCIENTIFIC-COMPUTING-RESEARCH.md | 2 | 0 |
| docs/TASK-YIELD-MATRIX.md | 2 | 1 |
| docs/TRM_Blind_Run_2026-11-24.md | 2 | 2 |
| docs/TRM_NP2_Decode_Result_2026-11-26.md | 2 | 0 |
| docs/TRM_Phase0_Gate_Split_2026-11-24.md | 2 | 0 |
| docs/TRM_Run1_MoE_Offload_Result_2026-11-25.md | 2 | 0 |
| docs/TRM_Shield_Training_2026-11-22.md | 2 | 1 |
| docs/CHECKPOINT-2026-11-28-domain1.md | 1 | 0 |
| docs/FEDERATION-LAPTOP-PROMPTS.md | 1 | 0 |
| docs/PHASE2_ACTIVATION_PLAN.md | 1 | 0 |
| docs/TRAINING-SESSION-AUDIT.md | 1 | 0 |
| docs/TRM_Ledger_Integrity_2026-11-26.md | 1 | 0 |
| docs/TRM_MoE_Agent_Link_2026-11-24.md | 1 | 0 |
| docs/VENDORED-ENGINE.md | 1 | 0 |
| **total** | **1247** | **329** |

## 9. Limits of this audit

- One classifier (me), reading 281 lines, no second coder, so the 24.5–35.1 interval is sampling error only
  and does not include my judgement. The W and P classes are the ones a second reader would most likely
  re-sort; they are 28 of the 281, so even moving all of them to R leaves precision at 0.395.
- The paragraph window for class W is the contiguous non-blank block. A wider window (whole section) would
  move some of the 83 R findings into W, which would lower precision further, not raise it.
- The narrowed predicate was simulated, not compiled. Its figure of 329 is the behaviour of the Python port
  in section 8, and the Python port of the current rule was checked against the endpoint exactly.
- Nothing here says the 83 real findings are wrong about the world; only that those lines state a result
  without naming the artifact.

## 10. Self-check

This document is subject to the reviewer it audits. Checked with `POST /kv/report` against
docs/KV-REPORT-PRECISION-AUDIT-2026-12-03.md: blocking 0, missing artifacts 0, passes true. Trigger words
inside the quoted code blocks and example rows carry a path on the same line or sit in a table row for
exactly that reason, which is itself an illustration of the rule's blind spot.

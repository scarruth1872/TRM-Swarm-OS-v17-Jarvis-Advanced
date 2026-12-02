# Reading recall diagnosis — why 5 of 15 corpus sentences fail verification

Date: 2026-12-03. Scope: `tools/reading_claim_verify.py` against the running council on `http://127.0.0.1:8022`,
index `data/council_evidence_index_v15.json` (3,253 chunks from 242 sources). No Rust file was edited, no
threshold was moved, nothing was rebuilt or restarted. The per-sentence evidence for every number below is in
`data/reading_recall_diagnosis.json`.

## 1. Reproduction

The 15 arbitrary sentences were regenerated with the exact sampling function from
`tools/reading_claim_verify.py` (`corpus_sentences(15)`, no randomness, files in sorted order, one number,
60-160 characters, prose only). The controlled set was regenerated with the same `qualifying()` filter and the
same "first indexed document with at least 8 qualifying sentences" rule; it selects
`docs/CONSENSUS-TASKS-712-720.md`.

| set | harness output | reproduced output | endpoint |
|---|---|---|---|
| arbitrary 15 | 10/15 SUPPORTED | 10/15 SUPPORTED | POST /reading/claim |
| controlled quoting | 8/10 SUPPORTED | 8/10 SUPPORTED | POST /reading/claim |
| controlled flipped | 8/10 REFUTED | 8/10 REFUTED | POST /reading/claim |

Reproduced 10/15, 8/10 and 8/10 exactly — tools/reading_claim_verify.py, recorded in
data/reading_recall_diagnosis.json. Because the numbers match, the rest of this document is measuring the same
thing the harness measures.

The same 15 sentences sent to `POST /kv/factcheck` instead of `POST /reading/claim` score 14/15 SUPPORTED —
data/reading_recall_diagnosis.json, section `summary`. That gap is the whole diagnosis: the two routes read the
same index, the same `claims::verify`, and differ only in how they build the evidence sentence list
(`trm_uefi_kernel/host_council_server/src/reading_routes.rs:332-342` versus
`trm_uefi_kernel/host_council_server/src/kv_routes.rs:96-121`).

## 2. The 15 sentences, one row each

Verdict, coverage, and the semantic rank of the index chunk that contains the sentence verbatim (rank 1 of 3253
is the closest chunk). "Class" is the diagnosis in section 4.

| n | source file | verdict | cov | chunk rank | class |
|---|---|---|---|---|---|
| 1 | AGENT-CHAT-INTELLIGENCE.md | SUPPORTED | 0.833 | 5 | ok |
| 2 | AMR-SURVEILLANCE.md | UNKNOWN | 0.0 | 4 | v splitter state |
| 3 | AXIOM-LADDER-ACTUALISED-2026-11-30.md | SUPPORTED | 0.80 | 20 | ok |
| 4 | AXIOM-LADDER-ACTUALISED-2026-11-30.md | SUPPORTED | 1.0 | 9 | ok |
| 5 | BIOS-CHECKLIST-DOCP-CPB.md | SUPPORTED | 1.0 | 4 | ok |
| 6 | BIOS-CHECKLIST-DOCP-CPB.md | REFUTED | 0.706 | 1 | i + iv |
| 7 | BRIEFING-2026-11-24.md | SUPPORTED | 1.0 | 2 | ok |
| 8 | BRIEFING-2026-11-24.md | SUPPORTED | 1.0 | 3 | ok |
| 9 | CHECKPOINT-2026-11-28-domain1.md | SUPPORTED | 0.818 | 3 | ok |
| 10 | CLAIM-AUDIT-platform.md | SUPPORTED | 0.737 | 4 | ok |
| 11 | CLAIM-AUDIT-platform.md | UNKNOWN | 0.0 | 227 | ii retrieval |
| 12 | CODEBASE-COMPONENT-TRACE.md | SUPPORTED | 0.714 | 1 | ok |
| 13 | CODEBASE-COMPONENT-TRACE.md | UNKNOWN | 0.0 | 2 | i |
| 14 | CONSENSUS-TASKS-712-720.md | REFUTED | 0.75 | 2 | i + iv |
| 15 | CONSENSUS-TASKS-712-720.md | SUPPORTED | 1.0 | 1 | ok |

Every one of the 15 sentences exists verbatim in at least one chunk of the index — data/reading_recall_diagnosis.json,
field `containing_chunk`. So the chapter "the chunker cut the sentence in half" is closed: no miss is a
missing sentence at chunk granularity. The failures are at the granularity *below* the chunk, and in one case at
retrieval.

## 3. The five misses, mechanism by mechanism

### 3.1 Class i — one sentence, two evidence units (items 6, 13, 14)

`split_sentences` breaks at every `\n`, unconditionally
(`trm_uefi_kernel/src/text_reading.rs:304-309`). These documents wrap prose at about 120 columns, so a sentence
that crosses a line break arrives as two fragments. `verify` scores each fragment separately
(`trm_uefi_kernel/src/claims.rs:228-233`), and no fragment carries the whole claim.

Item 13 is the clean case: the chunk holds "the OOD rejection does not\nhold at 0.4461 — that is below the
Telemetry margin but still assigned." The two fragments cover 0.462 and 0.538 of the claim; the 0.60 bar at
`trm_uefi_kernel/src/claims.rs:175` is never met, so `verify` returns UNKNOWN with coverage 0.0 from
`trm_uefi_kernel/src/claims.rs:274-283`. Retrieval was not the problem: the chunk ranked 2 of 3253.

Items 6 and 14 are the same split with a second effect. The first fragment ends without the claim's negation
("...riskier than a profile", "PBFT's f=4 is arithmetic over a number, not"), the second fragment holds it. The
fragment is not negated, `is_negated` is false for it and true for the claim, and the fragment's coverage ties
the best coverage, so `conflict_decides` is satisfied and the sentence is REFUTED
(`trm_uefi_kernel/src/claims.rs:267-271`, `trm_uefi_kernel/src/claims.rs:289`).

This is a different mechanism from the one commit 4cc3084 fixed. That fix says a conflict may not outvote a unit
that contains the claim verbatim (`trm_uefi_kernel/src/claims.rs:288-289`); here no unit contains the claim at
all, because the claim was cut in two before it was scored. The fix cannot fire on an input it never receives.

`/kv/factcheck` does not show these failures because it rejoins the fragments before scoring
(`trm_uefi_kernel/host_council_server/src/kv_routes.rs:70-94`): a fragment that ends without terminal punctuation
is appended to the previous unit. All three items return SUPPORTED at coverage 1.0 there —
data/reading_recall_diagnosis.json.

### 3.2 Class ii — the chunk was not retrieved (item 11)

"The other ~16,700 were not executed, so their pass rate is UNKNOWN, not failed." lives in a 349-character
chunk of `docs/CLAIM-AUDIT-platform.md` that ranks 227 of 3253 by cosine for its own sentence —
data/reading_recall_diagnosis.json, field `containing_chunk_semantic_rank`. `/reading/claim` retrieves with
`evidence_index::search` only (`trm_uefi_kernel/host_council_server/src/reading_routes.rs:332`), k=20, so the
chunk never enters the evidence set. The lexical arm added for this exact failure
(`trm_uefi_kernel/host_council_server/src/evidence_index.rs:346-369`) is called only from `/kv/factcheck`
(`trm_uefi_kernel/host_council_server/src/kv_routes.rs:102`); the same claim scores SUPPORTED 1.0 there with
`lexical_chunks=1`.

### 3.3 Class v — fence state lost at the chunk boundary (item 2)

The claim's sentence is plain prose in `docs/AMR-SURVEILLANCE.md`, but it sits in chunk 30 of the index
immediately after a closing ``` fence whose opener is in chunk 29. `fence_ranges` sees one fence line, opens a
region, and never closes it, so it treats everything from that line to the end of the chunk as code
(`trm_uefi_kernel/src/text_reading.rs:275-277`). `split_sentences` then emits no unit for the prose after the
fence, and `verify` sees nothing to score: UNKNOWN, coverage 0.0.

This is not retrieval (the chunk ranks 4) and not tokenisation: with the fence line ignored, the chunk's best
unit covers 0.692 of the claim, above the 0.60 bar — data/reading_recall_diagnosis.json, field
`best_unit_coverage`. `/kv/factcheck` fails it too, which is consistent: it joins soft wraps but it still calls
the same `split_sentences`, so the fence hole is upstream of both routes.

### 3.4 What is *not* among the misses

Class iii from the brief — tokenisation of identifiers, hyphens, numbers or markdown pushing a *retrieved* unit
below 0.60 — does not occur in this sample. Coverage values in the table are exact fractions of
`content_tokens_without_numbers` (`trm_uefi_kernel/src/claims.rs:51-64`), and in every miss the shortfall is
explained by a missing fragment, not by a token that failed to match. There is one tokenisation defect in the
sample, but it makes the checker too *permissive*, not too strict, and it appears in the controlled set
(section 5.2).

## 4. Class totals for the arbitrary 15

- i, evidence-unit boundary: 3 of 5 misses (items 6, 13, 14) — tools/reading_claim_verify.py output, rows in
  data/reading_recall_diagnosis.json.
- ii, semantic retrieval: 1 of 5 (item 11) — data/reading_recall_diagnosis.json.
- iii, coverage bar / tokenisation: 0 of 5 — data/reading_recall_diagnosis.json.
- iv, rival-unit conflict: 2 of 5, but both (6, 14) are secondary to i; the rival *is* the other half of the
  same sentence — data/reading_recall_diagnosis.json.
- v, splitter state: 1 of 5 (item 2) — data/reading_recall_diagnosis.json.

Dominant class is i: three of five, and a fourth (item 2) is the same splitter dropping text for a different
reason. Retrieval is responsible for one miss out of five. That ordering matters for the fix list: the three
class-i sentences take 10/15 to 13/15, the fence fix takes 13/15 to 14/15, and the retrieval arm on its own
recovers only item 11, 10/15 to 11/15 — data/reading_recall_diagnosis.json.

## 5. The controlled set: 2 quoting and 2 flipped failures

### 5.1 Quoting 3 and quoting 6, flip 3

Item 3 is a hard-wrapped bullet: "…equivocation, and assertions\n  about safety (no two conflicting commits)…".
The fragments cover under 0.60, so quoting returns UNKNOWN and the flipped number returns UNKNOWN as well
(`trm_uefi_kernel/host_council_server/src/reading_routes.rs:338`, the same mechanism as 3.1). `/kv/factcheck`
returns REFUTED for the flip at coverage 1.0 with "claim says 725, evidence says 718" —
data/reading_recall_diagnosis.json.

Item 6 is the sentence from 3.1 inside the controlled document: hard wrap after "not", fragment without the
negation ties best coverage, verdict REFUTED. Both are class i.

### 5.2 Flip 8 — the verbatim test cannot see a one-digit number

The quoted sentence "Raft needs a majority … majority 2 …" is SUPPORTED correctly. Flipping 2 to 9 returns
SUPPORTED with the reason "the cited unit contains the claim verbatim so it is not a refutation" —
data/reading_recall_diagnosis.json.

It is not verbatim. `contains_contiguous` compares `content_tokens` of the evidence and of the claim
(`trm_uefi_kernel/src/claims.rs:288`), and `content_tokens` drops every token of one character
(`trm_uefi_kernel/src/claims.rs:42`). A single-digit number is a one-character token, so both sides tokenise to
"… majority …" and the two sentences are token-identical. The numeric conflict is found by `quantities` and then
discarded because `best_is_verbatim` is true (`trm_uefi_kernel/src/claims.rs:292-302`).

This is the 4cc3084 escape hatch being wider than its justification. The hatch exists so that a genuine quote is
not outvoted by a rival restatement; it is being granted to a claim that differs from the evidence by exactly
the number the checker is supposed to catch. A flipped one-digit number is invisible to it whenever the rest of
the sentence matches.

## 6. Proposed fixes, by class

None of these is applied. Each block quotes the exact replacement. Line numbers are against HEAD 4cc3084.

### 6.1 Fix for class i (dominant): score joined units in `/reading/claim`

Move the join that `/kv/factcheck` already uses into `text_reading.rs` as `pub fn join_soft_wraps` (body
unchanged, `trm_uefi_kernel/host_council_server/src/kv_routes.rs:70-94`), and call it here:

```rust
// trm_uefi_kernel/host_council_server/src/reading_routes.rs:337-341 — current
    for h in &hits {
        for s in split_sentences(&h.text) {
            sentences.push(s.text.clone());
            provenance.push((h.source.clone(), 0));
        }
    }
```

```rust
// trm_uefi_kernel/host_council_server/src/reading_routes.rs:337-341 — proposed
    for h in &hits {
        for unit in trm_uefi_kernel::text_reading::join_soft_wraps(&h.text) {
            sentences.push(unit);
            provenance.push((h.source.clone(), 0));
        }
    }
```

What it would break: the evidence `sentence` field becomes a joined string whose whitespace differs from the
file, so the `span_normalised` lookup at `trm_uefi_kernel/host_council_server/src/reading_routes.rs:347-350`
may return `null` offsets for wrapped sentences. That degrades provenance display, not the verdict, and it is
testable in one run. Do not change `split_sentences` itself for this fix: it is shared by nine endpoints.

### 6.2 Fix for class v: a dangling fence is a CLOSE, not an OPEN

```rust
// trm_uefi_kernel/src/text_reading.rs:275-277 — current
    if let Some(bs) = open {
        out.push((bs, text.len()));
    }
```

```rust
// trm_uefi_kernel/src/text_reading.rs:275-277 — proposed
    if let Some(bs) = open {
        // A chunk that begins inside a fenced block carries the CLOSING fence and no opener. Treating it as an
        // opener hides every prose line after it. Only a fence at the very start of the text can be a real
        // unclosed block, and only that case may swallow the remainder.
        let le = text[bs..].find('\n').map(|i| bs + i + 1).unwrap_or(text.len());
        if bs == 0 { out.push((bs, text.len())); } else { out.push((bs, le)); }
    }
```

What it would break: a mid-document fence that is genuinely never closed would have its remainder scored as
prose instead of dropped. That is the intended trade — today the platform silently discards prose it cannot
see, and item 2 is what that looks like. The narrower alternative, if the reviewer wants the change confined to
claim verification, is to strip a line that is exactly ``` before splitting inside
`trm_uefi_kernel/host_council_server/src/reading_routes.rs:337`; the chunker-side fix (never emit a chunk that
starts inside a fence, `tools/build_council_index.py:196-219`) needs a rebuild and is out of scope this round.

Blast radius of the shared version is wide: `split_sentences` is called from the routes behind 582
(`trm_uefi_kernel/host_council_server/src/reading_routes.rs:183`), 584 (`…:102`), 585 (`…:338`), 587
(`…:371`), 589 (`…:450`), 590 (`…:593`), 591 and 595 (`trm_uefi_kernel/host_council_server/src/kv_routes.rs:72`)
and 592 (`…:192`).

### 6.3 Fix for class ii: give `/reading/claim` the lexical arm

```rust
// trm_uefi_kernel/host_council_server/src/reading_routes.rs:332 — current
    let hits = evidence_index::search(text, k);
```

```rust
// trm_uefi_kernel/host_council_server/src/reading_routes.rs:332 — proposed
    // Same two arms as /kv/factcheck: cosine for "about the same thing", content-word overlap for "says this".
    // A claim that quotes one sentence of a 349-character chunk ranked 227/3253 by cosine alone.
    let mut hits = evidence_index::search(text, k);
    for h in evidence_index::search_lexical(text, k) {
        if !hits.iter().any(|e| e.source == h.source && e.text == h.text) { hits.push(h); }
    }
```

What it would break: `evidence_considered` grows, so the per-unit conflict scan grows with it, and more rival
units raise the chance of a spurious REFUTED — the failure 4cc3084 fixed. The verbatim rule at
`trm_uefi_kernel/src/claims.rs:288-289` is the guard, and it is exactly the guard that 6.4 would tighten, so
these two should land together or 6.3 first.

### 6.4 Fix for the verbatim test: keep one-digit numbers in it

```rust
// trm_uefi_kernel/src/claims.rs:184-189 — add beside contains_contiguous
/// Tokens for the VERBATIM test only. `content_tokens` drops every 1-character token, which silently deletes
/// single-digit numbers: "majority 9" and "majority 2" then compare as identical, and a flipped digit is
/// excused as a verbatim quote at claims.rs:288.
fn verbatim_tokens(text: &str) -> Vec<String> {
    normalise(text)
        .split(|c: char| !c.is_alphanumeric() && c != '.' && c != '%' && c != '-')
        .filter(|t| (t.len() > 1 || t.chars().all(|c| c.is_ascii_digit())) && !STOP.contains(t))
        .map(|t| t.to_string())
        .collect()
}
```

```rust
// trm_uefi_kernel/src/claims.rs:219 — current
    let claim_full = content_tokens(&claim.text);
```

```rust
// trm_uefi_kernel/src/claims.rs:219 — proposed
    let claim_full = verbatim_tokens(&claim.text);
```

```rust
// trm_uefi_kernel/src/claims.rs:288 — current
    let best_is_verbatim = contains_contiguous(&content_tokens(&evidence[best_i]), &claim_full);
```

```rust
// trm_uefi_kernel/src/claims.rs:288 — proposed
    let best_is_verbatim = contains_contiguous(&verbatim_tokens(&evidence[best_i]), &claim_full);
```

What it would break: the escape hatch narrows, so a verbatim-true sentence whose best rival quotes a different
single digit can be REFUTED again. That is the honest cost of closing it, and it is measurable on the 66-item
set the 4cc3084 note used (`data/kv_factcheck_wide.json`): the claim there is that 10 of 66 were REFUTED, and
this change must not push that number back up. Re-run `tools/kv_factcheck_wide.py` before landing.

## 7. Blast radius across the other harnesses

`tools/run_571_600.sh` runs 27 harnesses. The ones that touch a changed code path:

| fix | harnesses in tools/run_571_600.sh | tools outside the runner |
|---|---|---|
| 6.1 joined units | reading_claim_verify | tools/e2e_platform_test.py, tools/pt_fuzz.py |
| 6.2 fence state | reading_claim_verify, reading_evidence_verify, reading_qa_verify, reading_scientific_verify, reading_synthesis_verify, reading_contradiction_verify, kv_factcheck_verify, kv_consistency_verify, kv_uncertainty_verify | tools/e2e_platform_test.py |
| 6.3 lexical arm | reading_claim_verify | tools/e2e_platform_test.py, tools/pt_fuzz.py |
| 6.4 verbatim tokens | reading_claim_verify, kv_factcheck_verify, kv_uncertainty_verify, reading_contradiction_verify | tools/kv_factcheck_wide.py |

Two specific risks, both in files that are not the one being diagnosed. `tools/kv_uncertainty_verify.py:52`
requires `verdict == "SUPPORTED"` and `p_support > 0.5` on the first corpus sentence it samples; 6.4 could flip
that verdict to REFUTED if that sentence carries a rival unit with a different single digit.
`tools/kv_factcheck_wide.py:283-300` is the calibration harness whose accuracy and Brier `trm_uefi_kernel/src/claims.rs:204`
quotes, so 6.4 invalidates the quoted figures until it is re-run. Neither should be adjusted to fit; both should
be recorded with before/after numbers in `data/kv_factcheck_wide.json`.

## 8. What this diagnosis does not do

It does not move the 0.60 bar (`trm_uefi_kernel/src/claims.rs:175`) and does not widen k. Either would raise the
10/15 without fixing anything: item 13 fails at 0.538 on a fragment that is genuinely not the sentence, and item
11 fails at rank 227, so a larger k would only add unrelated prose to the evidence set. The deliverable is the
mechanism, and the mechanism is that the sequence `/reading/claim` scores is not the sequence the corpus
contains.

## 9. Reproduction

Sampling, endpoint calls, cosine ranks and unit coverage are all recorded in
`data/reading_recall_diagnosis.json`. The endpoint calls authenticate with the council token file that every
harness in `tools/run_571_600.sh` reads; the index is read from `data/council_evidence_index_v15.json`. The
embedder at `http://127.0.0.1:8593/embeddings` reproduces the server's own cosines to four decimals, checked
against the scores `POST /reading/qa` returns — the comparison is in `data/reading_recall_diagnosis.json`.

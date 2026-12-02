//! TRM Swarm OS — claim extraction, verification and contradiction detection (no_std, alloc).
//! Tasks 585, 587, 589, enacted together (12/2, 12/2, 13/1).
//!
//! # What this is, precisely
//!
//! A **bag-of-content-words model with numeric and polarity comparison**. It is not syntactic parsing: there is
//! no dependency structure, no coreference, and no semantics beyond "the same words in the same order of
//! importance, with equal or different numbers". That limit is stated here because a claim checker that
//! overstates its reading is worse than none: it would mark a claim SUPPORTED on lexical overlap alone and the
//! reader would never know.
//!
//! # The three verdicts, and why UNKNOWN is first-class
//!
//! `SUPPORTED`, `REFUTED`, `UNKNOWN`. A two-way checker must guess when the corpus is silent; that guess is the
//! most damaging thing it can do, because "no evidence" and "counter-evidence" look identical to the reader.
//! UNKNOWN is returned when nothing in the evidence set is about the same thing, and the harness scores
//! abstention rather than penalising it.
//!
//! # Numeric disagreement is the strongest signal available
//!
//! When a claim and a sentence talk about the same thing but carry different numbers, that is a REFUTATION with
//! a concrete reason (`2,403` against `558`), not a matter of degree. Everything else — polarity, hedging — is
//! weaker and is reported as such.

extern crate alloc;

use alloc::format;
use alloc::string::{String, ToString};
use alloc::vec::Vec;
use crate::text_reading::{normalise, quantities};

const STOP: [&str; 30] = [
    "the", "a", "an", "of", "and", "or", "in", "on", "for", "to", "is", "are", "was", "were", "be", "been",
    "that", "this", "these", "those", "it", "its", "as", "at", "by", "with", "from", "than", "then", "but",
];

/// The tokenizer `coverage` scores with. Public so retrieval can use the same notion of "content word" as the
/// verdict: a lexical recall arm built on a different tokenizer would find sentences the scorer then scores as 0.
pub fn content_tokens(text: &str) -> Vec<String> {
    normalise(text)
        .split(|c: char| !c.is_alphanumeric() && c != '.' && c != '%' && c != '-')
        .filter(|t| t.len() > 1 && !STOP.contains(t))
        .map(|t| t.to_string())
        .collect()
}

/// Overlap between two token sets: |intersection| / |claim tokens|. Asymmetric on purpose — a long evidence
/// sentence covering a short claim should still count as being about the claim.
/// Tokens with pure numbers removed. Numbers are compared separately: leaving them in the overlap inflates
/// coverage and makes two sentences about different quantities look like the same statement.
fn content_tokens_without_numbers(text: &str) -> Vec<String> {
    content_tokens(text)
        .into_iter()
        .filter(|t| !t.chars().all(|c| c.is_ascii_digit() || c == '.' || c == ','))
        .collect()
}

fn coverage(claim: &[String], evidence: &[String]) -> f64 {
    if claim.is_empty() {
        return 0.0;
    }
    let hit = claim.iter().filter(|t| evidence.contains(t)).count();
    hit as f64 / claim.len() as f64
}

fn is_negated(text: &str) -> bool {
    let n = normalise(text);
    ["not ", "no ", "never ", "none", "cannot", "without", "n't"]
        .iter()
        .any(|m| n.contains(m))
}

/// Markers that can qualify a NUMBER or make a sentence tentative. Used whole-sentence by [`is_hedged`] (a
/// reporting signal) and positionally by [`number_is_hedged`] (the only place hedging relaxes a numeric check).
const HEDGE_MARKERS: [&str; 10] = [
    "may", "might", "could", "approximately", "about", "roughly", "estimated", "up to", "at most", "at least",
];

/// Rough hedging detection over the whole sentence. This is a REPORTING signal ("this sentence is tentative");
/// it must not switch numeric comparison off, because a hedge word elsewhere in the sentence says nothing about a
/// specific figure (see [`number_is_hedged`]).
fn is_hedged(text: &str) -> bool {
    let n = normalise(text);
    HEDGE_MARKERS.iter().any(|m| n.contains(m))
}

/// Does a hedge marker govern the quantity starting at byte `start`?
///
/// Scoped the way task 537 scopes its cues (trm_uefi_kernel/src/information_extraction.rs:290-297): the marker
/// must sit in the SAME CLAUSE as the number and reach it without an intervening content word (a determiner is
/// allowed, so "up to the 4,440" still attaches). That separates a hedge on the figure ("about 581 chunks") from
/// a hedge that merely shares the sentence ("GitHub warned about ... 18 bytes", "up to the 4,440-4,625 limit"
/// beside a different clock figure).
///
/// Measured 2026-12-03 (data/kv_factcheck_wide.json, items 63 and 89): a sentence-wide hedge test let a mutated
/// figure through as SUPPORTED at p=0.332 because "about"/"up to" appeared anywhere in the claim sentence.
fn number_is_hedged(text: &str, start: usize) -> bool {
    if start == 0 || start > text.len() {
        return false;
    }
    let head = &text[..start];
    // same clause: cut at the last boundary punctuation, and at a line break
    let clause = head
        .rfind(|c: char| matches!(c, ',' | ';' | ':' | '.' | '!' | '?' | '|' | '(' | ')' | '\n' | '"'))
        .map(|p| p + 1)
        .unwrap_or(0);
    let mut tail = normalise(&head[clause..]);
    for det in [&" the"[..], " a", " an"] {
        if let Some(stripped) = tail.strip_suffix(det) {
            tail = stripped.to_string();
            break;
        }
    }
    HEDGE_MARKERS.iter().any(|m| tail == *m || tail.ends_with(&format!(" {m}")))
}

/// A structured claim extracted from one sentence.
#[derive(Debug, Clone)]
pub struct Claim {
    pub text: String,
    pub tokens: Vec<String>,
    /// (value, unit) pairs, in order of appearance.
    pub numbers: Vec<(f64, String)>,
    pub negated: bool,
    pub hedged: bool,
    /// The quantity text exactly as written, so a report can quote it rather than a re-formatted float.
    pub numbers_literal: Vec<String>,
}

/// Task 587 — extract a claim from a sentence. Returns `None` when the sentence carries no content words.
pub fn extract(sentence: &str) -> Option<Claim> {
    let tokens = content_tokens(sentence);
    if tokens.is_empty() {
        return None;
    }
    let qs = quantities(sentence);
    Some(Claim {
        text: sentence.trim().to_string(),
        tokens,
        numbers: qs.iter().map(|q| (q.value, q.unit.clone())).collect(),
        negated: is_negated(sentence),
        hedged: is_hedged(sentence),
        numbers_literal: qs.iter().map(|q| q.text.clone()).collect(),
    })
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Verdict {
    Supported,
    Refuted,
    Unknown,
}

impl Verdict {
    pub fn as_str(self) -> &'static str {
        match self {
            Verdict::Supported => "SUPPORTED",
            Verdict::Refuted => "REFUTED",
            Verdict::Unknown => "UNKNOWN",
        }
    }
}

/// Outcome of checking one claim against one evidence sentence.
#[derive(Debug, Clone)]
pub struct Check {
    pub verdict: Verdict,
    pub evidence_index: Option<usize>,
    pub reason: String,
    /// How much of the claim the evidence covered, so the reader can see the decision's margin.
    pub coverage: f64,
}

/// Minimum coverage for evidence to count as "about the claim".
pub const MIN_COVERAGE: f64 = 0.60;

/// Tolerance when comparing two coverages computed from the same tokenisation.
const COVERAGE_EPS: f64 = 1e-9;

/// Is `needle` a contiguous run of tokens inside `hay` (numbers included)?
///
/// The verbatim test. A claim whose full token sequence appears, in order and unbroken, inside an evidence unit is
/// that unit's own sentence; it is not a paraphrase being matched by something else.
fn contains_contiguous(hay: &[String], needle: &[String]) -> bool {
    if needle.is_empty() || needle.len() > hay.len() {
        return false;
    }
    hay.windows(needle.len()).any(|w| w == needle)
}

/// Tokens for the VERBATIM test only. `content_tokens` drops every 1-character token, which silently deletes
/// single-digit numbers: "majority 9" and "majority 2" then compare as identical, and a flipped digit is
/// excused as a verbatim quote at the verbatim check below (measured 2026-12-03: task 585 flip case 8).
fn verbatim_tokens(text: &str) -> Vec<String> {
    normalise(text)
        .split(|c: char| !c.is_alphanumeric() && c != '.' && c != '%' && c != '-')
        .filter(|t| (t.len() > 1 || t.chars().all(|c| c.is_ascii_digit())) && !STOP.contains(t))
        .map(|t| t.to_string())
        .collect()
}

/// Task 585 — verify a claim against a set of evidence sentences.
///
/// Order of decision, and each branch says why:
///   1. no evidence covers the claim        -> UNKNOWN  (silence is not refutation)
///   2. numeric disagreement               -> REFUTED  (only from the unit that BEST covers the claim, and only for
///                                                      a number no hedge actually governs)
///   3. polarity disagreement              -> REFUTED  (same best-coverage rule)
///   4. otherwise the best-covering sentence -> SUPPORTED
///
/// # Why the conflicts are ranked and not latched
///
/// A conflict used to be taken from the FIRST evidence unit reaching [`MIN_COVERAGE`], and to return at once. A
/// table row, a wrapped fragment, or a rival restatement elsewhere in the retrieved chunk therefore refuted text
/// that was present verbatim in the index: measured 2026-12-03 (data/kv_factcheck_wide.json) 10 of 66
/// verbatim-true sentences were REFUTED at p=0.92-0.98, and in 9 of them the response's own `evidence` field WAS
/// the claim's sentence. A unit that covers less of the claim may not outvote the unit that covers all of it, so a
/// conflict now decides only when its unit's coverage is at least the best coverage in the set, and never when the
/// best unit contains the claim verbatim.
pub fn verify(claim_text: &str, evidence: &[String]) -> Check {
    let Some(claim) = extract(claim_text) else {
        return Check {
            verdict: Verdict::Unknown,
            evidence_index: None,
            reason: "the claim has no content words to check".to_string(),
            coverage: 0.0,
        };
    };

    let claim_full = verbatim_tokens(&claim.text);
    let claim_tokens = content_tokens_without_numbers(&claim.text);
    // the same quantities `extract` produced, kept with their offsets so hedging can be scoped per number
    let claim_q = quantities(&claim.text);

    let mut best: Option<(usize, f64)> = None;
    let mut numeric_conflict: Option<(usize, f64, String, String)> = None;
    let mut polarity_conflict: Option<(usize, f64)> = None;

    for (i, ev) in evidence.iter().enumerate() {
        let ev_tokens = content_tokens_without_numbers(ev);
        let cov = coverage(&claim_tokens, &ev_tokens);
        if cov < MIN_COVERAGE {
            continue;
        }
        if best.map(|(_, b)| cov > b).unwrap_or(true) {
            best = Some((i, cov));
        }
        let ev_q = quantities(ev);
        // numeric disagreement, when the claim asserts a number and the evidence asserts a different one.
        // EVERY number the claim asserts must appear in the evidence. Accepting any one shared number was the
        // first rule tried, and it let "558 chunks from 191 files" pass as SUPPORTED against evidence saying
        // "2,403 chunks from 191 files" because 191 matched.
        // A number is excused only when a hedge marker governs THAT number ("about 581"), never because the
        // sentence contains a hedge word somewhere else ("GitHub warned about ... 18 bytes").
        if !claim_q.is_empty() && !ev_q.is_empty() {
            let ev_vals: Vec<f64> = ev_q.iter().map(|q| q.value).collect();
            let missing: Option<(&String, f64)> = claim_q
                .iter()
                .zip(claim.numbers_literal.iter())
                .find(|(q, _)| {
                    !number_is_hedged(&claim.text, q.start)
                        && !ev_vals.iter().any(|e| (q.value - e).abs() < 1e-9)
                })
                .map(|(q, lit)| (lit, q.value));
            if let Some((lit, _)) = missing {
                // keep the conflict with the STRONGEST coverage: the first one seen is not the best witness
                if numeric_conflict.as_ref().map(|(_, c, _, _)| cov > *c + COVERAGE_EPS).unwrap_or(true) {
                    let ev_lit = ev_q
                        .iter()
                        .map(|q| q.text.clone())
                        .collect::<Vec<_>>()
                        .join(", ");
                    numeric_conflict = Some((i, cov, lit.clone(), ev_lit));
                }
            }
        }
        // polarity disagreement on the same subject
        if claim.negated != is_negated(ev)
            && polarity_conflict.map(|(_, c)| cov > c + COVERAGE_EPS).unwrap_or(true)
        {
            polarity_conflict = Some((i, cov));
        }
    }

    if best.is_none() {
        return Check {
            verdict: Verdict::Unknown,
            evidence_index: None,
            reason: format!(
                "no evidence sentence covered the claim above {:.0}% — silence is not refutation",
                MIN_COVERAGE * 100.0
            ),
            coverage: 0.0,
        };
    }

    let (best_i, best_cov) = best.expect("checked non-empty");
    // The claim's own sentence, present in the index, is evidence FOR it. Nothing else in the chunk may refute it.
    let best_is_verbatim = contains_contiguous(&verbatim_tokens(&evidence[best_i]), &claim_full);
    let conflict_decides = |cov: f64| !best_is_verbatim && cov + COVERAGE_EPS >= best_cov;
    let mut discounted: Option<f64> = None;

    if let Some((i, cov, claim_lit, ev_lit)) = numeric_conflict {
        if conflict_decides(cov) {
            return Check {
                verdict: Verdict::Refuted,
                evidence_index: Some(i),
                reason: format!("numeric disagreement: claim says {claim_lit}, evidence says {ev_lit}"),
                coverage: cov,
            };
        }
        discounted = Some(cov);
    }
    if let Some((i, cov)) = polarity_conflict {
        if conflict_decides(cov) {
            return Check {
                verdict: Verdict::Refuted,
                evidence_index: Some(i),
                reason: "polarity disagreement: one is negated and the other is not".to_string(),
                coverage: cov,
            };
        }
        discounted = Some(cov);
    }
    let mut reason = format!(
        "evidence covers {:.0}% of the claim's content words with no numeric or polarity conflict",
        best_cov * 100.0
    );
    if let Some(cov) = discounted {
        if cov + COVERAGE_EPS >= best_cov {
            // only reachable when the cited unit is the claim verbatim: no lower unit could tie it otherwise
            reason.push_str(
                "; a rival unit covering the same words disagreed on a figure, but the cited unit contains the claim verbatim so it is not a refutation",
            );
        } else {
            reason.push_str(&format!(
                "; a rival unit at {:.0}% coverage disagreed and was not allowed to decide, because it covers less of the claim than the {:.0}% unit cited",
                cov * 100.0,
                best_cov * 100.0
            ));
        }
    }
    Check {
        verdict: Verdict::Supported,
        evidence_index: Some(best_i),
        reason,
        coverage: best_cov,
    }
}

/// Kind of contradiction found between two sentences.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ConflictKind {
    Numeric,
    Polarity,
}

impl ConflictKind {
    pub fn as_str(self) -> &'static str {
        match self {
            ConflictKind::Numeric => "NUMERIC",
            ConflictKind::Polarity => "POLARITY",
        }
    }
}

#[derive(Debug, Clone)]
pub struct Contradiction {
    pub kind: ConflictKind,
    pub coverage: f64,
    pub detail: String,
}

/// Task 589 — do two sentences contradict each other?
///
/// Requires that they be **about the same thing** (coverage both ways above [`MIN_COVERAGE`]) before any conflict
/// is claimed. Two sentences that merely differ are not a contradiction, and reporting them as one is how a
/// contradiction detector produces noise that a reviewer learns to ignore.
pub fn contradicts(a: &str, b: &str) -> Option<Contradiction> {
    let ta = content_tokens_without_numbers(a);
    let tb = content_tokens_without_numbers(b);
    if ta.is_empty() || tb.is_empty() {
        return None;
    }
    let cov_ab = coverage(&ta, &tb);
    let cov_ba = coverage(&tb, &ta);
    if cov_ab.min(cov_ba) < MIN_COVERAGE {
        return None;
    }

    let qa = quantities(a);
    let qb = quantities(b);
    if !qa.is_empty() && !qb.is_empty() {
        // compare the PRIMARY quantity: sentences carry several numbers, and demanding that all of them match
        // would make any two sentences about the same table a contradiction.
        let primary_a = qa[0].value;
        let primary_b = qb[0].value;
        let same = (primary_a - primary_b).abs() < 1e-9;
        if !same && !is_hedged(a) && !is_hedged(b) {
            return Some(Contradiction {
                kind: ConflictKind::Numeric,
                coverage: cov_ab.min(cov_ba),
                detail: format!(
                    "same subject, different numbers: {} vs {}",
                    qa.first().map(|q| q.text.clone()).unwrap_or_default(),
                    qb.first().map(|q| q.text.clone()).unwrap_or_default()
                ),
            });
        }
    }

    if is_negated(a) != is_negated(b) {
        return Some(Contradiction {
            kind: ConflictKind::Polarity,
            coverage: cov_ab.min(cov_ba),
            detail: "same subject, opposite polarity".to_string(),
        });
    }
    None
}

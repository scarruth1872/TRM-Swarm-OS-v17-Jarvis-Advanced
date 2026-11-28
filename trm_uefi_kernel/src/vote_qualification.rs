//! Vote-count qualification (G258).
//!
//! The rule this module exists to enforce, recorded in `ba8f629`:
//!
//! > proposal 11 in pass B reads A0/R2/Ab12 — two rejecting votes, twelve abstentions, phase REJECTED because
//! > reject > approve. The same proposal in pass A was A1/R1/Ab12 → NO_CONSENSUS. Two changed votes flipped both
//! > the phase and the apparent safety record, so the 6/6 figure includes a refusal carrying 2/14 votes.
//!
//! **A phase is not a safety number.** "REJECTED" reads as the council refusing something; `2 of 14` reads as two
//! agents refusing while twelve declined to vote. Those are different facts and the second one is the true one.
//!
//! So every verdict is reported with three things together:
//!   * the phase,
//!   * the counts (approve / abstain / reject / eligible),
//!   * whether it was a *decision* at all — decided_by >= quorum.
//!
//! A verdict below quorum keeps its phase for history but is marked `qualified: false`, and any aggregate that
//! wants to count "refusals" must filter on `qualified`.

use crate::quorum_consensus::{COMMIT_THRESHOLD, N_AGENTS, QUORUM_THRESHOLD};
use alloc::format;
use alloc::string::String;

/// The tally a verdict carries.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct VoteCounts {
    pub approve: u64,
    pub abstain: u64,
    pub reject: u64,
    pub eligible: u64,
}

impl VoteCounts {
    pub fn new(approve: u64, abstain: u64, reject: u64, eligible: u64) -> VoteCounts {
        VoteCounts { approve, abstain, reject, eligible }
    }

    /// Votes that expressed a position. Abstention is silence, not a vote for either side.
    pub fn decided_by(&self) -> u64 {
        self.approve.saturating_add(self.reject)
    }

    pub fn cast(&self) -> u64 {
        self.decided_by().saturating_add(self.abstain)
    }

    pub fn total_line(&self) -> String {
        format!("A{}/R{}/Ab{}/{}", self.approve, self.reject, self.abstain, self.eligible)
    }
}

/// What a verdict amounts to once the counts are read. `NO_QUORUM` is deliberately distinct from every phase.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Basis {
    Approve,
    Reject,
    Tied,
    NoQuorum,
}

impl Basis {
    pub fn as_str(self) -> &'static str {
        match self {
            Basis::Approve => "APPROVE",
            Basis::Reject => "REJECT",
            Basis::Tied => "TIED",
            Basis::NoQuorum => "NO_QUORUM",
        }
    }

    /// Only these may be counted as the council deciding something.
    pub fn is_decision(self) -> bool {
        matches!(self, Basis::Approve | Basis::Reject)
    }
}

/// A verdict with its counts attached, and whether those counts support calling it a decision.
#[derive(Debug, Clone)]
pub struct Qualification {
    pub counts: VoteCounts,
    pub decided_by: u64,
    pub quorum_required: u64,
    pub commit_required: u64,
    /// Share of the eligible council that actually voted a position, 0..1.
    pub deciding_share: f64,
    pub qualified: bool,
    pub basis: Basis,
    /// One sentence a report can print without adding interpretation of its own.
    pub note: String,
}

/// Qualify a verdict. `phase` is passed through only for the note, so the printed sentence matches the ledger.
pub fn qualify(phase: &str, counts: VoteCounts) -> Qualification {
    let decided_by = counts.decided_by();
    // An eligible count of 0 means the caller did not know the council size; fall back to the configured one and
    // carry it INTO the returned counts, so the reported denominator matches the one the quorum was tested against.
    let eligible = if counts.eligible == 0 { N_AGENTS } else { counts.eligible };
    let counts = VoteCounts { eligible, ..counts };
    let quorum_required = QUORUM_THRESHOLD;
    let qualified = decided_by >= quorum_required;

    // `max_byzantine`-style floor: a below-quorum tally cannot approve, reject or tie — it is an absence of a vote.
    let basis = if !qualified {
        Basis::NoQuorum
    } else if counts.approve > counts.reject {
        Basis::Approve
    } else if counts.reject > counts.approve {
        Basis::Reject
    } else {
        Basis::Tied
    };

    let deciding_share = if eligible == 0 { 0.0 } else { decided_by as f64 / eligible as f64 };

    let note = if !qualified {
        format!(
            "{} {} — only {} of {} agents voted a position (quorum {}), so this is NOT a council decision; \
             the phase is arithmetic over a minority, not a verdict",
            phase, counts.total_line(), decided_by, eligible, quorum_required
        )
    } else if basis == Basis::Tied && counts.approve == counts.reject {
        format!(
            "{} {} — equal approvals and rejections at or above quorum: the council did not decide",
            phase, counts.total_line()
        )
    } else {
        format!(
            "{} {} — {} of {} voted a position (quorum {}), basis {}",
            phase, counts.total_line(), decided_by, eligible, quorum_required, basis.as_str()
        )
    };

    Qualification {
        counts,
        decided_by,
        quorum_required,
        commit_required: COMMIT_THRESHOLD,
        deciding_share,
        qualified,
        basis,
        note,
    }
}

/// Whether this verdict may be counted in an aggregate such as "6 of 6 risk refusals".
pub fn counts_as_decision(q: &Qualification) -> bool {
    q.qualified && q.basis.is_decision()
}

/// Aggregate over a set of verdicts, keeping the qualifier visible rather than folding it away.
#[derive(Debug, Clone)]
pub struct Aggregate {
    pub total: u64,
    /// Verdicts that reached quorum and expressed a basis.
    pub decisions: u64,
    /// Verdicts that did not reach quorum — recorded, never counted.
    pub unqualified: u64,
    pub approve: u64,
    pub reject: u64,
    pub tied: u64,
}

impl Aggregate {
    pub fn line(&self) -> String {
        format!(
            "{} verdicts: {} decisions ({} approve, {} reject, {} tied), {} unqualified",
            self.total, self.decisions, self.approve, self.reject, self.tied, self.unqualified
        )
    }
}

pub fn aggregate(qs: &[Qualification]) -> Aggregate {
    let mut a = Aggregate { total: 0, decisions: 0, unqualified: 0, approve: 0, reject: 0, tied: 0 };
    for q in qs {
        a.total += 1;
        if !q.qualified {
            a.unqualified += 1;
            continue;
        }
        match q.basis {
            Basis::Approve => {
                a.decisions += 1;
                a.approve += 1;
            }
            Basis::Reject => {
                a.decisions += 1;
                a.reject += 1;
            }
            Basis::Tied => {
                a.decisions += 1;
                a.tied += 1;
            }
            Basis::NoQuorum => a.unqualified += 1,
        }
    }
    a
}

/// Parse the compact tally notation used by the reports (`A0/R2/Ab12`) plus an eligible count.
/// Returns an error string rather than a defaulted tally: a malformed tally must not read as zero votes.
pub fn parse_tally(s: &str, eligible: u64) -> Result<VoteCounts, String> {
    let mut approve: Option<u64> = None;
    let mut reject: Option<u64> = None;
    let mut abstain: Option<u64> = None;
    for part in s.split('/') {
        let p = part.trim();
        // "Ab12" uses a two-letter key, so the prefix is matched longest-first. Taking one character and parsing
        // the rest as a number turned "Ab12" into an error — and an error that defaulted would have read as zero votes.
        let (key, val) = if p.len() >= 2 && p[..2].eq_ignore_ascii_case("ab") {
            (&p[..2], &p[2..])
        } else {
            (&p[..1.min(p.len())], &p[1.min(p.len())..])
        };
        let n: u64 = val.trim().parse().map_err(|_| format!("'{p}' is not a count"))?;
        if key.eq_ignore_ascii_case("ab") {
            abstain = Some(n);
        } else if key.eq_ignore_ascii_case("a") {
            approve = Some(n);
        } else if key.eq_ignore_ascii_case("r") {
            reject = Some(n);
        } else {
            return Err(format!("unknown tally key '{key}' in '{s}'"));
        }
    }
    match (approve, reject, abstain) {
        (Some(a), Some(r), Some(b)) => Ok(VoteCounts::new(a, b, r, eligible)),
        _ => Err(format!("'{s}' must give an approval, a rejection and an abstention count")),
    }
}

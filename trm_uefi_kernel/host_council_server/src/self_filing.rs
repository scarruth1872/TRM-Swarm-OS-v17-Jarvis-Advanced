//! Self-filing loop: a measured finding becomes a filed motion, with the measurement as its basis and the part it does
//! NOT settle as its boundary.
//!
//! Why this exists, measured: this desktop had a mind with no hands. `/platform/cadence` had run 17,086,668 real jobs
//! (mean 54-1,552 us each, 0 errors) and `/evolution/proposals` held 1,660 proposals, and `/kanban/board` was empty -
//! nothing anywhere turned a finding into work. Meanwhile the fabric's own monitor produced exactly the findings that
//! need a decision (`answer_lost`, `node_degraded`, `broader_than_declared`) and stopped at a line in a JSONL file.
//!
//! Two rules keep this honest:
//!
//! * **The finding is the motion's basis, not its summary.** Every filed motion carries the event that produced it,
//!   including the node it names and the measurement it came from, so the claim can be re-checked.
//! * **Every motion carries a boundary.** The part that cannot be settled from here (another machine's supervisor, a
//!   cause only visible on that host) is written down at filing time, and `motion_ledger::seal` refuses to seal a motion
//!   whose boundary is still open. That is the termination policy: a task does not close by being worked on, it closes
//!   by its stated gap being resolved.

use crate::fabric_dispatch;
use crate::motion_ledger;
use serde_json::{json, Value};

/// A flood of motions is as useless as none: the loop files at most this many per tick and dedupes the rest by topic.
const MAX_PER_TICK: usize = 5;
const TICKS_REL: &str = "data/self_filing_ticks.jsonl";

fn s_of(v: &Value, k: &str) -> String {
    v.get(k).and_then(|x| x.as_str()).unwrap_or("").to_string()
}

/// Findings derived from what the platform already measured, with no network of its own. Takes the drift state and the
/// scorecard as arguments so the derivation is testable on synthetic measurements and costs nothing at tick time.
pub fn findings_from(drift: &Value, sc: Option<&Value>, me: &str) -> Vec<Value> {
    let me = me.to_string();
    let mut out: Vec<Value> = Vec::new();

    if let Some(changes) = drift.get("changes_recent").and_then(|c| c.as_array()) {
        for c in changes {
            let kind = s_of(c, "kind");
            match kind.as_str() {
                "answer_lost" => {
                    let (cap, node) = (s_of(c, "capability"), s_of(c, "node"));
                    out.push(json!({
                        "signature": format!("answer_lost|{cap}|{node}"),
                        "topic": format!("Restore {cap} on {node}: the fabric scorecard recorded it ANSWERED earlier and not on the latest run"),
                        "category": "Federation",
                        "basis": format!("measured by the drift watch on {me}; the event is {c}"),
                        "boundary": format!("bringing {node} back depends on that node's own supervisor and its bound port, which this desktop cannot force; the loop can report and route, not repair another machine"),
                    }));
                }
                "node_degraded" => {
                    let node = s_of(c, "node");
                    out.push(json!({
                        "signature": format!("node_degraded|{node}"),
                        "topic": format!("Investigate {node}: its unreachable-check count rose on the fabric scorecard"),
                        "category": "Federation",
                        "basis": format!("measured by the drift watch on {me}; the event is {c}"),
                        "boundary": format!("whether {node} is down, restarting or refusing is not visible from this node - the cause has to be read on that host's own supervisor log"),
                    }));
                }
                "broader_than_declared" => {
                    let cap = s_of(c, "capability");
                    out.push(json!({
                        "signature": format!("broader_than_declared|{cap}"),
                        "topic": format!("Declare every node that answers {cap}: the scorecard measured an answerer the capability table does not credit"),
                        "category": "Federation",
                        "basis": format!("measured by the drift watch on {me}; the event is {c}"),
                        "boundary": "correcting the table needs the answering node's own basis string, not an assumption that its answer means the same thing as this node's",
                    }));
                }
                "disagreements_rose" => {
                    out.push(json!({
                        "signature": "disagreements_rose".to_string(),
                        "topic": "Resolve the capability disagreements the fabric scorecard measured: a declared candidate stopped answering".to_string(),
                        "category": "Federation",
                        "basis": format!("measured by the drift watch on {me}; the event is {c}"),
                        "boundary": "a disagreement can mean the node is down or that the capability was never there; only a call to that node tells the two apart",
                    }));
                }
                _ => {}
            }
        }
    }

    // Current state, independent of change history: a gap that predates the watch still needs a motion.
    let Some(sc) = sc else { return out };
    let disagreements = sc.get("disagreements").and_then(|v| v.as_u64()).unwrap_or(0);
    if disagreements > 0 {
        out.push(json!({
            "signature": "scorecard_disagreements".to_string(),
            "topic": format!("Resolve {disagreements} capability disagreements on the fabric scorecard"),
            "category": "Federation",
            "basis": format!("measured by /fabric/scorecard on {me}: {disagreements} of {} declared candidate checks did not answer", sc.get("checks").and_then(|v| v.as_u64()).unwrap_or(0)),
            "boundary": "the scorecard measures answers, not causes; naming the cause needs each node's own log",
        }));
    }
    if let Some(b) = sc.get("broader_than_declared").and_then(|v| v.as_array()) {
        if !b.is_empty() {
            let names: Vec<String> = b.iter().filter_map(|x| x.as_str().map(|s| s.to_string())).collect();
            out.push(json!({
                "signature": format!("broader|{}", names.join(",")),
                "topic": format!("Update the capability table for rows the scorecard measured broader than declared: {}", names.join(", ")),
                "category": "Federation",
                "basis": format!("measured by /fabric/scorecard on {me}: broader_than_declared = {names:?}"),
                "boundary": "each added candidate must cite its own node's basis string; an added candidate asserted from this node's measurement is a guess",
            }));
        }
    }
    out
}

/// What the platform measured, as motions it should file. Reads only the drift state and the CACHED scorecard, so a
/// finding never costs cross-node calls and an unmeasured fabric never produces invented findings.
pub fn findings() -> Vec<Value> {
    let drift = fabric_dispatch::drift();
    let sc = fabric_dispatch::scorecard_cached();
    findings_from(&drift, sc.as_ref(), &fabric_dispatch::self_id())
}

fn ticks_path() -> std::path::PathBuf {
    std::path::PathBuf::from(format!("{}/../../{TICKS_REL}", env!("CARGO_MANIFEST_DIR")))
}

fn record_tick(row: &Value) {
    use std::io::Write as _;
    let path = ticks_path();
    if let Some(dir) = path.parent() {
        let _ = std::fs::create_dir_all(dir);
    }
    if let Ok(mut f) = std::fs::OpenOptions::new().create(true).append(true).open(&path) {
        let _ = f.write_all(format!("{row}\n").as_bytes());
    }
}

/// One loop iteration: derive findings, file the ones not already filed, and report both. `explicit` lets an operator or
/// a test file a single motion by hand through the same path, which is how the termination policy gets exercised
/// without waiting for a real outage.
pub fn tick(explicit: Option<&Value>) -> Value {
    let me = fabric_dispatch::self_id();
    let mut candidates: Vec<Value> = Vec::new();
    if let Some(v) = explicit {
        let topic = s_of(v, "topic");
        if !topic.is_empty() {
            candidates.push(json!({
                "signature": format!("explicit|{topic}"),
                "topic": topic,
                "category": v.get("category").and_then(|c| c.as_str()).unwrap_or("Operator"),
                "basis": v.get("basis").and_then(|c| c.as_str()).unwrap_or("filed explicitly through POST /autonomy/tick"),
                "boundary": v.get("boundary").and_then(|c| c.as_str()).unwrap_or(""),
            }));
        }
    }
    let derived = findings();
    let n_findings = derived.len();
    candidates.extend(derived);

    let mut filed: Vec<Value> = Vec::new();
    let mut deduped: Vec<Value> = Vec::new();
    let mut errors: Vec<Value> = Vec::new();
    for c in candidates.into_iter().take(MAX_PER_TICK) {
        let topic = s_of(&c, "topic");
        if let Some(existing) = motion_ledger::existing_by_topic(&topic) {
            deduped.push(json!({"topic": topic, "already_filed_as": existing}));
            continue;
        }
        match motion_ledger::file(&topic, &s_of(&c, "category"), &s_of(&c, "basis"), &s_of(&c, "boundary"), &format!("SelfFiling@{me}")) {
            Ok(id) => filed.push(json!({"id": id, "topic": topic, "signature": s_of(&c, "signature")})),
            Err(e) => errors.push(json!({"topic": topic, "error": e})),
        }
    }

    let row = json!({
        "at": motion_ledger::now(),
        "by": format!("self_filing@{me}"),
        "findings": n_findings,
        "filed": filed,
        "deduped": deduped.len(),
        "errors": errors,
    });
    record_tick(&row);

    json!({
        "status": "ok",
        "by": format!("self_filing@{me}"),
        "findings": n_findings,
        "filed": filed,
        "deduped": deduped,
        "errors": errors,
        "durable_ledger": motion_ledger::LEDGER_REL,
        "max_per_tick": MAX_PER_TICK,
        "basis": "each motion carries the event that produced it and the boundary it does not settle; sealing one with an \
                  open boundary is refused by the store",
        "ticks_recorded_in": TICKS_REL,
    })
}

/// `GET /autonomy/status` - is the loop alive, what has it filed, and what would it file right now?
pub fn status() -> Value {
    let me = fabric_dispatch::self_id();
    let ticks: Vec<Value> = std::fs::read_to_string(ticks_path())
        .map(|raw| raw.lines().filter(|l| !l.trim().is_empty()).filter_map(|l| serde_json::from_str::<Value>(l).ok()).collect())
        .unwrap_or_default();
    let last = ticks.last().cloned().unwrap_or(Value::Null);
    let filed_total: u64 = ticks
        .iter()
        .map(|t| t.get("filed").and_then(|f| f.as_array()).map(|a| a.len() as u64).unwrap_or(0))
        .sum();
    let open = motion_ledger::open_motion_count();
    let now_findings = findings();
    json!({
        "status": "AWAKE",
        "by": format!("self_filing@{me}"),
        "ticks_recorded": ticks.len(),
        "motions_filed_total": filed_total,
        "last_tick": if last.is_null() { Value::Null } else { last.get("at").cloned().unwrap_or(Value::Null) },
        "last": last,
        "open_motions": open,
        "findings_now": now_findings.len(),
        "would_file": now_findings.iter().map(|f| json!({"topic": f["topic"], "signature": f["signature"]})).collect::<Vec<_>>(),
        "durable_ledger": motion_ledger::LEDGER_REL,
        "ticks_file": TICKS_REL,
        "basis": "findings are derived from the drift watch and the cached scorecard, so asking costs no cross-node calls; \
                  a filing is deduped by topic against the durable ledger, so the loop cannot file the same claim twice",
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn drift_with_lost_answer() -> Value {
        serde_json::json!({
            "watching": true,
            "changes_recent": [{"kind": "answer_lost", "capability": "k3.retrieve", "node": "NODE-004"}],
        })
    }

    #[test]
    fn a_lost_answer_becomes_one_motion_naming_the_node() {
        let f = findings_from(&drift_with_lost_answer(), None, "NODE-001");
        assert_eq!(f.len(), 1, "one event must be one motion, not one per capability row: {f:?}");
        let topic = s_of(&f[0], "topic");
        assert!(topic.contains("k3.retrieve") && topic.contains("NODE-004"), "topic must name what and where: {topic}");
        assert!(s_of(&f[0], "basis").contains("drift watch on NODE-001"));
    }

    #[test]
    fn an_unchanged_fabric_files_nothing() {
        let quiet = serde_json::json!({"watching": true, "changes_recent": []});
        assert!(findings_from(&quiet, None, "NODE-001").is_empty());
    }

    #[test]
    fn every_finding_carries_a_basis_and_a_boundary() {
        // The two fields that make a motion honest. A finding without a basis is an opinion; without a boundary it can
        // never be refused a seal, which defeats the termination policy.
        let sc = serde_json::json!({"checks": 32, "disagreements": 2, "broader_than_declared": ["council.status"]});
        for f in findings_from(&drift_with_lost_answer(), Some(&sc), "NODE-001") {
            let topic = f.get("topic").and_then(|v| v.as_str()).unwrap_or("");
            let basis = f.get("basis").and_then(|v| v.as_str()).unwrap_or("");
            let boundary = f.get("boundary").and_then(|v| v.as_str()).unwrap_or("");
            assert!(!topic.is_empty(), "finding without a topic: {f}");
            assert!(basis.len() > 20, "finding {topic} has no measured basis: {f}");
            assert!(!boundary.trim().is_empty(), "finding {topic} names no boundary, so it could be sealed falsely");
        }
    }

    #[test]
    fn signatures_are_stable_so_dedupe_works() {
        let drift = drift_with_lost_answer();
        let a: Vec<String> = findings_from(&drift, None, "NODE-001").iter().map(|f| s_of(f, "signature")).collect();
        let b: Vec<String> = findings_from(&drift, None, "NODE-001").iter().map(|f| s_of(f, "signature")).collect();
        assert_eq!(a, b, "the same state must derive the same signatures, or the loop files duplicates");
    }
}

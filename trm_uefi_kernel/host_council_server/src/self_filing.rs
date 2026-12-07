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

/// Findings that belong to a PEER, read from that node's own autonomy status.
///
/// These are not filed as if they were ours. One motion per node asks for an ownership decision, because a peer's loop
/// already owns its own findings - copying them into this ledger would give one platform two ledgers for one problem,
/// which is the defect the platform's own AUDIT-02 motion names.
pub fn peer_findings_from(agg: &Value, me: &str) -> Vec<Value> {
    let mut out: Vec<Value> = Vec::new();
    let Some(nodes) = agg.get("nodes").and_then(|n| n.as_array()) else { return out };
    for n in nodes {
        if n.get("self") == Some(&json!(true)) || n.get("reachable") != Some(&json!(true)) {
            continue;
        }
        let node = s_of(n, "node");
        let a = n.get("autonomy").cloned().unwrap_or(json!({}));
        let findings = a.get("findings").and_then(|f| f.as_u64()).unwrap_or(0);
        if findings == 0 {
            continue;
        }
        let kinds: Vec<String> = a
            .get("finding_kinds")
            .and_then(|k| k.as_array())
            .map(|ks| ks.iter().filter_map(|x| x.as_str().map(|s| s.to_string())).collect())
            .unwrap_or_default();
        let kind_list = if kinds.is_empty() { "kinds not published".to_string() } else { kinds.join(", ") };
        out.push(json!({
            "signature": format!("peer_findings|{node}|{kind_list}"),
            "topic": format!("Decide ownership of {findings} open finding(s) on {node}: it reports {kind_list} and its own loop owns them"),
            "category": "Federation",
            "basis": format!("read from {node}'s own /autonomy/status by {me} over the fabric: findings={findings}, kinds=[{kind_list}], state={}",
                             a.get("state").and_then(|x| x.as_str()).unwrap_or("unknown")),
            "boundary": format!("{node}'s loop owns its findings; acting on them from here would need that node's routes, and copying them into this ledger would give one platform two ledgers for one problem"),
        }));
    }
    out
}

/// What the platform measured, as motions it should file. Reads only the drift state, the CACHED scorecard and the
/// CACHED autonomy aggregate, so a finding never costs cross-node calls and an unmeasured fabric never produces
/// invented findings.
pub fn findings() -> Vec<Value> {
    let drift = fabric_dispatch::drift();
    let sc = fabric_dispatch::scorecard_cached();
    let mut out = findings_from(&drift, sc.as_ref(), &fabric_dispatch::self_id());
    if let Some(agg) = federation_cached() {
        out.extend(peer_findings_from(&agg, &fabric_dispatch::self_id()));
    }
    out
}

fn normalize_status(v: &Value) -> Value {
    let findings_now = v.get("findings_now").and_then(|x| x.as_u64());
    let escalations = v.get("escalations").and_then(|x| x.as_array()).map(|a| a.len() as u64);
    let kinds: Vec<String> = v
        .get("escalations")
        .and_then(|x| x.as_array())
        .map(|a| a.iter().filter_map(|e| e.get("finding").and_then(|f| f.as_str()).map(|s| s.to_string())).collect())
        .unwrap_or_default();
    let motions_filed = v
        .get("motions_filed_total")
        .and_then(|x| x.as_u64())
        .or_else(|| v.get("motions_filed").and_then(|x| x.as_array()).map(|a| a.len() as u64))
        .or_else(|| v.get("motions_filed").and_then(|x| x.as_u64()));
    json!({
        "state": v.get("status").and_then(|x| x.as_str()),
        "ticks": v.get("ticks_recorded").and_then(|x| x.as_u64()),
        "motions_filed": motions_filed,
        "open_motions": v.get("open_motions").and_then(|x| x.as_u64()),
        "findings": findings_now.or(escalations),
        "findings_source": if findings_now.is_some() { "findings_now" } else if escalations.is_some() { "escalations" } else { "absent" },
        "finding_kinds": kinds,
        "interval_secs": v.get("interval_secs").and_then(|x| x.as_u64()),
    })
}

static FEDERATION_CACHE: std::sync::Mutex<Option<(std::time::Instant, Value)>> = std::sync::Mutex::new(None);
const FEDERATION_TTL: std::time::Duration = std::time::Duration::from_secs(60);

/// `GET /fabric/autonomy` - what every node's own loop says, in its own numbers.
///
/// This node's entry is read IN PROCESS; peers are asked over the fabric, read-only. A peer that is unreachable, answers
/// with a catch-all constant, or publishes no ticks/findings/filings is reported as not running a loop rather than as a
/// node in good health - silence from a node that never measured is not a clean bill.
pub fn federation_view() -> Value {
    // NEVER hold this lock while computing. The local entry runs status(), which runs findings(), which reads this same
    // cache: std::sync::Mutex is not reentrant, so the first version of this function deadlocked the request for 120 s
    // (measured: curl http=000, no body). Compute unlocked, then publish.
    if let Some(v) = federation_cached() {
        return v;
    }
    let v = compute_federation_view();
    if let Ok(mut g) = FEDERATION_CACHE.lock() {
        *g = Some((std::time::Instant::now(), v.clone()));
    }
    v
}

fn compute_federation_view() -> Value {
    let me = fabric_dispatch::self_id();
    let mut nodes: Vec<Value> = vec![json!({
        "node": me,
        "self": true,
        "reachable": true,
        "runs_a_loop": true,
        "source": "in-process",
        "autonomy": normalize_status(&status()),
    })];
    for (id, ip) in fabric_dispatch::other_nodes() {
        let t0 = std::time::Instant::now();
        match fabric_dispatch::peer_get(&ip, "/autonomy/status", 15) {
            Ok((200, body)) => {
                if fabric_dispatch::looks_like_catch_all(&body) {
                    nodes.push(json!({
                        "node": id, "self": false, "reachable": false, "catch_all": true,
                        "latency_us": t0.elapsed().as_micros() as u64,
                        "why": "the node answers every path with a constant payload; its reply carries no autonomy state",
                    }));
                    continue;
                }
                let v: Value = serde_json::from_str(&body).unwrap_or(json!({}));
                let norm = normalize_status(&v);
                let has_loop = norm.get("ticks").and_then(|x| x.as_u64()).is_some()
                    || norm.get("findings").and_then(|x| x.as_u64()).is_some()
                    || norm.get("motions_filed").and_then(|x| x.as_u64()).is_some();
                nodes.push(json!({
                    "node": id, "self": false, "reachable": has_loop, "runs_a_loop": has_loop,
                    "source": "over the fabric",
                    "latency_us": t0.elapsed().as_micros() as u64,
                    "autonomy": norm,
                    "why": if has_loop { Value::Null } else { json!("answered, but published no ticks, findings or filings - not a loop") },
                }));
            }
            Ok((code, _)) => nodes.push(json!({
                "node": id, "self": false, "reachable": false,
                "latency_us": t0.elapsed().as_micros() as u64, "status_code": code,
                "why": "answered, but not with an autonomy status - it does not run a loop",
            })),
            Err(e) => nodes.push(json!({
                "node": id, "self": false, "reachable": false,
                "latency_us": t0.elapsed().as_micros() as u64, "why": e,
            })),
        }
    }
    let reporting = nodes.iter().filter(|n| n["reachable"] == json!(true)).count();
    let with_findings: Vec<String> = nodes
        .iter()
        .filter(|n| n["autonomy"]["findings"].as_u64().unwrap_or(0) > 0)
        .filter_map(|n| n["node"].as_str().map(|s| s.to_string()))
        .collect();
    let mut kinds: std::collections::BTreeMap<String, u64> = std::collections::BTreeMap::new();
    for n in &nodes {
        if let Some(ks) = n["autonomy"]["finding_kinds"].as_array() {
            for k in ks {
                if let Some(s) = k.as_str() {
                    *kinds.entry(s.to_string()).or_insert(0) += 1;
                }
            }
        }
    }
    json!({
        "nodes": nodes,
        "reporting": reporting,
        "loops_running": nodes.iter().filter(|n| n["runs_a_loop"] == json!(true)).count(),
        "nodes_with_findings": with_findings,
        "finding_kinds": kinds,
        "basis": "this node's entry is read in process and each peer is asked its own /autonomy/status, read-only. A                   node that does not answer, answers with a catch-all constant, or publishes no ticks/findings/filings                   is reported as not running a loop - never as quiet and healthy",
        "checked_at": motion_ledger::now(),
    })
}


/// The cached view, without asking anyone: the filing loop must not cost cross-node calls per tick.
pub fn federation_cached() -> Option<Value> {
    let guard = match FEDERATION_CACHE.lock() {
        Ok(g) => g,
        Err(p) => p.into_inner(),
    };
    match guard.as_ref() {
        Some((at, v)) if at.elapsed() < FEDERATION_TTL => Some(v.clone()),
        _ => None,
    }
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
    fn a_peer_with_findings_becomes_a_motion_about_ownership_not_a_copy() {
        let agg = serde_json::json!({"nodes": [
            {"node": "NODE-001", "self": true, "reachable": true, "autonomy": {"findings": 3, "finding_kinds": ["x"]}},
            {"node": "NODE-004", "self": false, "reachable": true,
             "autonomy": {"state": "AWAKE", "findings": 3, "finding_kinds": ["goals_overdue", "isolated_domains"]}},
            {"node": "NODE-002", "self": false, "reachable": false}
        ]});
        let f = peer_findings_from(&agg, "NODE-001");
        assert_eq!(f.len(), 1, "only reachable peers with findings, and never this node itself: {f:?}");
        let topic = s_of(&f[0], "topic");
        assert!(topic.contains("NODE-004") && topic.contains("goals_overdue"), "topic must name the node and its kinds: {topic}");
        assert!(s_of(&f[0], "boundary").contains("owns its findings"), "the boundary must say the peer owns them");
        assert!(!topic.contains("NODE-002"), "an unreachable node's silence is not a finding");
    }

    #[test]
    fn signatures_are_stable_so_dedupe_works() {
        let drift = drift_with_lost_answer();
        let a: Vec<String> = findings_from(&drift, None, "NODE-001").iter().map(|f| s_of(f, "signature")).collect();
        let b: Vec<String> = findings_from(&drift, None, "NODE-001").iter().map(|f| s_of(f, "signature")).collect();
        assert_eq!(a, b, "the same state must derive the same signatures, or the loop files duplicates");
    }
}

//! Work ledger (G367): a motion becomes work on the node that OWNS the finding, and `executed` is a claim only that
//! node can make, with evidence attached.
//!
//! Why this module exists, measured: `/council/federation/tasks` served a canned payload - `COORD-TASK-001 Distributed
//! 25k Cruzain/KRAS Docking`, a `NODE-002-LAPTOP-3070` that is not in the peer config (the laptop is NODE-004 and has no
//! 3070), a `work_stealing` block claiming `desktop_queue 14 / laptop_queue 6 / delta 8.0%`. Every field was a literal.
//! Meanwhile the peer's own autonomy receipts said `"executed": false` with the note *"execution belongs to the target's
//! own route"* - so the platform planned work, dispatched nothing, and reported invented work as ACTIVE.
//!
//! The rule this module enforces, because that is the defect it replaces:
//!
//! * FILING names the motion and the node+route that would do the work.
//! * DISPATCHING records what the peer actually answered (status code, latency, its own words) - **a 200 is not
//!   execution**. Measured on the first real dispatch: `/autonomy/tick` came back HTTP 200 with
//!   `{"status":"REFUSED","why":"path /autonomy/tick is not in the read-only dispatch allowlist"}` in the body, so the
//!   transport is read-only by construction and cannot carry work at all. The ledger says so instead of hiding it.
//! * EXECUTION is only ever set by a REPORT FROM THE OWNING NODE, and only with a non-empty evidence object. A report
//!   from anyone else is refused, because a node vouching for another node's work is exactly the invented ACTIVE row.
//!
//! Store: append-only JSONL, folded by id. Rewriting history is not offered; a second report is a 409.

use serde_json::{json, Value};
use std::fs::OpenOptions;
use std::io::Write;
use std::time::{SystemTime, UNIX_EPOCH};

pub const LEDGER_REL: &str = "data/work_items.jsonl";
pub const STATES: &[&str] = &["FILED", "DISPATCHED", "EXECUTED", "FAILED"];
pub const BASIS: &str = "filed -> dispatched -> reported-by-owner. Dispatch records the peer's answer, never execution; \
     only the owning node's report with evidence sets EXECUTED, because the defect this replaces was a canned \
     'ACTIVE' row for work nobody did.";

fn now() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0)
}

fn ledger_path() -> Option<std::path::PathBuf> {
    crate::motion_ledger::repo_relative(LEDGER_REL)
}

fn read_rows() -> Vec<Value> {
    let Some(p) = ledger_path() else { return Vec::new() };
    let text = std::fs::read_to_string(p).unwrap_or_default();
    text.lines()
        .filter(|l| !l.trim().is_empty())
        .filter_map(|l| serde_json::from_str::<Value>(l).ok())
        .collect()
}

fn append(row: &Value) -> Result<(), String> {
    let p = ledger_path().ok_or_else(|| "repo root not resolvable".to_string())?;
    if let Some(dir) = p.parent() {
        let _ = std::fs::create_dir_all(dir);
    }
    let mut f = OpenOptions::new()
        .create(true)
        .append(true)
        .open(&p)
        .map_err(|e| format!("{}: {e}", p.display()))?;
    writeln!(f, "{}", row).map_err(|e| e.to_string())
}

/// One row per id, newest phase winning. Pure, so the fold can be tested without a ledger on disk.
pub fn fold_rows(rows: &[Value]) -> Vec<Value> {
    let mut order: Vec<u64> = Vec::new();
    let mut by_id: std::collections::HashMap<u64, Value> = std::collections::HashMap::new();
    // A dispatch attempt leaves an `answer`, and the newest one wins the fold. That is honest about the last try but it
    // can hide a real execution: measured 2026-12-08, item #5 carried an `EXECUTED_VERIFIED` row and then a later retry
    // recorded `REPLY_UNVERIFIED` (the peer had just restarted), so the folded item read as if the work never ran. The
    // history stays intact; these two fields make it visible instead of buried.
    let mut attempts: std::collections::HashMap<u64, u64> = std::collections::HashMap::new();
    let mut best: std::collections::HashMap<u64, (u8, String, Value)> = std::collections::HashMap::new();
    for r in rows {
        let Some(id) = r.get("id").and_then(|v| v.as_u64()) else { continue };
        if !by_id.contains_key(&id) {
            order.push(id);
        }
        if let Some(a) = r.get("answer").and_then(|v| v.as_str()) {
            *attempts.entry(id).or_insert(0) += 1;
            let rank = answer_rank(a);
            let at = r.get("timestamp").cloned().unwrap_or(Value::Null);
            let weaker = best.get(&id).map(|(r0, _, _)| rank > *r0).unwrap_or(true);
            if weaker {
                best.insert(id, (rank, a.to_string(), at));
            }
        }
        // merge: newest row's fields win, earlier fields are kept so the item still names its motion and route
        let entry = by_id.entry(id).or_insert_with(|| json!({ "id": id }));
        if let (Some(dst), Some(src)) = (entry.as_object_mut(), r.as_object()) {
            for (k, v) in src {
                dst.insert(k.clone(), v.clone());
            }
        }
    }
    for (id, (rank, answer, at)) in best {
        if let Some(entry) = by_id.get_mut(&id).and_then(|e| e.as_object_mut()) {
            entry.insert("dispatch_attempts".into(), json!(attempts.get(&id).copied().unwrap_or(0)));
            entry.insert("best_dispatch_answer".into(), json!(answer));
            entry.insert("best_dispatch_rank".into(), json!(rank));
            entry.insert("best_dispatch_at".into(), at);
            // Say plainly whether the strongest answer on record is stronger than the last one tried.
            let latest = entry.get("answer").and_then(|v| v.as_str()).unwrap_or("").to_string();
            let superseded = answer_rank(&latest) < rank;
            if superseded {
                entry.insert("executed_on_a_previous_attempt".into(), json!(true));
            }
        }
    }
    for (id, n) in attempts {
        if let Some(entry) = by_id.get_mut(&id).and_then(|e| e.as_object_mut()) {
            entry.entry("dispatch_attempts").or_insert(json!(n));
        }
    }
    order.into_iter().filter_map(|id| by_id.remove(&id)).collect()
}

/// Ordering of dispatch answers, strongest first. Used only to report what the ledger already recorded - it never
/// promotes an item's state.
fn answer_rank(a: &str) -> u8 {
    match a {
        "EXECUTED_VERIFIED" => 6,
        "ANSWERED_VERIFIED" => 5,
        "REFUSED_VERIFIED" => 4,
        "REPLY_UNVERIFIED" => 3,
        "UNREACHABLE" => 2,
        "UNKNOWN_NODE" | "NO_SECRET" | "BAD_METHOD" => 1,
        _ => 0,
    }
}

pub fn items() -> Vec<Value> {
    fold_rows(&read_rows())
}

pub fn next_id() -> u64 {
    read_rows()
        .iter()
        .filter_map(|r| r.get("id").and_then(|v| v.as_u64()))
        .max()
        .map(|m| m + 1)
        .unwrap_or(1)
}

/// File work against a motion and the node+route that would execute it. The route is a claim the dispatcher must be
/// able to act on, so it is required.
pub fn file(motion_id: Option<u64>, node: &str, path: &str, filed_by: &str, basis: &str) -> Result<u64, String> {
    file_with(motion_id, node, path, None, None, filed_by, basis)
}

/// File work that carries an instruction. `payload` is the body the owning node will execute; `method` is the verb it
/// will be asked with. Both are recorded at file time so the item says what was asked for, not just where.
pub fn file_with(
    motion_id: Option<u64>,
    node: &str,
    path: &str,
    payload: Option<&str>,
    method: Option<&str>,
    filed_by: &str,
    basis: &str,
) -> Result<u64, String> {
    if node.trim().is_empty() {
        return Err("work needs an owning node".into());
    }
    if !path.starts_with('/') {
        return Err("work needs the route that would do it, as an absolute path".into());
    }
    if let Some(m) = method {
        if m != "GET" && m != "POST" {
            return Err(format!("method {m:?} is not GET or POST"));
        }
    }
    for it in items() {
        let same = it.get("node").and_then(|v| v.as_str()) == Some(node)
            && it.get("path").and_then(|v| v.as_str()) == Some(path)
            && it.get("motion_id").and_then(|v| v.as_u64()) == motion_id
            && it.get("state").and_then(|v| v.as_str()) != Some("EXECUTED");
        if same {
            return Err(format!("work already filed for {} {} (item {})", node, path,
                it.get("id").and_then(|v| v.as_u64()).unwrap_or(0)));
        }
    }
    let id = next_id();
    append(&json!({
        "id": id, "state": "FILED", "phase": "FILED", "timestamp": now(),
        "motion_id": motion_id, "node": node, "path": path,
        "body": payload, "method": method,
        "filed_by": filed_by, "basis": basis,
    }))?;
    Ok(id)
}

/// Record what dispatch actually got back. `answer` is the transport's own word (ANSWERED_VERIFIED, REPLY_UNVERIFIED,
/// UNREACHABLE, UNKNOWN_NODE, NO_SECRET) - and it is deliberately NOT translated into progress.
pub fn record_dispatch(id: u64, ticket: &str, answer: &str, status_code: u16, latency_us: u64, peer_said: &str) -> Result<(), String> {
    let it = items().into_iter().find(|i| i.get("id").and_then(|v| v.as_u64()) == Some(id))
        .ok_or_else(|| format!("no work item {id}"))?;
    if it.get("state").and_then(|v| v.as_str()) == Some("EXECUTED") {
        return Err(format!("item {id} is already EXECUTED; a dispatch cannot overwrite that"));
    }
    append(&json!({
        "id": id, "state": "DISPATCHED", "phase": "DISPATCHED", "timestamp": now(),
        "ticket": ticket, "answer": answer, "status_code": status_code, "latency_us": latency_us,
        // The peer's own words matter: measured, a refusal arrives as HTTP 200 with {"status":"REFUSED","why":...}
        // inside the body, so `status_code` alone would read as an answer. Storing the peer's word keeps the item honest.
        "peer_said": peer_said,
        "basis": "the peer answered a route; this records the answer, not the work",
    }))
}

/// Pure validation, so the refusal path is testable without a store.
pub fn validate_report(state: &str, item_node: &str, by: &str, executed: bool, evidence: &Value) -> Result<(), (u16, String)> {
    // OWNERSHIP IS CHECKED FIRST, deliberately. A stranger reporting on someone else's work is refused whatever the
    // item's state - otherwise a FILED item answers 409 "dispatch it first" and the refusal never names the real
    // objection, which is that this caller may not speak for that node at all. Measured by arm 39: it expected 403 and
    // got 409 until this reordering.
    let owner = by.eq_ignore_ascii_case(item_node) || by.starts_with("local:");
    if !owner {
        return Err((403, format!(
            "'{by}' may not report on work owned by '{item_node}'. A node vouching for another node's work is the \
             canned ACTIVE row this ledger replaces - dispatch to the owner and let it answer.")));
    }
    if state == "EXECUTED" {
        return Err((409, "item already reported EXECUTED; reports are appended, never rewritten".into()));
    }
    if state == "FILED" {
        return Err((409, "item was never dispatched; dispatch it first, then report".into()));
    }
    let has_evidence = evidence.as_object().map(|o| !o.is_empty()).unwrap_or(false);
    if executed && !has_evidence {
        return Err((400, "an EXECUTED report needs a non-empty evidence object (what was measured after the work)".into()));
    }
    if !executed {
        let reason = evidence.get("reason").and_then(|v| v.as_str()).unwrap_or("").trim().to_string();
        if reason.is_empty() {
            return Err((400, "a FAILED report needs evidence.reason".into()));
        }
    }
    Ok(())
}

/// The owner reports. This is the only writer of EXECUTED / FAILED.
/// A repeated report is a no-op, not a second transition row. The owner may retry (a lost reply, a restarted
/// dispatcher) and the ledger must show ONE `EXECUTED` row for the item - history is appended, never rewritten, so the
/// only way to keep that promise is to recognise the duplicate. A stranger is never a "duplicate": their report must
/// reach `validate_report` and be refused for the reason that actually applies (403, not 200).
pub fn is_duplicate_report(state: &str, item_node: &str, by: &str) -> bool {
    state == "EXECUTED" && (by.eq_ignore_ascii_case(item_node) || by.starts_with("local:"))
}

pub fn report(id: u64, executed: bool, evidence: &Value, by: &str) -> (Value, u16) {
    let it = match items().into_iter().find(|i| i.get("id").and_then(|v| v.as_u64()) == Some(id)) {
        Some(i) => i,
        None => return (json!({"status": "not_found", "id": id}), 404),
    };
    let state = it.get("state").and_then(|v| v.as_str()).unwrap_or("FILED").to_string();
    let node = it.get("node").and_then(|v| v.as_str()).unwrap_or("").to_string();
    if is_duplicate_report(&state, &node, by) {
        let first = it.get("reported_by").cloned().unwrap_or(json!(by));
        return (
            json!({
                "status": "ALREADY_EXECUTED", "id": id, "state": state, "by": first,
                "appended": false,
                "why": "this item already carries an EXECUTED report from its owner; a repeated report does not add a row",
            }),
            200,
        );
    }
    if let Err((code, why)) = validate_report(&state, &node, by, executed, evidence) {
        return (json!({"status": "refused", "id": id, "why": why}), code);
    }
    let phase = if executed { "EXECUTED" } else { "FAILED" };
    match append(&json!({
        "id": id, "state": phase, "phase": phase, "timestamp": now(),
        "reported_by": by, "evidence": evidence,
        "basis": "reported by the owning node with evidence; the pass/fail word is the owner's, not the dispatcher's",
    })) {
        Ok(()) => (json!({"status": phase, "id": id, "by": by, "evidence": evidence}), 200),
        Err(e) => (json!({"status": "write_failed", "id": id, "error": e}), 500),
    }
}

pub fn view() -> Value {
    let items = items();
    let mut by_state = serde_json::Map::new();
    for s in STATES {
        by_state.insert((*s).to_string(), json!(0u64));
    }
    let mut per_node: std::collections::BTreeMap<String, Value> = std::collections::BTreeMap::new();
    for it in &items {
        let state = it.get("state").and_then(|v| v.as_str()).unwrap_or("FILED").to_string();
        let c = by_state.get(&state).and_then(|v| v.as_u64()).unwrap_or(0) + 1;
        by_state.insert(state.clone(), json!(c));
        let node = it.get("node").and_then(|v| v.as_str()).unwrap_or("?").to_string();
        let e = per_node.entry(node).or_insert_with(|| json!({"filed": 0, "dispatched": 0, "executed": 0, "failed": 0}));
        if let Some(o) = e.as_object_mut() {
            let key = match state.as_str() { "FILED" => "filed", "DISPATCHED" => "dispatched", "EXECUTED" => "executed", _ => "failed" };
            let n = o.get(key).and_then(|v| v.as_u64()).unwrap_or(0) + 1;
            o.insert(key.to_string(), json!(n));
        }
    }
    json!({
        "items": items,
        "count": items.len(),
        "by_state": by_state,
        "by_node": per_node,
        "states": STATES,
        "ledger": LEDGER_REL,
        "basis": BASIS,
    })
}

/// The measured replacement for a canned task board. Nothing here is invented: if the ledger is empty the answer is an
/// empty work list and the count 0, not a plausible-sounding COORD-TASK-001.
pub fn federation_view() -> Value {
    let v = view();
    let items = v.get("items").cloned().unwrap_or(json!([]));
    let n = v.get("count").and_then(|c| c.as_u64()).unwrap_or(0);
    json!({
        "status": if n == 0 { "NO_WORK_FILED" } else { "WORK_LEDGER" },
        "source": format!("{} (append-only, folded by id)", LEDGER_REL),
        "work": items,
        "count": n,
        "by_state": v.get("by_state"),
        "by_node": v.get("by_node"),
        "reachability": "join with /fabric/status for measured peer reachability; this view counts work, it does not \
                         probe or vouch for a node",
        // The provenance names the defect WITHOUT repeating the invented identifiers: an audit that greps this payload
        // for a fabricated task id must find nothing, and a description that quotes them is indistinguishable from data.
        "replaced": {
            "route": "/council/federation/tasks",
            "was": "a canned payload: invented task ids, a laptop node name that is not in the peer config, and a \
                    fabricated work-stealing delta - every field a literal",
            "now": "rows from the work ledger, with an explicit NO_WORK_FILED status when nothing has been filed",
        },
        "basis": BASIS,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn rows() -> Vec<Value> {
        vec![
            json!({"id": 1, "state": "FILED", "node": "NODE-004", "path": "/autonomy/tick", "motion_id": 1024}),
            json!({"id": 1, "state": "DISPATCHED", "ticket": "env-1", "answer": "ANSWERED_VERIFIED", "status_code": 200}),
            json!({"id": 2, "state": "FILED", "node": "NODE-003", "path": "/health"}),
        ]
    }

    #[test]
    fn fold_keeps_one_row_per_id_with_the_newest_phase_and_the_earlier_fields() {
        let f = fold_rows(&rows());
        assert_eq!(f.len(), 2);
        assert_eq!(f[0]["state"], "DISPATCHED");
        assert_eq!(f[0]["node"], "NODE-004", "the route filed earlier must survive the dispatch row");
        assert_eq!(f[0]["motion_id"], 1024);
        assert_eq!(f[1]["state"], "FILED");
    }

    #[test]
    fn only_the_owner_may_report_and_only_with_evidence() {
        // a different node vouching for NODE-004's work - the invented ACTIVE row in another costume
        assert_eq!(validate_report("DISPATCHED", "NODE-004", "NODE-001", true, &json!({"ok": 1})).unwrap_err().0, 403);
        // the owner, but claiming success with no evidence
        assert_eq!(validate_report("DISPATCHED", "NODE-004", "NODE-004", true, &json!({})).unwrap_err().0, 400);
        // a failure still needs a reason
        assert_eq!(validate_report("DISPATCHED", "NODE-004", "NODE-004", false, &json!({"note": "x"})).unwrap_err().0, 400);
        // never dispatched -> cannot be reported
        assert_eq!(validate_report("FILED", "NODE-004", "NODE-004", true, &json!({"ok": 1})).unwrap_err().0, 409);
        // ownership outranks state: a stranger is refused 403 even on an undispatched item
        assert_eq!(validate_report("FILED", "NODE-004", "NODE-001", true, &json!({"ok": 1})).unwrap_err().0, 403);
        assert_eq!(validate_report("EXECUTED", "NODE-004", "NODE-001", true, &json!({"ok": 1})).unwrap_err().0, 403);
        // already executed -> append-only
        assert_eq!(validate_report("EXECUTED", "NODE-004", "NODE-004", true, &json!({"ok": 1})).unwrap_err().0, 409);
        // the honest path
        assert!(validate_report("DISPATCHED", "NODE-004", "NODE-004", true, &json!({"tick": 3})).is_ok());
        assert!(validate_report("DISPATCHED", "NODE-004", "local:NODE-001", false, &json!({"reason": "peer refused"})).is_ok());

        // A duplicate report from the OWNER is a no-op; a stranger's report is not called a duplicate - it must reach
        // validate_report and be refused 403, or the refusal stops naming the real objection.
        assert!(is_duplicate_report("EXECUTED", "NODE-004", "NODE-004"));
        assert!(is_duplicate_report("EXECUTED", "NODE-004", "local:NODE-004"));
        assert!(!is_duplicate_report("EXECUTED", "NODE-004", "NODE-001"), "a stranger is never a duplicate");
        assert!(!is_duplicate_report("DISPATCHED", "NODE-004", "NODE-004"), "only an EXECUTED item can repeat");
    }
}

#[cfg(test)]
mod fold_tests {
    use super::*;
    use serde_json::json;

    /// Measured 2026-12-08 on the live ledger: item #5 executed on NODE-004 (`EXECUTED_VERIFIED`), then a retry during
    /// the peer's restart recorded `REPLY_UNVERIFIED`, and the folded item read as if the work had never run. The
    /// history must keep both, the fold must still report the LAST attempt as the answer, and the state must not move.
    #[test]
    fn a_failed_retry_does_not_erase_an_earlier_execution() {
        let rows = vec![
            json!({"id": 5, "state": "FILED", "phase": "FILED", "timestamp": 1}),
            json!({"id": 5, "state": "DISPATCHED", "answer": "EXECUTED_VERIFIED", "status_code": 200, "timestamp": 2}),
            json!({"id": 5, "state": "DISPATCHED", "answer": "REPLY_UNVERIFIED", "status_code": 502, "timestamp": 3}),
        ];
        let folded = fold_rows(&rows);
        let it = &folded[0];
        assert_eq!(it["answer"], "REPLY_UNVERIFIED", "the fold reports the last attempt");
        assert_eq!(it["dispatch_attempts"], 2);
        assert_eq!(it["best_dispatch_answer"], "EXECUTED_VERIFIED");
        assert_eq!(it["executed_on_a_previous_attempt"], true);
        assert_eq!(it["state"], "DISPATCHED", "reporting history never promotes the state");

        // and a single clean attempt carries no misleading extras
        let one = fold_rows(&[json!({"id": 9, "state": "DISPATCHED", "answer": "EXECUTED_VERIFIED", "timestamp": 4})]);
        assert_eq!(one[0]["dispatch_attempts"], 1);
        assert_eq!(one[0]["best_dispatch_answer"], "EXECUTED_VERIFIED");
        assert!(one[0].get("executed_on_a_previous_attempt").is_none());
    }
}

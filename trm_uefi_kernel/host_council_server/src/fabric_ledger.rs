//! Ledger union: four journals, four clocks, one identity - and what each node can actually prove.
//!
//! The measurement that shaped this module (2026-12-07):
//!
//! | node | what its ledger route exposes |
//! |---|---|
//! | NODE-001 (here) | `data/council_ledger.json` 1,651 records (ids 1001-2651) + `system_event_ledger.jsonl` 39,129 hash-chained rows |
//! | NODE-004 | `latest_block_index 1061`, `latest_block_hash 2efc9c61...`, `byzantine f=4 of N=15 (quorum 9)` - a BLOCK HEADER, no rows |
//! | NODE-002 | `/council/ledger` answers `{"status":"ok"}` - a catch-all, so there is no ledger route to read |
//! | NODE-003 | bridge; no ledger surface at all |
//!
//! So a "union" of rows is not possible, and pretending otherwise is exactly the defect this platform keeps removing.
//! What IS possible, and what this returns: every origin's own numbers, with the **verification status of each** kept
//! distinct - this node's chain is checked here, a peer's header is reported by the peer and is not verified by us,
//! and a catch-all is named as such rather than counted as a ledger.
//!
//! Two numbers, never one: a perfect hash chain over a record whose *claim field* is wrong is the failure mode the
//! chain cannot catch. `tools/ledger_audit.py` reports both and says so in its own docstring; this module reports both
//! and names the auditor that produced the second.

use serde_json::{json, Value};
use std::io::BufRead;
use std::sync::Mutex;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

const EVENT_LEDGER_REL: &str = "/../../swarm_v2_global_memory/system_event_ledger.jsonl";
const COUNCIL_LEDGER_REL: &str = "/../../data/council_ledger.json";
const AUDIT_REL: &str = "/../../data/ledger_audit_latest.json";
const CACHE_TTL: Duration = Duration::from_secs(30);

static CACHE: Mutex<Option<(Instant, Value)>> = Mutex::new(None);

fn repo(rel: &str) -> String {
    format!("{}{rel}", env!("CARGO_MANIFEST_DIR"))
}

/// Scan the hash chain for LINKAGE: each row's `prev_hash` must equal the previous row's `hash`.
///
/// This proves continuity, not content: recomputing each hash needs the writer's exact serialisation
/// (`sha256(json.dumps(payload, sort_keys=True))`, with Python's spaced separators), which is why the recomputation
/// comes from `tools/ledger_audit.py` and is reported beside this result instead of being re-implemented here and
/// risking a false all-clear.
pub fn scan_chain(path: &str) -> Value {
    let file = match std::fs::File::open(path) {
        Ok(f) => f,
        Err(e) => return json!({"available": false, "error": format!("open: {e}")}),
    };
    let reader = std::io::BufReader::new(file);
    let mut count: u64 = 0;
    let mut breaks: u64 = 0;
    let mut first_break: Option<i64> = None;
    let mut torn: u64 = 0;
    let mut prev_hash: Option<String> = None;
    let mut seq_min: Option<i64> = None;
    let mut seq_max: Option<i64> = None;
    let mut ts_first: Option<String> = None;
    let mut ts_last: Option<String> = None;
    let mut duplicate_seqs = 0u64;
    let mut last_seq: Option<i64> = None;

    for line in reader.lines() {
        let Ok(line) = line else {
            torn += 1;
            continue;
        };
        if line.trim().is_empty() {
            continue;
        }
        let Ok(row) = serde_json::from_str::<Value>(&line) else {
            torn += 1;
            continue;
        };
        count += 1;
        let seq = row.get("seq").and_then(|s| s.as_i64()).unwrap_or(-1);
        if let Some(ls) = last_seq {
            if seq <= ls {
                duplicate_seqs += 1;
            }
        }
        last_seq = Some(seq);
        seq_min = Some(seq_min.map_or(seq, |m: i64| m.min(seq)));
        seq_max = Some(seq_max.map_or(seq, |m: i64| m.max(seq)));
        if ts_first.is_none() {
            ts_first = row.get("ts").and_then(|t| t.as_str()).map(|s| s.to_string());
        }
        ts_last = row.get("ts").and_then(|t| t.as_str()).map(|s| s.to_string());

        let hash = row.get("hash").and_then(|h| h.as_str()).unwrap_or("").to_string();
        let prev = row.get("prev_hash").and_then(|h| h.as_str()).unwrap_or("").to_string();
        if let Some(p) = &prev_hash {
            if &prev != p {
                breaks += 1;
                if first_break.is_none() {
                    first_break = Some(seq);
                }
            }
        }
        prev_hash = Some(hash);
    }

    json!({
        "available": true,
        "records": count,
        "torn_lines": torn,
        "seq_range": [seq_min, seq_max],
        "seq_duplicates_or_out_of_order": duplicate_seqs,
        "ts_first": ts_first,
        "ts_last": ts_last,
        "linkage": {
            "checked": count.saturating_sub(1),
            "breaks": breaks,
            "first_break_seq": first_break,
            "proves": "continuity only: each prev_hash equals the previous row's hash. It does NOT prove content, \
                       because recomputation needs the writer's exact JSON serialisation",
        },
    })
}

fn audit_artifact() -> Value {
    match std::fs::read_to_string(repo(AUDIT_REL)) {
        Ok(t) => match serde_json::from_str::<Value>(&t) {
            Ok(v) => json!({
                "available": true,
                "source": "tools/ledger_audit.py --json --out data/ledger_audit_latest.json",
                "hash_recompute_ok": v.get("records").and_then(|r| r.as_u64()).unwrap_or(0)
                    .saturating_sub(v.get("hash_recompute_bad").and_then(|x| x.as_u64()).unwrap_or(0)),
                "hash_recompute_bad": v.get("hash_recompute_bad").cloned().unwrap_or(json!(null)),
                "chain_breaks": v.get("chain_breaks").cloned().unwrap_or(json!(null)),
                "genesis_ok": v.get("genesis_ok").cloned().unwrap_or(json!(null)),
                "claim_rederive_ok": v.get("claim_rederive_ok").cloned().unwrap_or(json!(null)),
                "claim_rederive_bad": v.get("claim_rederive_bad").cloned().unwrap_or(json!(null)),
                "claim_errata": v.get("claim_errata").cloned().unwrap_or(json!(null)),
                "auditor": v.get("auditor").cloned().unwrap_or(json!(null)),
            }),
            Err(e) => json!({"available": false, "error": format!("parse: {e}")}),
        },
        Err(e) => json!({"available": false, "error": format!("read: {e}"), "how_to_produce": "tools/ledger_audit.py --json --out data/ledger_audit_latest.json"}),
    }
}

fn council_ledger() -> Value {
    match std::fs::read_to_string(repo(COUNCIL_LEDGER_REL)) {
        Ok(t) => match serde_json::from_str::<Value>(&t) {
            Ok(Value::Array(a)) => {
                let ids: Vec<i64> = a.iter().filter_map(|r| r.get("id").and_then(|i| i.as_i64())).collect();
                let ts: Vec<i64> = a.iter().filter_map(|r| r.get("timestamp").and_then(|t| t.as_i64())).collect();
                json!({
                    "available": true,
                    "records": a.len(),
                    "id_range": [ids.iter().min(), ids.iter().max()],
                    "ts_range": [ts.iter().min(), ts.iter().max()],
                })
            }
            Ok(_) => json!({"available": false, "error": "ledger is not an array"}),
            Err(e) => json!({"available": false, "error": format!("parse: {e}")}),
        },
        Err(e) => json!({"available": false, "error": format!("read: {e}")}),
    }
}

/// This node's ledger, measured: chain linkage scanned here, recomputation and claim re-derive cited from the auditor.
pub fn local() -> Value {
    let chain = scan_chain(&repo(EVENT_LEDGER_REL));
    let council = council_ledger();
    let audit = audit_artifact();
    json!({
        // Was hardcoded "NODE-001" - a node running this module on another machine would have published its own
        // ledger under someone else's name. Found when the ported laptop reported its local leg as NODE-001.
        "node": self_node(),
        "kind": "council_records + hash_chained_event_ledger",
        "rows_available": true,
        "council": council,
        "event_chain": chain,
        "recomputation": audit,
        "verification": "LOCAL: linkage scanned by this process; hash recomputation and claim re-derive produced by the \
                         platform's auditor and cited with its source. Two numbers are always reported together - a \
                         perfect chain over a wrong claim field is not an all-clear",
    })
}

fn peer_view(peer: &crate::fabric_dispatch::Peer) -> Value {
    let token = crate::fabric_dispatch::token_public();
    // First ask for the fabric view (a peer running this module can answer with its own summary).
    // A peer's union may itself probe its peers on a cold cache: 5 s (a health budget) is not enough, and a timeout
    // here silently downgraded the laptop's real ledger to "block_header_only".
    if let Ok((200, body)) = crate::fabric_dispatch::probe_with_timeout(&peer.ip, "/fabric/ledger", 25) {
        if let Ok(v) = serde_json::from_str::<Value>(&body) {
            if v.get("origins").is_some() {
                return json!({
                    "node": peer.id, "kind": "peer_running_fabric_ledger", "available": true,
                    "peer_summary": v, "verification": "PEER_REPORTED: the peer computed these numbers; this node did \
                                                         not verify them and does not present them as verified",
                });
            }
        }
    }
    // Otherwise fall back to whatever ledger surface the peer has, and classify it honestly.
    match crate::fabric_dispatch::probe(&peer.ip, "/council/ledger") {
        Ok((code, body)) => {
            let catch_all = crate::fabric_dispatch::is_catch_all(&body);
            let parsed: Value = serde_json::from_str(&body).unwrap_or(json!({}));
            let has_header = parsed.get("latest_block_index").is_some();
            // 404/405/501 mean the node does not serve a ledger on this path: no catch-all, no header, no ledger.
            let not_served = matches!(code, 404 | 405 | 501);
            json!({
                "node": peer.id,
                "kind": if has_header { "block_header_only" } else if catch_all || not_served { "no_ledger_route" } else { "unknown_shape" },
                "available": false,
                "rows_available": false,
                "status_code": code,
                "header": if has_header {
                    json!({
                        "latest_block_index": parsed.get("latest_block_index"),
                        "latest_block_hash": parsed.get("latest_block_hash"),
                        "byzantine_tolerance": parsed.get("byzantine_tolerance"),
                    })
                } else { Value::Null },
                "verification": if has_header {
                    "PEER_REPORTED_UNVERIFIED: the peer states its latest block index and hash; it exposes no rows, so \
                     nothing about those records can be checked from here"
                } else {
                    "NO_LEDGER: this route is a catch-all, so the node has no ledger surface to read"
                },
                "_token_present": !token.is_empty(),
            })
        }
        Err(e) => json!({"node": peer.id, "kind": "unreachable", "available": false, "error": e}),
    }
}

/// Which configured peer is this node. Read from the config so the union never asks itself: a nested request to the
/// same server waits on a connection it must itself accept, and the answer came back as `unknown_shape`.
fn self_node() -> String {
    let path = format!("{}/config/federation_peers.json", env!("CARGO_MANIFEST_DIR"));
    std::fs::read_to_string(path)
        .ok()
        .and_then(|t| serde_json::from_str::<Value>(&t).ok())
        .and_then(|v| v.get("self").and_then(|s| s.as_str()).map(|s| s.to_string()))
        .unwrap_or_else(|| "NODE-001".to_string())
}

fn compute_union() -> Value {
    let me = self_node();
    let mut origins = vec![local()];
    for p in crate::fabric_dispatch::peers() {
        if p.id.eq_ignore_ascii_case(&me) {
            continue;
        }
        origins.push(peer_view(&p));
    }
    let with_rows = origins.iter().filter(|o| o.get("rows_available") == Some(&json!(true))).count();
    json!({
        "origins": origins,
        "totals": {
            "origins": origins.len(),
            "origins_with_rows": with_rows,
            "origins_with_header_only": origins.iter().filter(|o| o.get("kind") == Some(&json!("block_header_only"))).count(),
            "origins_without_ledger": origins.iter().filter(|o| o.get("kind") == Some(&json!("no_ledger_route"))).count(),
        },
        "comparability": {
            "comparable": false,
            "why": "one node exposes rows, one exposes a block header, one answers with a catch-all and one has no \
                    ledger surface. Selecting one journal as \"the\" ledger would be picking a truth, not computing one",
            "needs": [
                "a rows endpoint per node (this module's GET /fabric/ledger/rows) so a union has records to union",
                "a shared row identity - the block index and the council record id are unrelated counters",
                "a clock basis per node: ts here is UTC ISO-8601 for events and unix seconds for council records",
            ],
        },
        "basis": "every number above is read at request time from the node that owns it; the only rows verified in this \
                  process are this node's",
        "checked_at": SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0),
    })
}

/// `GET /fabric/ledger` - the union view, cached for 30 s because scanning 39k linked rows is not free.
pub fn union() -> Value {
    let mut guard = match CACHE.lock() {
        Ok(g) => g,
        Err(p) => p.into_inner(),
    };
    if let Some((at, v)) = guard.as_ref() {
        if at.elapsed() < CACHE_TTL {
            return v.clone();
        }
    }
    let v = compute_union();
    *guard = Some((Instant::now(), v.clone()));
    v
}

/// `GET /fabric/ledger/rows?limit=N&since=ID` - this node's own records, with provenance per row.
pub fn rows(limit: usize, since: Option<i64>) -> Value {
    let store_path = repo(COUNCIL_LEDGER_REL);
    let text = match std::fs::read_to_string(&store_path) {
        Ok(t) => t,
        Err(e) => {
            return json!({
                "origin": self_node(),
                "status": "UNAVAILABLE",
                "store": {"path": store_path, "present": false},
                "error": format!("read: {e}"),
                // A peer reading zero rows must be able to tell "no rows" from "no store on this node".
                "why": "this node has no council ledger store at that path (measured on the field laptop: its records                         live in swarm_v2_artifacts/*.jsonl instead), so zero rows is an absent store, not an empty one",
                "rows": [],
                "count": 0,
            })
        }
    };
    let arr: Vec<Value> = serde_json::from_str::<Value>(&text)
        .ok()
        .and_then(|v| v.as_array().cloned())
        .unwrap_or_default();
    let mut picked: Vec<Value> = arr
        .into_iter()
        .filter(|r| since.map_or(true, |s| r.get("id").and_then(|i| i.as_i64()).unwrap_or(0) > s))
        .rev()
        .take(limit.clamp(1, 500))
        .map(|r| {
            json!({
                "origin": self_node(),
                "id": r.get("id"),
                "timestamp": r.get("timestamp"),
                "category": r.get("category"),
                "consensus_reached": r.get("consensus_reached"),
                "deliberation_mode": r.get("deliberation_mode"),
                "provenance": "read from this node's data/council_ledger.json; no per-record hash exists in this store, \
                               so the row is attributable to the node and to its id, not to a chain link",
            })
        })
        .collect();
    picked.reverse();
    json!({
        "origin": self_node(),
        "store": {"path": store_path, "present": true},
        "count": picked.len(),
        "rows": picked,
        "basis": "tail of the council ledger with provenance; peers may implement the same route and then a union has \
                  rows to union",
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn write_tmp(name: &str, lines: &[&str]) -> String {
        let p = std::env::temp_dir().join(name);
        std::fs::write(&p, lines.join("\n")).unwrap();
        p.to_string_lossy().to_string()
    }

    #[test]
    fn a_broken_link_is_found_and_named() {
        let ok = write_tmp(
            "trm_chain_ok.jsonl",
            &[
                r#"{"seq":1,"hash":"aa","prev_hash":"0x4D4F4E41440000010000000000000000"}"#,
                r#"{"seq":2,"hash":"bb","prev_hash":"aa"}"#,
                r#"{"seq":3,"hash":"cc","prev_hash":"bb"}"#,
            ],
        );
        let v = scan_chain(&ok);
        assert_eq!(v["linkage"]["breaks"], 0);
        assert_eq!(v["records"], 3);
        assert_eq!(v["seq_duplicates_or_out_of_order"], 0);

        let broken = write_tmp(
            "trm_chain_broken.jsonl",
            &[
                r#"{"seq":1,"hash":"aa","prev_hash":"genesis"}"#,
                r#"{"seq":2,"hash":"bb","prev_hash":"aa"}"#,
                r#"{"seq":3,"hash":"cc","prev_hash":"WRONG"}"#,
            ],
        );
        let b = scan_chain(&broken);
        assert_eq!(b["linkage"]["breaks"], 1);
        assert_eq!(b["linkage"]["first_break_seq"], 3);
    }

    #[test]
    fn a_torn_line_is_counted_not_silently_skipped() {
        let p = write_tmp(
            "trm_chain_torn.jsonl",
            &[r#"{"seq":1,"hash":"aa","prev_hash":"g"}"#, r#"{"seq":2,"hash":"bb""#],
        );
        let v = scan_chain(&p);
        assert_eq!(v["torn_lines"], 1);
        assert_eq!(v["records"], 1);
    }

    #[test]
    fn rows_are_attributable_and_never_claim_a_chain_link() {
        let r = rows(3, None);
        assert_eq!(r["origin"], "NODE-001");
        for row in r["rows"].as_array().unwrap() {
            assert_eq!(row["origin"], "NODE-001");
            assert!(row["provenance"].as_str().unwrap().contains("not to a chain link"));
        }
    }

    #[test]
    fn the_union_refuses_to_pretend_it_is_comparable() {
        let u = union();
        assert_eq!(u["comparability"]["comparable"], false);
        assert!(u["comparability"]["needs"].as_array().unwrap().len() >= 2);
        // this node's own leg must always be present, whatever the peers answer
        let origins = u["origins"].as_array().unwrap();
        assert!(origins.iter().any(|o| o["node"] == json!("NODE-001")));
    }
}

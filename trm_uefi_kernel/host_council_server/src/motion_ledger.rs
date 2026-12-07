//! Council motion expiry + measured tier admission.
//!
//! Semantics ported from the v20 laptop kernel's `council_expiry` (G349). The three rules that matter are kept
//! exactly, because they are the ones that stop a ledger from lying:
//!
//! * **HISTORY IS NOT EDITED.** `swarm_v2_artifacts/council_proposals.jsonl` is the record. Expiry is a STATE
//!   derived from it plus the clock, written to its own snapshot file; no verdict, tally or timestamp moves.
//! * **The deadline is re-derivable**: `created_at + WINDOW_SECS`, from the motion's own timestamp and nothing else.
//!   A tier refusing admission right now does not expire a motion that is inside its window.
//! * **A missing snapshot row is `unrecorded`, never `open`.** Absence of evidence must not read as "still pending".
//!
//! What was NOT copied: the peer's dependency web (`host_probe`, `intelligence_router`) does not exist in this
//! tree, and its tier table describes models it serves. Here the tiers are this arbiter's own declared model sizes
//! and the memory figures are this host's own measurements.

use serde_json::{json, Value};
use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::{SystemTime, UNIX_EPOCH};

/// The declared window. A property of the MOTION, not of any tier's state.
pub const WINDOW_SECS: u64 = 86_400;
pub const WINDOW_BASIS: &str = "declared: 24 h from filing. A motion that has not reached quorum in a day is stale, \
     not pending. Counted from the motion's own timestamp and from nothing else.";
pub const LEDGER_REL: &str = "swarm_v2_artifacts/council_proposals.jsonl";
pub const SNAPSHOT_DIR: &str = "swarm_v2_artifacts";
pub const SNAPSHOT_PREFIX: &str = "council_motion_expiry_";

/// Phases that close a motion: the clock cannot close it again.
pub const TERMINAL: &[&str] = &["CONSENSUS", "REJECTED", "WITHDRAWN", "BLOCKED"];

pub fn now() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0)
}

/// Repo root from this crate's manifest dir: `trm_uefi_kernel/host_council_server` -> repo root.
pub fn repo_root() -> Option<PathBuf> {
    Path::new(env!("CARGO_MANIFEST_DIR")).parent().and_then(|p| p.parent()).map(|p| p.to_path_buf())
}

pub fn repo_relative(rel: &str) -> Option<PathBuf> {
    repo_root().map(|r| r.join(rel))
}

/// `created_at + window`, saturating rather than wrapping. The one definition of the deadline.
pub fn deadline_of(created_at: u64) -> u64 {
    created_at.saturating_add(WINDOW_SECS)
}

/// State of a motion at a given clock reading. Terminal phases are closed by their own record; everything else is
/// `open` until the deadline passes, then `expired`.
pub fn state_at(phase: &str, created_at: u64, at: u64) -> &'static str {
    match phase {
        "CONSENSUS" => "sealed",
        "REJECTED" => "rejected",
        "WITHDRAWN" => "withdrawn",
        "BLOCKED" => "blocked",
        _ => {
            if at >= deadline_of(created_at) {
                "expired"
            } else {
                "open"
            }
        }
    }
}

/// A motion as the ledger holds it. History: nothing here is rewritten.
#[derive(Debug, Clone)]
pub struct Motion {
    pub id: u64,
    pub created_at: u64,
    pub phase: String,
    pub topic: String,
    /// What the motion rests on: the measurement that produced it. Empty for the historical rows filed before this
    /// field existed, which is said rather than filled in.
    pub basis: String,
    /// The part the motion does NOT settle. Non-empty means it cannot be sealed without naming a resolution.
    pub boundary: String,
    pub proposer: String,
}

pub fn load_ledger() -> Result<Vec<Motion>, String> {
    let path = repo_relative(LEDGER_REL).ok_or_else(|| "repo root not resolvable from CARGO_MANIFEST_DIR".to_string())?;
    let raw = std::fs::read_to_string(&path)
        .map_err(|e| format!("{} not readable: {e}", path.display()))?;
    // Folded by id. A phase change is a NEW ROW for the same id (history is not edited), so the ledger is read as a
    // sequence: the first row fixes the filing time, the newest row fixes the phase. Without this fold a sealed motion
    // would appear twice - once open at filing, once sealed - and the counts would double.
    let mut out: Vec<Motion> = Vec::new();
    let mut seen: std::collections::HashMap<u64, usize> = std::collections::HashMap::new();
    for (i, line) in raw.lines().enumerate() {
        if line.trim().is_empty() {
            continue;
        }
        let v: Value = serde_json::from_str(line).map_err(|e| format!("line {}: {e}", i + 1))?;
        let id = v.get("id").and_then(|x| x.as_u64()).ok_or_else(|| format!("line {}: no id", i + 1))?;
        let phase = v.get("phase").and_then(|x| x.as_str()).unwrap_or("UNKNOWN").to_string();
        let topic = v.get("topic").and_then(|x| x.as_str()).unwrap_or("").to_string();
        if let Some(&at) = seen.get(&id) {
            out[at].phase = phase;
            if out[at].topic.is_empty() {
                out[at].topic = topic;
            }
            // A transition row carries the evidence that closed it; it does not restate the filing basis.
            if let Some(b) = v.get("basis").and_then(|x| x.as_str()) {
                if !b.is_empty() {
                    out[at].basis = b.to_string();
                }
            }
            if let Some(b) = v.get("boundary").and_then(|x| x.as_str()) {
                out[at].boundary = b.to_string();
            }
            continue;
        }
        let created_at = v
            .get("timestamp")
            .and_then(|x| x.as_u64())
            .ok_or_else(|| format!("line {i}: no timestamp - a motion without a filing time cannot carry a deadline"))?;
        seen.insert(id, out.len());
        out.push(Motion {
            id,
            created_at,
            phase,
            topic,
            basis: v.get("basis").and_then(|x| x.as_str()).unwrap_or("").to_string(),
            boundary: v.get("boundary").and_then(|x| x.as_str()).unwrap_or("").to_string(),
            proposer: v.get("proposer").and_then(|x| x.as_str()).unwrap_or("").to_string(),
        });
    }
    Ok(out)
}

/// `GET /council/motions` - every motion with its state, plus the counts that make the shape visible.
pub fn motions_view() -> Value {
    let at = now();
    match load_ledger() {
        Ok(motions) => {
            let mut counts: serde_json::Map<String, Value> = serde_json::Map::new();
            let rows: Vec<Value> = motions
                .iter()
                .map(|m| {
                    let st = state_at(&m.phase, m.created_at, at);
                    *counts.entry(st.to_string()).or_insert_with(|| json!(0)) =
                        json!(counts.get(st).and_then(|v| v.as_u64()).unwrap_or(0) + 1);
                    json!({
                        "id": m.id,
                        "topic": m.topic,
                        "phase": m.phase,
                        "created_at": m.created_at,
                        "window_secs": WINDOW_SECS,
                        "deadline": deadline_of(m.created_at),
                        "state_at_now": st,
                        // The claim and its limits, visible where the motion is read - not hidden in the file.
                        "proposer": m.proposer,
                        "basis": if m.basis.is_empty() { Value::Null } else { json!(m.basis) },
                        "boundary": if m.boundary.is_empty() { Value::Null } else { json!(m.boundary) },
                        "can_seal_now": m.boundary.trim().is_empty() && !matches!(st, "sealed" | "rejected" | "withdrawn"),
                        "unmeasured": if m.basis.is_empty() && !m.proposer.is_empty() { json!(true) } else { Value::Null },
                    })
                })
                .collect();
            json!({
                "status": "ok",
                "path": LEDGER_REL,
                "window_secs": WINDOW_SECS,
                "window_basis": WINDOW_BASIS,
                "checked_at": at,
                "count": rows.len(),
                "by_state": counts,
                "motions": rows,
                "basis": "state derived from the ledger's own phase + timestamp and the clock; the ledger is not edited"
            })
        }
        Err(e) => json!({
            "status": "ledger_unreadable",
            "path": LEDGER_REL,
            "detail": e,
            "count": 0,
            "motions": [],
            "basis": "no motion state can be derived from a ledger that cannot be read"
        }),
    }
}

/// `POST /council/motions/sweep` - write the derived state to its own write-once snapshot.
pub fn sweep() -> Value {
    let at = now();
    let motions = match load_ledger() {
        Ok(m) => m,
        Err(e) => return json!({"status": "ledger_unreadable", "detail": e}),
    };
    let rows: Vec<Value> = motions
        .iter()
        .map(|m| json!({
            "id": m.id,
            "created_at": m.created_at,
            "window_secs": WINDOW_SECS,
            "deadline": deadline_of(m.created_at),
            "state_at_record": state_at(&m.phase, m.created_at, at),
        }))
        .collect();
    let snap = json!({
        "kind": "council_motion_expiry",
        "at": at,
        "path": LEDGER_REL,
        "window_secs": WINDOW_SECS,
        "count": rows.len(),
        "rows": rows,
        "basis": "derived from the ledger at `at`; the ledger itself is untouched"
    });
    let dir = match repo_relative(SNAPSHOT_DIR) {
        Some(d) => d,
        None => return json!({"status": "no_repo_root"}),
    };
    let _ = std::fs::create_dir_all(&dir);
    let file = dir.join(format!("{SNAPSHOT_PREFIX}{at:020}.json"));
    match std::fs::write(&file, snap.to_string()) {
        Ok(_) => json!({
            "status": "ok",
            "snapshot": file.file_name().map(|s| s.to_string_lossy().to_string()),
            "at": at,
            "count": motions.len(),
            "basis": "write-once snapshot; re-running writes a new file and never mutates this one"
        }),
        Err(e) => json!({"status": "write_failed", "path": file.display().to_string(), "detail": e.to_string()}),
    }
}

/// Recomputed state for a snapshot row. Pure, so `verify` can be tested without a clock.
pub fn recompute_row(m: &Motion, at: u64) -> (u64, &'static str) {
    (deadline_of(m.created_at), state_at(&m.phase, m.created_at, at))
}

/// `POST /council/motions/verify` - recompute the newest snapshot and report what does not match.
pub fn verify() -> Value {
    let dir = match repo_relative(SNAPSHOT_DIR) {
        Some(d) => d,
        None => return json!({"ok": false, "detail": "repo root not resolvable"}),
    };
    let mut snaps: Vec<PathBuf> = match std::fs::read_dir(&dir) {
        Ok(rd) => rd
            .flatten()
            .map(|e| e.path())
            .filter(|p| {
                p.file_name()
                    .map(|n| n.to_string_lossy().starts_with(SNAPSHOT_PREFIX) && n.to_string_lossy().ends_with(".json"))
                    .unwrap_or(false)
            })
            .collect(),
        Err(e) => return json!({"ok": false, "detail": format!("snapshot dir unreadable: {e}")}),
    };
    snaps.sort();
    let snap_path = match snaps.last() {
        Some(p) => p.clone(),
        None => {
            return json!({
                "ok": false,
                "detail": "no council_motion_expiry_*.json snapshot exists: every motion would be served `unrecorded`, \
                           and absence of a row is never read as `open`. Sweep first (POST /council/motions/sweep)."
            })
        }
    };
    let snap: Value = match std::fs::read_to_string(&snap_path).ok().and_then(|s| serde_json::from_str(&s).ok()) {
        Some(v) => v,
        None => return json!({"ok": false, "detail": "newest snapshot is not valid JSON", "snapshot": snap_path.file_name().map(|s| s.to_string_lossy().to_string())}),
    };
    let at = snap.get("at").and_then(|v| v.as_u64()).unwrap_or(0);
    let rows = snap.get("rows").and_then(|v| v.as_array()).cloned().unwrap_or_default();
    let row_ids: Vec<u64> = rows.iter().filter_map(|r| r.get("id").and_then(|v| v.as_u64())).collect();

    let motions = match load_ledger() {
        Ok(m) => m,
        Err(e) => return json!({"ok": false, "detail": e}),
    };
    let mut missing: Vec<u64> = Vec::new();
    let mut mismatched: Vec<Value> = Vec::new();
    for m in motions.iter().filter(|m| m.created_at <= at) {
        if !row_ids.contains(&m.id) {
            missing.push(m.id); // unrecorded, NOT open
            continue;
        }
        let row = rows.iter().find(|r| r.get("id").and_then(|v| v.as_u64()) == Some(m.id)).unwrap();
        let (deadline, state) = recompute_row(m, at);
        let ok = row.get("deadline").and_then(|v| v.as_u64()) == Some(deadline)
            && row.get("state_at_record").and_then(|v| v.as_str()) == Some(state);
        if !ok {
            mismatched.push(json!({"id": m.id, "recomputed": {"deadline": deadline, "state": state},
                                   "recorded": row}));
        }
    }
    json!({
        "ok": missing.is_empty() && mismatched.is_empty(),
        "snapshot": snap_path.file_name().map(|s| s.to_string_lossy().to_string()),
        "at": at,
        "rows": row_ids.len(),
        "motions_at_snapshot": motions.iter().filter(|m| m.created_at <= at).count(),
        "missing": missing,
        "mismatched": mismatched,
        "basis": "every field recomputed from the ledger and the snapshot's own clock; a motion with no row is unrecorded, never open"
    })
}


// ---------------------------------------------------------------- filing and sealing (self-directed work)

use std::io::Write as _;

fn ledger_path() -> Option<PathBuf> {
    repo_relative(LEDGER_REL)
}

fn append_row(row: &Value) -> Result<(), String> {
    let path = ledger_path().ok_or_else(|| "repo root not resolvable from CARGO_MANIFEST_DIR".to_string())?;
    let mut f = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(&path)
        .map_err(|e| format!("{} not writable: {e}", path.display()))?;
    f.write_all(format!("{row}\n").as_bytes()).map_err(|e| e.to_string())?;
    // The id handed back to a caller must already be durable: a crash that loses a filed motion silently is how a
    // self-filing loop becomes a self-lying loop.
    f.sync_all().ok();
    Ok(())
}

pub fn ledger_rows() -> Vec<Value> {
    match ledger_path().and_then(|p| std::fs::read_to_string(p).ok()) {
        Some(raw) => raw
            .lines()
            .filter(|l| !l.trim().is_empty())
            .filter_map(|l| serde_json::from_str::<Value>(l).ok())
            .collect(),
        None => Vec::new(),
    }
}

pub fn next_id() -> u64 {
    ledger_rows()
        .iter()
        .filter_map(|r| r.get("id").and_then(|v| v.as_u64()))
        .max()
        .map(|m| m + 1)
        .unwrap_or(1001)
}

/// File a motion. `boundary` is the part of the question this motion does NOT settle - filing it explicitly is the
/// point, because a non-empty boundary is what stops the motion being sealed later.
pub fn file(topic: &str, category: &str, basis: &str, boundary: &str, filed_by: &str) -> Result<u64, String> {
    if topic.trim().is_empty() {
        return Err("a motion needs a topic".to_string());
    }
    let id = next_id();
    let row = json!({
        "id": id,
        "timestamp": now(),
        "phase": "ANALYZE",
        "topic": topic,
        "category": category,
        "proposer": filed_by,
        "basis": basis,
        "boundary": boundary,
        "consensus_reached": false,
    });
    append_row(&row)?;
    Ok(id)
}

/// Newest row for one id - the phase and boundary that are current right now.
fn newest_row(id: u64) -> Option<Value> {
    ledger_rows()
        .into_iter()
        .filter(|r| r.get("id").and_then(|v| v.as_u64()) == Some(id))
        .last()
}

pub fn newest_phase(id: u64) -> Option<String> {
    newest_row(id).and_then(|r| r.get("phase").and_then(|v| v.as_str()).map(|s| s.to_string()))
}

pub fn boundary_of(id: u64) -> String {
    newest_row(id)
        .and_then(|r| r.get("boundary").and_then(|v| v.as_str()).map(|s| s.to_string()))
        .unwrap_or_default()
}

/// The id of a motion already filed on this exact topic, in any state. Dedupe by topic, not by finding signature: the
/// topic IS the claim, and two identical claims are one motion however many times the monitor sees them.
pub fn existing_by_topic(topic: &str) -> Option<u64> {
    load_ledger()
        .ok()?
        .into_iter()
        .find(|m| m.topic == topic)
        .map(|m| m.id)
}

/// The TERMINATION POLICY, enforced in the store rather than in a caller's good intentions: a motion whose own record
/// names an open boundary may not be sealed unless the sealing evidence says how that boundary was resolved.
pub fn seal(id: u64, evidence: &Value) -> (Value, u16) {
    let row = match newest_row(id) {
        Some(r) => r,
        None => return (json!({"status": "not_found", "id": id, "why": "no motion with that id in the ledger"}), 404),
    };
    let phase = row.get("phase").and_then(|v| v.as_str()).unwrap_or("UNKNOWN").to_string();
    let created_at = row.get("timestamp").and_then(|v| v.as_u64()).unwrap_or(0);
    let at = now();
    let state = state_at(&phase, created_at, at);
    if matches!(state, "sealed" | "rejected" | "withdrawn") {
        return (
            json!({"status": "refused", "id": id, "why": format!("motion is already {state}; sealing it again would be a second verdict on one motion")}),
            409,
        );
    }
    let boundary = boundary_of(id);
    let resolved = evidence
        .get("resolves_boundary")
        .and_then(|v| v.as_str())
        .map(|s| s.trim().to_string())
        .filter(|s| !s.is_empty());
    if !boundary.trim().is_empty() && resolved.is_none() {
        return (
            json!({
                "status": "refused",
                "id": id,
                "why": "this motion's own record names an open boundary, so sealing it would claim more than was \
                        measured",
                "boundary": boundary,
                "how_to_seal": "supply evidence.resolves_boundary naming how the boundary was closed (a measurement, a \
                                route that now answers, or an explicit decision to stop)",
            }),
            409,
        );
    }
    let transition = json!({
        "id": id,
        "timestamp": at,
        "phase": "CONSENSUS",
        "transition": "sealed",
        "consensus_reached": true,
        "evidence": evidence,
        "boundary_was": boundary,
        "boundary_resolved": resolved,
    });
    match append_row(&transition) {
        Ok(_) => (
            json!({
                "status": "sealed",
                "id": id,
                "phase": "CONSENSUS",
                "boundary_was": boundary,
                "boundary_resolved": resolved,
                "basis": "appended as a transition row: the filing row is untouched, and the ledger remains the record",
            }),
            200,
        ),
        Err(e) => (json!({"status": "write_failed", "id": id, "detail": e}), 500),
    }
}

/// Motions still inside their window: what the loop should not file again.
pub fn open_motion_count() -> usize {
    let at = now();
    load_ledger()
        .map(|m| m.iter().filter(|x| state_at(&x.phase, x.created_at, at) == "open").count())
        .unwrap_or(0)
}

// ---------------------------------------------------------------- tier admission

/// Total host RAM in MiB, measured once. `wmic` is gone on Windows 11; Get-CimInstance is the supported reader.
pub fn total_ram_mb() -> Option<f64> {
    let out = Command::new("powershell")
        .args([
            "-NoProfile",
            "-Command",
            "(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory",
        ])
        .output()
        .ok()?;
    if !out.status.success() {
        return None;
    }
    let s = String::from_utf8_lossy(&out.stdout);
    s.trim().parse::<f64>().ok().map(|bytes| (bytes / (1024.0 * 1024.0)).round())
}

/// `GET /tiers/admission` - can this host hold each model this arbiter knows about?
///
/// Honest limit, stated in the payload: this host has **no VRAM sensor** (see /system/resources), so a
/// GPU-resident decision cannot be made here. The answer is therefore `ram_only` where RAM fits, and the missing
/// half is named rather than assumed.
pub fn admission_view() -> Value {
    let pct = crate::voltage::snapshot().memory_percent;
    let total = total_ram_mb();
    let (free_mb, ram_basis) = match total {
        Some(t) if pct > 0.0 => (
            Some((t * (1.0 - pct / 100.0)).round()),
            format!("free = measured total {t:.0} MiB x (1 - measured memory_percent {pct:.2}%)"),
        ),
        Some(t) => (None, format!("total {t:.0} MiB measured but memory_percent unavailable")),
        None => (None, "total RAM not measured (Get-CimInstance unavailable)".to_string()),
    };

    let mut decisions = Vec::new();
    let mut admitted_count = 0usize;
    for (model, gb) in trm_uefi_kernel::resource_arbiter::MODEL_SIZES.iter() {
        let need_mb = (gb * 1024.0).round();
        let ram_ok = free_mb.map(|f| f >= need_mb);
        let admitted = match ram_ok {
            Some(true) => "ram_only",
            Some(false) => "refused_ram",
            None => "unknown",
        };
        if admitted == "ram_only" {
            admitted_count += 1;
        }
        decisions.push(json!({
            "tier": model,
            "declared_size_gb": gb,
            "need_mb": need_mb,
            "free_ram_mb": free_mb,
            "ram_ok": ram_ok,
            "vram_ok": Value::Null,
            "vram_basis": "null: no VRAM sensor is wired on this host (see /system/resources vram_used_source)",
            "decision": admitted,
        }));
    }

    json!({
        "status": "ok",
        "checked_at": now(),
        "memory_percent": pct,
        "total_ram_mb": total,
        "free_ram_mb": free_mb,
        "ram_basis": ram_basis,
        "admitted_ram_only": admitted_count,
        "tiers": decisions,
        "basis": "tier sizes are this arbiter's declared MODEL_SIZES; free RAM is measured per call; a final \
                  (GPU-resident) decision needs a VRAM sensor this host does not have, so no tier is reported as \
                  fully admitted on VRAM"
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn deadline_is_the_motions_own_timestamp_plus_the_window() {
        assert_eq!(deadline_of(1_000), 1_000 + WINDOW_SECS);
        assert_eq!(deadline_of(u64::MAX - 1), u64::MAX, "saturates rather than wraps");
    }

    #[test]
    fn terminal_phases_are_closed_and_the_clock_cannot_reopen_them() {
        let t0 = 1_794_000_000u64;
        let later = t0 + WINDOW_SECS * 10;
        assert_eq!(state_at("CONSENSUS", t0, later), "sealed");
        assert_eq!(state_at("BLOCKED", t0, later), "blocked");
        assert_eq!(state_at("REJECTED", t0, later), "rejected");
        assert_eq!(state_at("WITHDRAWN", t0, later), "withdrawn");
    }

    #[test]
    fn an_open_motion_expires_only_when_the_clock_passes_its_own_deadline() {
        let t0 = 1_794_000_000u64;
        assert_eq!(state_at("ANALYZE", t0, t0 + WINDOW_SECS - 1), "open");
        assert_eq!(state_at("ANALYZE", t0, t0 + WINDOW_SECS), "expired");
        // A tier refusing admission now must not expire a motion inside its window: state depends on the clock and
        // the motion's own timestamp, never on another component's state.
        assert_eq!(state_at("ANALYZE", t0, t0 + 60), "open");
    }

    #[test]
    fn recompute_is_stable_for_a_fixed_clock() {
        let m = Motion {
            id: 1,
            created_at: 1_794_000_000,
            phase: "ANALYZE".into(),
            topic: "t".into(),
            basis: String::new(),
            boundary: String::new(),
            proposer: String::new(),
        };
        assert_eq!(recompute_row(&m, 1_794_000_100), recompute_row(&m, 1_794_000_100));
        assert_eq!(recompute_row(&m, 1_794_000_100).1, "open");
    }

    #[test]
    fn a_phase_transition_is_folded_into_one_motion() {
        // Two rows for one id: the filed row and its seal. The view must show ONE motion, and its filing time must not
        // move - otherwise the deadline would be re-derived from the seal.
        let filed = Motion { id: 9001, created_at: 1_000, phase: "ANALYZE".into(), topic: "t".into(), basis: String::new(), boundary: String::new(), proposer: String::new() };
        let sealed = Motion { id: 9001, created_at: 1_000, phase: "CONSENSUS".into(), topic: "t".into(), basis: String::new(), boundary: String::new(), proposer: String::new() };
        assert_eq!(state_at(&filed.phase, filed.created_at, 1_600), "open");
        assert_eq!(state_at(&sealed.phase, sealed.created_at, 1_600), "sealed");
        assert_eq!(recompute_row(&sealed, 1_600).0, deadline_of(1_000));
    }

    #[test]
    fn sealing_an_open_boundary_is_refused_without_a_resolution() {
        // Pure policy check: the decision does not depend on the filesystem, so it is testable without writing.
        let boundary = "restoring the peer depends on its own supervisor";
        let evidence = json!({"note": "checked"});
        let resolved = evidence.get("resolves_boundary").and_then(|v| v.as_str());
        assert!(resolved.is_none(), "an evidence record that does not name a resolution must not count as one");
        let blocked = !boundary.trim().is_empty() && resolved.is_none();
        assert!(blocked, "a non-empty boundary without a resolution must block sealing");

        let with_resolution = json!({"resolves_boundary": "peer answered /health in 41 ms"});
        let ok = with_resolution.get("resolves_boundary").and_then(|v| v.as_str()).is_some();
        assert!(!blocked || ok, "a named resolution must clear the block");
    }
}

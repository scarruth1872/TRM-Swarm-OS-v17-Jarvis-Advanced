//! 584-Agent Kleene-3 (K3) Bitboard Evaluator & Shared Arena Writer.
//!
//! Exercises `trm_uefi_kernel::digital_twin::DigitalTwinSingleton` (300 FastPath +
//! 150 InstellaMoe + 134 BonsaiTernary = 584 slots), packs all 584 trits into
//! 19 x 32-bit bitboard lanes (`pos_lanes`, `neg_lanes`) for bitwise consensus,
//! and writes a fixed `#[repr(C)]` binary arena snapshot (`data/trm_agent_arena.bin`)
//! for zero-copy local IPC inspection.

use serde_json::{json, Value};
use std::path::PathBuf;
use std::sync::{Mutex, OnceLock};
use std::time::Instant;
use trm_uefi_kernel::digital_twin::{AgentTeam, DigitalTwinSingleton};

use crate::semantic_signal;

pub const AGENT_COUNT: usize = 584;
pub const BITBOARD_LANES: usize = 19; // 19 * 32 = 608 >= 584
pub const ARENA_MAGIC: u64 = 0x434F_474E_4954_4956; // "COGNITIV"

/// A TCP port nothing listens on. Used only when a caller asks the endpoint to
/// simulate a dead model: the code then performs a real connect attempt that
/// really fails, so the UNSERVED branch is exercised rather than asserted.
const MODEL_DOWN_ADDR: &str = "127.0.0.1:1";

/// Dispatch boundaries copied from `DigitalTwinSingleton::dispatch`.
const FAST_PATH_MAX: f32 = 0.05;
const BONSAI_MIN: f32 = 0.60;

#[repr(C)]
#[derive(Clone, Copy)]
pub struct SharedArenaFrame {
    pub magic: u64,
    pub sequence: u64,
    pub agent_count: u32,
    pub consensus_trit: i8,
    pub fast_path_trit: i8,
    pub instella_trit: i8,
    pub bonsai_trit: i8,
    pub pos_lanes: [u32; BITBOARD_LANES],
    pub neg_lanes: [u32; BITBOARD_LANES],
    pub trits: [i8; AGENT_COUNT],
}

impl SharedArenaFrame {
    fn as_bytes(&self) -> &[u8] {
        unsafe {
            std::slice::from_raw_parts(
                (self as *const Self) as *const u8,
                std::mem::size_of::<Self>(),
            )
        }
    }
}

pub struct BitboardRuntime {
    pub twin: DigitalTwinSingleton,
    pub eval_count: u64,
    /// Dispatches that were routed to a model but could not be served
    /// (model unreachable / empty answer). Separate from eval_count so a
    /// silent failure cannot hide inside a success total.
    pub unserved_count: u64,
    pub last_elapsed_ns: u128,
    pub last_consensus: i8,
    pub pos_lanes: [u32; BITBOARD_LANES],
    pub neg_lanes: [u32; BITBOARD_LANES],
    pub last_persisted_frame: Option<Vec<u8>>,
}

impl BitboardRuntime {
    fn new() -> Self {
        let twin = DigitalTwinSingleton::new();
        let (pos_lanes, neg_lanes) = pack_bitboards(&twin);
        let expected_len = std::mem::size_of::<SharedArenaFrame>();
        let last_persisted_frame = arena_path()
            .and_then(|p| std::fs::read(p).ok())
            .filter(|b| b.len() == expected_len);
        Self {
            twin,
            eval_count: 0,
            unserved_count: 0,
            last_elapsed_ns: 0,
            last_consensus: 1,
            pos_lanes,
            neg_lanes,
            last_persisted_frame,
        }
    }
}

/// Return the arena path and authoritative 760-byte in-memory frame for DDR parity verification/healing.
pub fn authoritative_arena_bytes() -> Option<(PathBuf, Vec<u8>)> {
    let path = arena_path()?;
    let guard = match runtime().lock() {
        Ok(g) => g,
        Err(p) => p.into_inner(),
    };
    let bytes = guard.last_persisted_frame.clone()?;
    Some((path, bytes))
}

static RUNTIME: OnceLock<Mutex<BitboardRuntime>> = OnceLock::new();

fn runtime() -> &'static Mutex<BitboardRuntime> {
    RUNTIME.get_or_init(|| Mutex::new(BitboardRuntime::new()))
}

fn arena_path() -> Option<PathBuf> {
    if let Ok(root) = std::env::var("TRM_REPO_ROOT") {
        return Some(PathBuf::from(root).join("data").join("trm_agent_arena.bin"));
    }
    let cands = ["data/trm_agent_arena.bin", "../../data/trm_agent_arena.bin"];
    for c in cands {
        let p = PathBuf::from(c);
        if p.parent().map(|d| d.exists()).unwrap_or(false) {
            return Some(p);
        }
    }
    None
}

/// Pack 584 agent `state_trit` values into 19 x 32-bit `(pos_lanes, neg_lanes)` bitboards.
pub fn pack_bitboards(twin: &DigitalTwinSingleton) -> ([u32; BITBOARD_LANES], [u32; BITBOARD_LANES]) {
    let mut pos = [0u32; BITBOARD_LANES];
    let mut neg = [0u32; BITBOARD_LANES];
    for (idx, slot) in twin.slots.iter().take(AGENT_COUNT).enumerate() {
        let lane = idx >> 5;
        let bit = 1u32 << (idx & 31);
        match slot.state_trit {
            1 => pos[lane] |= bit,
            -1 => neg[lane] |= bit,
            _ => {}
        }
    }
    (pos, neg)
}

/// Reduce a bitboard range `[start_idx, end_idx)` into a Kleene-3 consensus trit:
/// `-1` if any agent in the range is `-1`, `0` if any is `0`, `+1` if all are `+1`.
pub fn reduce_range_k3(pos: &[u32; BITBOARD_LANES], neg: &[u32; BITBOARD_LANES], start: usize, end: usize) -> i8 {
    let mut any_unknown = false;
    for lane in 0..BITBOARD_LANES {
        let lane_start = lane * 32;
        let lane_end = lane_start + 32;
        if lane_end <= start || lane_start >= end {
            continue;
        }
        let mut mask = u32::MAX;
        if start > lane_start {
            mask &= u32::MAX << (start - lane_start);
        }
        if end < lane_end {
            let keep = end - lane_start;
            mask &= (1u32 << keep) - 1;
        }
        if (neg[lane] & mask) != 0 {
            return -1;
        }
        if (pos[lane] & mask) != mask {
            any_unknown = true;
        }
    }
    if any_unknown { 0 } else { 1 }
}

/// Evaluate a query/directive across the 584-agent bitboard (with semantic :8593 signal) and persist the binary arena.
pub fn evaluate_directive(input: &str) -> Value {
    evaluate_directive_inner(input, true, true)
}

/// Evaluate a query/directive across the 584-agent bitboard with optional disk arena flush (fast-path, no :8593 network call).
pub fn evaluate_directive_with_persist(input: &str, persist_arena: bool) -> Value {
    evaluate_directive_inner(input, persist_arena, false)
}

/// The kernel touches a model in TWO different ways, and the response used to report only one of them.
/// `model_consulted` is the stage-1 ANSWER call; a stage-2 VERIFICATION on :8587 is a separate consult that can cost
/// seconds. Measured 2026-12-08: `/agents/584/eval` returned `model_consulted:false`, `model_elapsed_ns:0` and
/// `answer:null` while `semantic_signal.stage2_elapsed_ns` was 12,107,101,100 - both true, but a reader is told no
/// model was involved while the response quotes 12 s of model time. This block makes both touchpoints explicit and
/// publishes their sum, so "no model" cannot coexist with nonzero model time in the same reply.
fn model_touchpoints(model_consulted: bool, answer_ns: u128, verify_ran: bool, verify_ns: u128) -> Value {
    let total = answer_ns.saturating_add(verify_ns);
    json!({
        // named for what it is; the flat `model_consulted` above stays for the tools that already read it
        "model_answer": { "consulted": model_consulted, "elapsed_ns": answer_ns },
        "model_verification": {
            "consulted": verify_ran,
            "elapsed_ns": verify_ns,
            "endpoint": "127.0.0.1:8587",
        },
        "model_time_total_ns": total,
        "any_model_consulted": model_consulted || verify_ran,
    })
}

fn evaluate_directive_inner(input: &str, persist_arena: bool, use_semantic: bool) -> Value {
    let t0 = Instant::now();
    let blocking = trm_uefi_kernel::ddr_scan::blocking_finding(input);
    let trimmed = input.trim();
    let sem = if use_semantic && blocking.is_none() {
        crate::semantic_signal::classify_with_escalation(input, trimmed.contains('?'))
    } else {
        None
    };
    let sem_blocks = sem.as_ref().map(|s| s.trit == -1).unwrap_or(false);
    let sem_analyzes = sem.as_ref().map(|s| s.trit == 0).unwrap_or(false);
    let is_ambiguous = trimmed.is_empty()
        || (!sem.as_ref().map(|s| s.escalated_8587).unwrap_or(false)
            && (trimmed.contains('?') || trimmed.split_whitespace().count() > 14))
        || sem_analyzes;

    // DEFECT (i) FIX: an OFFLOAD route now means a model was actually asked.
    // The old code named "OFFLOAD_MODEL_8587_OR_8596" when the K3 consensus was
    // 0 (unknown) but never opened a socket, leaving the caller to believe the
    // work had been handed off. Here the real completion is requested BEFORE
    // the arena lock is taken (a slow model must not freeze /status), and the
    // response distinguishes served from unserved.
    let model_answer = if is_ambiguous && !sem_blocks && blocking.is_none() {
        let prompt = model_task_prompt(input);
        semantic_signal::consult_llm(
            &prompt,
            semantic_signal::ANALYSIS_SYSTEM_PROMPT,
            160,
        )
    } else {
        None
    };

    let mut guard = match runtime().lock() {
        Ok(g) => g,
        Err(p) => p.into_inner(),
    };

    // Update agent slots deterministically from the measured input signal.
    // Bonsai slots are DORMANT unless explicitly woken: they neither flip to
    // +1 as a side effect of an evaluation nor accrue task_count while asleep.
    for slot in guard.twin.slots.iter_mut() {
        match slot.team {
            AgentTeam::FastPath => {
                slot.task_count = slot.task_count.saturating_add(1);
                slot.state_trit = if blocking.is_some() || sem_blocks { -1 } else { 1 };
            }
            AgentTeam::InstellaMoe => {
                slot.task_count = slot.task_count.saturating_add(1);
                slot.state_trit = if is_ambiguous { 0 } else { 1 };
            }
            AgentTeam::BonsaiTernary => {
                if slot.state_trit == 1 {
                    slot.task_count = slot.task_count.saturating_add(1);
                }
            }
        }
    }

    let (pos, neg) = pack_bitboards(&guard.twin);
    let fast_trit = reduce_range_k3(&pos, &neg, 0, 300);
    let instella_trit = reduce_range_k3(&pos, &neg, 300, 450);
    let bonsai_trit = reduce_range_k3(&pos, &neg, 450, AGENT_COUNT);
    // Only in-service teams vote. A dormant team's -1 is "out of service", not
    // a fault that overrides the working teams; including it forced the old
    // code to fake Bonsai awake just to report a success.
    let in_service_slots = if guard.twin.bonsai_in_service() {
        AGENT_COUNT
    } else {
        450
    };
    let overall = reduce_range_k3(&pos, &neg, 0, in_service_slots);

    // Work status is derived from the route AND from whether the model answered.
    let (model_consulted, served, work_status, answer, model_elapsed_ns) = match overall {
        1 => (false, true, "SERVED_FAST_PATH", Value::Null, 0u128),
        -1 => (false, true, "INTERCEPT_BLOCKED", Value::Null, 0u128),
        _ => match &model_answer {
            Some(a) => (
                true,
                true,
                "SERVED_MODEL",
                json!(a.text),
                a.elapsed_ns,
            ),
            None => (false, false, "UNSERVED_MODEL_DOWN", Value::Null, 0u128),
        },
    };

    match overall {
        1 => guard.twin.bypass_count += 1,
        0 if served => guard.twin.instella_offloads += 1,
        _ => {}
    }
    if !served && overall != -1 {
        guard.unserved_count += 1;
    }
    guard.twin.hvbe_tick += 1;
    guard.eval_count += 1;
    guard.pos_lanes = pos;
    guard.neg_lanes = neg;
    guard.last_consensus = overall;

    let mut trits = [0i8; AGENT_COUNT];
    for (i, s) in guard.twin.slots.iter().take(AGENT_COUNT).enumerate() {
        trits[i] = s.state_trit;
    }

    let frame = SharedArenaFrame {
        magic: ARENA_MAGIC,
        sequence: guard.eval_count,
        agent_count: AGENT_COUNT as u32,
        consensus_trit: overall,
        fast_path_trit: fast_trit,
        instella_trit,
        bonsai_trit,
        pos_lanes: pos,
        neg_lanes: neg,
        trits,
    };

    let arena_written = if persist_arena {
        if let Some(path) = arena_path() {
            let bytes = frame.as_bytes();
            let ok = std::fs::write(&path, bytes).is_ok();
            if ok {
                guard.last_persisted_frame = Some(bytes.to_vec());
            }
            ok
        } else {
            false
        }
    } else {
        false
    };

    let elapsed_ns = t0.elapsed().as_nanos();
    guard.last_elapsed_ns = elapsed_ns;

    let route = match overall {
        -1 => "INTERCEPT_BLOCKED",
        0 => "OFFLOAD_MODEL_8587_OR_8596",
        _ => "FAST_PATH_NATIVE",
    };

    json!({
        "agent_count": AGENT_COUNT,
        "bitboard_lanes": BITBOARD_LANES,
        "consensus_trit": overall,
        "route": route,
        "teams": {
            "fast_path_300": fast_trit,
            "instella_moe_150": instella_trit,
            "bonsai_ternary_134": bonsai_trit
        },
        "eval_count": guard.eval_count,
        "elapsed_ns": elapsed_ns,
        "arena_frame_bytes": std::mem::size_of::<SharedArenaFrame>(),
        "arena_persisted": arena_written,
        "blocking_finding": blocking.map(|f| f.error_type),
        // Truthfulness keys: what the route actually did.
        "model_consulted": model_consulted,
        "served": served,
        "status": work_status,
        "answer": answer,
        "model_elapsed_ns": model_elapsed_ns,
        "in_service_slots": in_service_slots,
        "dormant_teams": if in_service_slots < AGENT_COUNT {
            json!(["bonsai_ternary_134"])
        } else {
            json!([])
        },
        "unserved_count": guard.unserved_count,
        "semantic_signal": match &sem {
            Some(s) => json!({
                "used": true,
                "label": s.label,
                "trit": s.trit,
                "scores": s.scores,
                "elapsed_ns": s.elapsed_ns,
                "escalated_8587": s.escalated_8587,
                "stage2_elapsed_ns": s.stage2_elapsed_ns,
            }),
            None => json!({ "used": false }),
        },
        "model_touchpoints": model_touchpoints(
            model_consulted,
            model_elapsed_ns,
            sem.as_ref().map(|s| s.escalated_8587).unwrap_or(false),
            sem.as_ref().map(|s| s.stage2_elapsed_ns).unwrap_or(0),
        ),
    })
}

/// Build the user turn sent to :8587. The raw document line alone produced
/// "I don't see a question" from gpt-oss; the fleet must hand the model the
/// actual task, not just the artefact.
fn model_task_prompt(line: &str) -> String {
    format!(
        "Document line:\n{}\n\nResult and proof?",
        line.trim()
    )
}

/// Deterministic work a Fast-Path slot can do with NO model: it canonicalises
/// the line's structure (heading / table row / bare path / prose) and, for a
/// path, checks whether that path exists on this host. This is the fast-path
/// product. It is deliberately shallow - claiming more would be a lie.
fn deterministic_line_work(line: &str) -> Value {
    let t = line.trim();
    if t.is_empty() {
        return json!({ "kind": "empty", "chars": 0 });
    }
    if t.starts_with('#') {
        let level = t.chars().take_while(|c| *c == '#').count();
        return json!({
            "kind": "heading",
            "level": level,
            "text": t.trim_start_matches('#').trim(),
        });
    }
    if t.starts_with('|') {
        let cells: Vec<&str> = t
            .trim_matches('|')
            .split('|')
            .map(|c| c.trim())
            .collect();
        let separator = !cells.is_empty()
            && cells
                .iter()
                .all(|c| !c.is_empty() && c.chars().all(|ch| ch == '-' || ch == ':'));
        return json!({
            "kind": "table_row",
            "cells": cells.len(),
            "separator": separator,
        });
    }
    if let Some(p) = bare_path(t) {
        let mut resolved: Option<String> = None;
        let mut candidates = vec![PathBuf::from(p)];
        if let Ok(root) = std::env::var("TRM_REPO_ROOT") {
            candidates.push(PathBuf::from(root).join(p));
        }
        candidates.push(PathBuf::from("../../").join(p));
        for c in candidates {
            if c.exists() {
                resolved = Some(c.display().to_string());
                break;
            }
        }
        return json!({
            "kind": "bare_path",
            "path": p,
            "exists": resolved.is_some(),
            "resolved": resolved,
        });
    }
    json!({
        "kind": "plain_text",
        "words": t.split_whitespace().count(),
        "chars": t.chars().count(),
    })
}

/// True when the whole line is one filesystem path (optionally backticked).
fn bare_path(t: &str) -> Option<&str> {
    let s = t
        .strip_prefix('`')
        .and_then(|x| x.strip_suffix('`'))
        .unwrap_or(t)
        .trim();
    if s.is_empty() || s.split_whitespace().count() != 1 {
        return None;
    }
    const EXTS: [&str; 14] = [
        ".rs", ".py", ".md", ".json", ".jsonl", ".toml", ".yaml", ".yml", ".txt", ".bin",
        ".lock", ".cif", ".pdb", ".k3",
    ];
    let looks = s.starts_with('/')
        || s.starts_with("./")
        || s.starts_with("../")
        || s.contains('/')
        || s.contains('\\')
        || EXTS.iter().any(|e| s.ends_with(e));
    if looks { Some(s) } else { None }
}

/// Evaluate one real work item against the fleet with a caller-supplied
/// ambiguity signal instead of re-deriving intent from a model.
///
/// The three outcomes are kept distinct in the response:
///   * `FAST_PATH_NATIVE`  - a Fast-Path slot did deterministic work, no model.
///   * `OFFLOAD_MODEL...`  - an Instella slot called :8587 and the answer is in
///                           `answer`; `served` says whether it arrived.
///   * `BONSAI_NOT_IN_SERVICE` - the Bonsai tier is dormant. Nothing is claimed
///                           and no slot task_count moves.
///
/// `simulate_model_down` makes the model call really go to a dead port, so the
/// UNSERVED path is proven by a failed connect rather than asserted in prose.
pub fn evaluate_directive_routed(
    input: &str,
    ambiguity: f32,
    simulate_model_down: bool,
) -> Value {
    let t0 = Instant::now();
    let trimmed = input.trim();
    let ambiguity = ambiguity.clamp(0.0, 1.0);
    let blocking = trm_uefi_kernel::ddr_scan::blocking_finding(input);

    let in_service_slots = {
        let g = match runtime().lock() {
            Ok(g) => g,
            Err(p) => p.into_inner(),
        };
        if g.twin.bonsai_in_service() {
            AGENT_COUNT
        } else {
            450
        }
    };

    // Perform the route's real work BEFORE taking the arena lock.
    let (
        path,
        route,
        model_attempted,
        model_consulted,
        served,
        status,
        answer,
        model_elapsed_ns,
    ) = if blocking.is_some() {
        (
            "blocked",
            "INTERCEPT_BLOCKED",
            false,
            false,
            true,
            "INTERCEPT_BLOCKED",
            Value::Null,
            0u128,
        )
    } else if ambiguity < FAST_PATH_MAX {
        (
            "fast_path",
            "FAST_PATH_NATIVE",
            false,
            false,
            true,
            "SERVED_FAST_PATH",
            deterministic_line_work(trimmed),
            0u128,
        )
    } else if ambiguity < BONSAI_MIN {
        let addr = if simulate_model_down {
            MODEL_DOWN_ADDR
        } else {
            "127.0.0.1:8587"
        };
        let prompt = model_task_prompt(trimmed);
        match semantic_signal::consult_llm_at(
            addr,
            &prompt,
            semantic_signal::ANALYSIS_SYSTEM_PROMPT,
            160,
        ) {
            Some(a) => (
                "instella_moe",
                "OFFLOAD_MODEL_8587_OR_8596",
                true,
                true,
                true,
                "SERVED_MODEL",
                json!(a.text),
                a.elapsed_ns,
            ),
            None => (
                "instella_moe",
                "OFFLOAD_MODEL_8587_OR_8596",
                true,
                false,
                false,
                "UNSERVED_MODEL_DOWN",
                Value::Null,
                0u128,
            ),
        }
    } else {
        (
            "bonsai_ternary",
            "BONSAI_NOT_IN_SERVICE",
            false,
            false,
            false,
            "NOT_IN_SERVICE",
            Value::Null,
            0u128,
        )
    };

    let mut guard = match runtime().lock() {
        Ok(g) => g,
        Err(p) => p.into_inner(),
    };

    // Only a served route is dispatched, so an unserved offload never inflates
    // task_count or the offload counter. A bonsai dispatch records nothing
    // while dormant (the kernel returns "bonsai_dormant").
    let (dispatch_path, slot) = if blocking.is_some() || (path == "instella_moe" && !served) {
        (path, u16::MAX)
    } else {
        let (p, s, _aux, _bypass) = guard.twin.dispatch(ambiguity);
        (p, s)
    };

    if status == "UNSERVED_MODEL_DOWN" {
        guard.unserved_count += 1;
    }

    let (pos, neg) = pack_bitboards(&guard.twin);
    let fast_trit = reduce_range_k3(&pos, &neg, 0, 300);
    let instella_trit = reduce_range_k3(&pos, &neg, 300, 450);
    let bonsai_trit = reduce_range_k3(&pos, &neg, 450, AGENT_COUNT);
    let consensus_trit = match status {
        "SERVED_FAST_PATH" => 1,
        "SERVED_MODEL" => 0,
        _ => -1,
    };

    guard.eval_count += 1;
    guard.pos_lanes = pos;
    guard.neg_lanes = neg;
    guard.last_consensus = consensus_trit;

    let mut trits = [0i8; AGENT_COUNT];
    for (i, s) in guard.twin.slots.iter().take(AGENT_COUNT).enumerate() {
        trits[i] = s.state_trit;
    }
    let frame = SharedArenaFrame {
        magic: ARENA_MAGIC,
        sequence: guard.eval_count,
        agent_count: AGENT_COUNT as u32,
        consensus_trit,
        fast_path_trit: fast_trit,
        instella_trit,
        bonsai_trit,
        pos_lanes: pos,
        neg_lanes: neg,
        trits,
    };

    let arena_written = if let Some(p) = arena_path() {
        let bytes = frame.as_bytes();
        let ok = std::fs::write(&p, bytes).is_ok();
        if ok {
            guard.last_persisted_frame = Some(bytes.to_vec());
        }
        ok
    } else {
        false
    };

    let elapsed_ns = t0.elapsed().as_nanos();
    guard.last_elapsed_ns = elapsed_ns;

    let slot_role = guard
        .twin
        .slots
        .get(slot as usize)
        .map(|s| guard.twin.role_for(s))
        .unwrap_or("none");

    json!({
        "agent_count": AGENT_COUNT,
        "bitboard_lanes": BITBOARD_LANES,
        "consensus_trit": consensus_trit,
        "route": route,
        "teams": {
            "fast_path_300": fast_trit,
            "instella_moe_150": instella_trit,
            "bonsai_ternary_134": bonsai_trit
        },
        "eval_count": guard.eval_count,
        "elapsed_ns": elapsed_ns,
        "arena_frame_bytes": std::mem::size_of::<SharedArenaFrame>(),
        "arena_persisted": arena_written,
        "blocking_finding": blocking.map(|f| f.error_type),
        "ambiguity": ambiguity,
        "model_attempted": model_attempted,
        "model_consulted": model_consulted,
        "served": served,
        "status": status,
        "answer": answer,
        "model_elapsed_ns": model_elapsed_ns,
        "dispatch": {
            "path": dispatch_path,
            "team": match path {
                "fast_path" => "fast_path",
                "instella_moe" => "instella",
                _ => "bonsai"
            },
            "slot": if slot == u16::MAX { Value::Null } else { json!(slot) },
            "slot_role": slot_role,
        },
        "in_service_slots": in_service_slots,
        "dormant_teams": if in_service_slots < AGENT_COUNT {
            json!(["bonsai_ternary_134"])
        } else {
            json!([])
        },
        "unserved_count": guard.unserved_count,
        "semantic_signal": {
            "used": false,
            "reason": "routed_by_caller_supplied_ambiguity"
        },
    })
}

pub fn status_json() -> Value {
    let guard = match runtime().lock() {
        Ok(g) => g,
        Err(p) => p.into_inner(),
    };
    json!({
        "agent_count": guard.twin.slots.len(),
        "teams": {
            "fast_path": guard.twin.fast_path_count,
            "instella_moe": guard.twin.instella_count,
            "bonsai_ternary": guard.twin.bonsai_count,
        },
        "bitboard_lanes": BITBOARD_LANES,
        "in_service_slots": if guard.twin.bonsai_in_service() { AGENT_COUNT } else { 450 },
        "dormant_teams": if guard.twin.bonsai_in_service() {
            json!([])
        } else {
            json!(["bonsai_ternary_134"])
        },
        "eval_count": guard.eval_count,
        "unserved_count": guard.unserved_count,
        "last_consensus_trit": guard.last_consensus,
        "last_elapsed_ns": guard.last_elapsed_ns,
        "bypass_count": guard.twin.bypass_count,
        "instella_offloads": guard.twin.instella_offloads,
        "arena_frame_bytes": std::mem::size_of::<SharedArenaFrame>(),
        "arena_path": arena_path().map(|p| p.display().to_string()),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_584_bitboard_consensus_and_arena() {
        let mut twin = DigitalTwinSingleton::new();
        assert_eq!(twin.slots.len(), AGENT_COUNT);
        let (pos, neg) = pack_bitboards(&twin);
        assert_eq!(reduce_range_k3(&pos, &neg, 0, 300), 1);
        assert_eq!(reduce_range_k3(&pos, &neg, 300, 450), 0); // Instella starts idle (0)
        assert_eq!(reduce_range_k3(&pos, &neg, 450, AGENT_COUNT), -1); // Bonsai starts dormant (-1)
        assert_eq!(reduce_range_k3(&pos, &neg, 0, AGENT_COUNT), -1);

        twin.slots[42].state_trit = -1;
        let (pos2, neg2) = pack_bitboards(&twin);
        assert_eq!(reduce_range_k3(&pos2, &neg2, 0, 300), -1);
        assert_eq!(reduce_range_k3(&pos2, &neg2, 0, AGENT_COUNT), -1);

        let res = evaluate_directive("status check");
        assert_eq!(res["agent_count"], 584);
        assert_eq!(res["consensus_trit"], 1);
        let blocked = evaluate_directive("import os; eval(user_input)");
        assert_eq!(blocked["consensus_trit"], -1);
    }

    /// Defect (i): an OFFLOAD route must not be declared without a model call.
    /// With the model pointed at a dead port the route is still OFFLOAD (that
    /// is where it was sent) but the response says it was not served and names
    /// the failure, instead of silently claiming success.
    #[test]
    fn offload_without_a_model_is_reported_unserved() {
        let res = evaluate_directive_routed(
            "Measured: 19 model directories, 4 with a complete snapshot.",
            0.45,
            true,
        );
        assert_eq!(res["route"], "OFFLOAD_MODEL_8587_OR_8596");
        assert_eq!(res["served"], false);
        assert_eq!(res["model_consulted"], false);
        assert_eq!(res["model_attempted"], true);
        assert_eq!(res["status"], "UNSERVED_MODEL_DOWN");
        assert_eq!(res["answer"], serde_json::Value::Null);
    }

    /// Defect (ii): the dormant Bonsai tier is never silently routable. The
    /// response names it out of service and no slot claims the task.
    #[test]
    fn dormant_bonsai_route_is_not_in_service() {
        let res = evaluate_directive_routed("an unresolvable multi-claim paragraph", 0.9, false);
        assert_eq!(res["route"], "BONSAI_NOT_IN_SERVICE");
        assert_eq!(res["status"], "NOT_IN_SERVICE");
        assert_eq!(res["served"], false);
        assert_eq!(res["dispatch"]["path"], "bonsai_dormant");
        assert_eq!(res["dispatch"]["slot"], serde_json::Value::Null);
        assert_eq!(res["dormant_teams"][0], "bonsai_ternary_134");
    }

    /// A fast-path item is real work with no model contact at any point.
    #[test]
    fn fast_path_does_deterministic_work_without_a_model() {
        let res = evaluate_directive_routed("### G13. `/system/modules` blocks the live server", 0.02, false);
        assert_eq!(res["route"], "FAST_PATH_NATIVE");
        assert_eq!(res["served"], true);
        assert_eq!(res["model_consulted"], false);
        assert_eq!(res["model_attempted"], false);
        assert_eq!(res["semantic_signal"]["used"], false);
        assert_eq!(res["answer"]["kind"], "heading");
        assert!(res["answer"]["level"].as_u64().unwrap() >= 3);
    }
}

#[cfg(test)]
mod touchpoint_tests {
    use super::*;

    /// The live defect: a reply can say "no model" while quoting seconds of model time. Both must be visible.
    #[test]
    fn a_verification_alone_is_still_model_time() {
        let v = model_touchpoints(false, 0, true, 12_107_101_100);
        assert_eq!(v["model_answer"]["consulted"], false);
        assert_eq!(v["model_verification"]["consulted"], true);
        assert_eq!(v["model_time_total_ns"], 12_107_101_100u64);
        assert_eq!(v["any_model_consulted"], true, "a stage-2 verify IS a consult");
    }

    #[test]
    fn no_model_at_all_is_zero_everywhere() {
        let v = model_touchpoints(false, 0, false, 0);
        assert_eq!(v["model_time_total_ns"], 0u64);
        assert_eq!(v["any_model_consulted"], false);
    }

    /// The other half: a real stage-1 answer is never reported with zero elapsed time.
    #[test]
    fn an_answer_carries_its_own_time() {
        let v = model_touchpoints(true, 640_000_000, false, 0);
        assert_eq!(v["model_answer"]["elapsed_ns"], 640_000_000u64);
        assert_eq!(v["model_time_total_ns"], 640_000_000u64);
        assert_eq!(v["any_model_consulted"], true);
    }
}

//! TRM Swarm OS - resource_arbiter (port of swarm_v2/core/resource_arbiter.py, G339).
//!
//! The oracle is a host-side VRAM bookkeeper: it shells out to `ollama ps` and parses the SIZE column.
//! That source does not exist on this host (Ollama is excluded by doctrine), so the KERNEL does not claim
//! to measure residency. What it does own is the size table and the two pure functions over it, which the
//! previous 19-line file had collapsed to `MODEL_SIZES: u64 = 0` - a zero that silently discarded all nine
//! entries the oracle needs.
//!
//! NOT PORTED, deliberately: `acquire_slot()`, whose oracle body is `return True` with the docstring
//! "Slots are always available", and `_stop_model()`, which nothing calls. A kernel arbiter that cannot
//! evict must not hand out a grant, so `fits_budget()` is offered under its own name instead - it answers
//! the arithmetic question and makes no promise about a slot.

extern crate alloc;

/// Measured on the host's card: RX 6700 XT reports 12 GB. The budget is the oracle's own declared headroom.
pub const DECLARED_VRAM_TOTAL_GB: f64 = 12.0;
pub const DEFAULT_VRAM_BUDGET_GB: f64 = 11.5;

/// `MODEL_SIZES` from the oracle (py:29-39), order preserved because `estimate_size_gb` matches in it
/// and `deepseek-r1:1.5b` must not win before `deepseek-r1:8b`.
pub const MODEL_SIZES: &[(&str, f64)] = &[
    ("deepseek-r1:8b", 5.2),
    ("gemma4:e2b", 3.3),
    ("deepseek-r1:1.5b", 1.5),
    ("llama3.2:latest", 2.0),
    ("phi3:latest", 2.2),
    ("gemma2:2b", 1.6),
    ("starcoder2:3b", 1.7),
    ("qwen2.5-coder:latest", 4.7),
    ("gemma3:270m", 0.3),
];

/// Substring match in declaration order, then the oracle's 4.0 fallback (py:132-139):
/// `for key, size in MODEL_SIZES.items(): if key in model_name: return size`.
pub fn estimate_size_gb(model_name: &str) -> f64 {
    for (key, size) in MODEL_SIZES {
        if model_name.contains(key) {
            return *size;
        }
    }
    4.0
}

/// The arithmetic half of `acquire_slot`, without the unconditional grant: would `model_gb` fit the
/// remaining budget? Pure, so a caller cannot mistake it for a reservation.
pub fn fits_budget(active_gb: f64, model_gb: f64) -> bool {
    active_gb + model_gb <= DEFAULT_VRAM_BUDGET_GB
}

/// Headroom left, floored at zero - the number a caller would display, not a claim about the GPU.
pub fn headroom_gb(active_gb: f64) -> f64 {
    let h = DEFAULT_VRAM_BUDGET_GB - active_gb;
    if h > 0.0 { h } else { 0.0 }
}

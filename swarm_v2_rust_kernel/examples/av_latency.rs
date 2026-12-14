//! ActionVector dispatch latency harness — wires the kernel's EXISTING
//! `VoltageLLMNode::read_voltage_state` + `collapse_to_action` (src/lib.rs) into a
//! measured number, so the voltage doctrine's dispatch-latency claim stops being
//! paper-grade. No new math: loop the existing functions, time them, report.
//!
//! Usage: cargo run --release --example av_latency [ITERATIONS] [DIM]

// The crate's lib target is named `swarm_rust_kernel` (see Cargo.toml [lib]),
// which differs from the package name — use the lib name.
use swarm_rust_kernel::VoltageLLMNode;
use std::time::Instant;

fn main() {
    let iters: u64 = std::env::args().nth(1).and_then(|s| s.parse().ok()).unwrap_or(100_000);
    let dim: usize = std::env::args().nth(2).and_then(|s| s.parse().ok()).unwrap_or(512);

    let node = VoltageLLMNode::new("av_latency_harness", dim);
    // Deterministic input signal: no RNG, no IO — the harness measures dispatch, not randomness.
    let signal: Vec<f32> = (0..dim).map(|i| ((i as f32) * 0.01).sin() * 0.5).collect();

    // Warmup so the first call's allocator/JIT cost is not in the measurement.
    let mut last = node.read_voltage_state(&signal);
    let _ = node.collapse_to_action(&last);

    let t0 = Instant::now();
    let mut trit_sum = 0i64;
    let mut conf_sum = 0.0f64;
    for _ in 0..iters {
        let state = node.read_voltage_state(&signal);
        let av = node.collapse_to_action(&state);
        trit_sum += av.k3_trit as i64;
        conf_sum += av.confidence as f64;
        last = state;
    }
    let elapsed = t0.elapsed();
    let ns_per = elapsed.as_nanos() as f64 / iters as f64;

    println!("iterations:        {iters}");
    println!("dim:               {dim}");
    println!("total:             {:.3} ms", elapsed.as_secs_f64() * 1000.0);
    println!("ns_per_dispatch:   {ns_per:.3}");
    println!("us_per_dispatch:   {:.6}", ns_per / 1000.0);
    println!("trit_sum:          {trit_sum}");
    println!("mean_confidence:   {:.6}", conf_sum / iters as f64);
    println!("note:              paper_03 claims 0.18 us/ActionVector; this harness measures the current runtime");
}

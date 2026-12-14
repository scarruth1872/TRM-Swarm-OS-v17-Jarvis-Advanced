//! Real external evaluator for distilled variants — cycle-consistency score.
//!
//! This is the `--eval` harness referenced by `docs/DISTILL_PRODUCTION_RUNBOOK.md`
//! §3: a metric the platform can actually measure, replacing hash-derived test
//! scorers. It loads the variant's safetensors, runs encode → decode → re-encode
//! on a fixed deterministic token window, and scores the round-trip consistency:
//!
//!     cycle_loss = mean((encode(decode(encode(tokens))) - encode(tokens))^2)
//!     score      = 1 / (1 + cycle_loss)        (higher is better, bounded (0,1])
//!
//! Contract (matches `run_external_eval` in the kernel crate): the LAST float on
//! stdout is the score; `{variant}` is substituted with the variant's safetensors
//! path. Pure Rust, zero dependencies — builds anywhere `theta_ws` builds, on any
//! platform, for any theta-scale checkpoint (config-driven via `from_state_dict`).
//!
//! Usage:
//!   cargo run --release --example eval_variant -- <variant.safetensors>
//!   trm_swarm_boot distill -m MANIFEST --eval "path/to/eval_variant <path> {variant}"

use std::collections::BTreeMap;

fn main() {
    let args: Vec<String> = std::env::args().collect();
    if args.len() < 2 {
        eprintln!("usage: eval_variant <variant.safetensors>");
        std::process::exit(2);
    }
    let path = &args[1];
    let map: BTreeMap<String, theta_ws::Tensor> =
        theta_ws::read_safetensors(path).expect("read variant safetensors");
    let sd: theta_ws::StateDict = map.into_iter().collect();
    let net = theta_ws::ThetaNet::from_state_dict(&sd).expect("ThetaNet load");

    // Fixed deterministic tokens — the same pattern for every variant, so scores
    // are directly comparable. 4 windows of 256 floats; positions zero; signals
    // None (== the learned-null fallback, same as validation).
    let tokens: Vec<Vec<f32>> = (0..4usize)
        .map(|i| {
            (0..256usize)
                .map(|j| (((i * 256 + j) as f32) * 0.0137f32).sin() * 0.6f32)
                .collect()
        })
        .collect();
    let positions: Vec<(u32, u32)> = vec![(0, 0); 4];

    let z = net.encode(&tokens, &positions, None).expect("encode");
    let d = net.decode(&z, &positions, None, None).expect("decode");
    let z2 = net.encode(&d, &positions, None).expect("re-encode");

    let mut se = 0.0f64;
    let mut n = 0usize;
    for (a, b) in z.iter().zip(&z2) {
        for (x, y) in a.iter().zip(b) {
            se += (*x as f64 - *y as f64).powi(2);
            n += 1;
        }
    }
    let loss = (se / n as f64) as f32;
    let score = 1.0 / (1.0 + loss);
    // Last float on stdout wins the parser contract.
    println!("cycle_loss={loss:.6} score={score:.6}");
}

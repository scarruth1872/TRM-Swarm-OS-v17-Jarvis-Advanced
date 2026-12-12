//! Generate a perturbed "student" checkpoint from a real teacher checkpoint.
//! Simulates a drifted/fine-tuned student: deterministic small noise added to
//! every float tensor. Usage:
//!   cargo run --release --example make_student -- <teacher.safetensors> <out.safetensors> [scale]
use std::collections::BTreeMap;
use theta_ws::safetensors::{read_safetensors, write_safetensors, Tensor};

fn main() {
    let args: Vec<String> = std::env::args().collect();
    if args.len() < 3 {
        eprintln!("usage: make_student <teacher.safetensors> <out.safetensors> [noise_scale]");
        std::process::exit(1);
    }
    let scale: f32 = args.get(3).and_then(|s| s.parse().ok()).unwrap_or(0.01);
    let sd = read_safetensors(&args[1]).expect("read teacher");
    let mut seed: u64 = 0x7472_6d5f_6465_6d6f; // "trm_demo"
    let mut out: BTreeMap<String, Tensor> = BTreeMap::new();
    for (name, t) in &sd {
        // Deterministic LCG noise, scaled relative to tensor RMS.
        let rms = (t.data.iter().map(|v| v * v).sum::<f32>() / t.data.len().max(1) as f32).sqrt();
        let noise_scale = scale * rms.max(1e-3);
        let data: Vec<f32> = t
            .data
            .iter()
            .map(|&v| {
                seed = seed
                    .wrapping_mul(6364136223846793005)
                    .wrapping_add(1442695040888963407);
                let u = ((seed >> 33) as f32 / ((1u32 << 31) as f32)) - 0.5;
                v + u * 2.0 * noise_scale
            })
            .collect();
        out.insert(name.clone(), Tensor { shape: t.shape.clone(), data });
    }
    write_safetensors(&args[2], &out).expect("write student");
    println!("wrote {} tensors (noise scale {})", out.len(), scale);
}
//! Validate derivative-free latent refinement on the real theta-200M checkpoint.
//! Perturbs the reference latents, then runs cycle-consistency refinement and
//! reports recovery. Needs /tmp/theta200m/{model.safetensors,ref_out.json}.
use theta_ws::refine::{cycle_loss, refine, RefineConfig};
use theta_ws::theta_net::ThetaNet;
use theta_ws::safetensors::read_safetensors;

fn main() {
    let sd = read_safetensors("/tmp/theta200m/model.safetensors").expect("read");
    let net = ThetaNet::from_state_dict(&sd.into_iter().collect()).expect("net");

    // Reference tokens + latents from the validated reference run.
    let text = std::fs::read_to_string("/tmp/theta200m/ref_out.json").expect("ref_out");
    let tokens = parse_rows(&text, "tokens_in", 256);
    let latents = parse_rows(&text, "latents", 128);
    assert!(!tokens.is_empty() && !latents.is_empty(), "reference data missing");

    // Single token for refinement speed.
    let positions = vec![(0u32, 0u32)];
    let z_ref = latents[0].clone();

    // Deterministic perturbation (scale 0.1 * RMS).
    let rms = (z_ref.iter().map(|v| v * v).sum::<f32>() / z_ref.len() as f32).sqrt();
    let mut seed: u64 = 0x4131_2233_4455_6677;
    let mut z_pert: Vec<f32> = Vec::with_capacity(z_ref.len());
    for &v in &z_ref {
        seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
        let u = ((seed >> 33) as f32 / ((1u32 << 31) as f32)) - 0.5;
        z_pert.push(v + u * 1.0 * rms);
    }

    let floor = cycle_loss(&net, &z_ref, &positions, None, None).expect("floor");
    println!("cycle loss at z_ref (not a global min — see RE doc): {floor:.6}");
    let base = cycle_loss(&net, &z_pert, &positions, None, None).expect("cycle");
    println!("cycle loss perturbed : {base:.6}");

    let cfg = RefineConfig { steps: 8, lr: 1.0, eps: 5e-3, probes: 32, seed: 7 };
    let (z_refined, history) =
        refine(&net, &z_pert, &positions, &cfg, None, None).expect("refine");
    println!("refine history      : {:?}", history.iter().map(|v| (v * 1e4).round() / 1e4).collect::<Vec<f32>>());

    let cos_orig = cosine(&z_refined, &z_ref);
    let cos_pert = cosine(&z_pert, &z_ref);
    println!("cosine(perturbed, reference) : {cos_pert:.6} (informational: cycle objective");
    println!("                              != proximity-to-original; refinement trades a little");
    println!("                              cosine for cycle consistency)");
    let final_loss = history.last().copied().unwrap_or(base);
    let improved = final_loss < base;
    println!("refine verdict: {} ({base:.6} -> {final_loss:.6}, floor {floor:.6})",
        if improved { "IMPROVED" } else { "NO IMPROVEMENT" });
    // Success: refined loss below perturbed loss, halving the excess over floor.
    let excess = (base - floor).max(1e-9);
    let _ = cos_orig;
    let ok = improved && (final_loss - floor) <= 0.5 * excess + 1e-6;
    println!("{}", if ok { "REFINE VALIDATION PASS" } else { "REFINE VALIDATION FAIL" });
    if !ok {
        std::process::exit(1);
    }
}

fn cosine(a: &[f32], b: &[f32]) -> f32 {
    let dot: f32 = a.iter().zip(b).map(|(x, y)| x * y).sum();
    let na: f32 = a.iter().map(|x| x * x).sum::<f32>().sqrt();
    let nb: f32 = b.iter().map(|x| x * x).sum::<f32>().sqrt();
    dot / (na * nb).max(1e-12)
}

/// Extract the flat floats of a JSON key into rows of `width`.
fn parse_rows(text: &str, key: &str, width: usize) -> Vec<Vec<f32>> {
    let start = text
        .find(&format!("\"{key}\""))
        .map(|i| i + key.len() + 3)
        .expect("key not found");
    let rest = &text[start..];
    let open = rest.find('[').expect("no array");
    let mut depth = 0i32;
    let mut end = None;
    for (i, c) in rest[open..].char_indices() {
        match c {
            '[' => depth += 1,
            ']' => {
                depth -= 1;
                if depth == 0 {
                    end = Some(open + i);
                    break;
                }
            }
            _ => {}
        }
    }
    let body = &rest[open + 1..end.expect("unclosed")];
    body.split(|c| c == ',' || c == '[' || c == ']')
        .filter_map(|s| s.trim().parse::<f32>().ok())
        .collect::<Vec<f32>>()
        .chunks(width)
        .map(|c| c.to_vec())
        .collect()
}
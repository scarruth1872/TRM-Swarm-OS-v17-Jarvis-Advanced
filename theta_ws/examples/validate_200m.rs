//! Cross-validate the pure-Rust ThetaNet forward pass against the reference
//! `wsl-theta` Python implementation on the real theta-200M checkpoint.
//!
//! Usage: cargo run --release --example validate_200m -- \
//!   /tmp/theta200m/model.safetensors /tmp/theta200m/ref_out.json
//!
//! ref_out.json was produced on the GPU box by the reference pipeline:
//! fixed-seed tokens, zero positions, zero LAPE, zero description (null).

use std::collections::BTreeMap;

/// Extract the array value for `key` and return its floats in row-major
/// order, reshaped into `rows` x `width`.
fn parse_float_array(s: &str, key: &str, width: usize) -> Vec<Vec<f32>> {
    let idx = s
        .find(&format!("\"{key}\":"))
        .unwrap_or_else(|| panic!("key {key} not found"));
    let mut i = idx + key.len() + 3;
    let bytes = s.as_bytes();
    while i < bytes.len() && bytes[i] != b'[' {
        i += 1;
    }
    // Find the matching close bracket.
    let mut depth = 0;
    let mut end = i;
    while end < bytes.len() {
        match bytes[end] {
            b'[' => depth += 1,
            b']' => {
                depth -= 1;
                if depth == 0 {
                    end += 1;
                    break;
                }
            }
            _ => {}
        }
        end += 1;
    }
    let region = &s[i..end];
    let mut nums: Vec<f32> = Vec::new();
    let mut cur = String::new();
    for c in region.chars() {
        if c == '[' || c == ']' || c == ',' {
            if !cur.trim().is_empty() {
                nums.push(cur.trim().parse::<f32>().unwrap());
                cur.clear();
            }
        } else {
            cur.push(c);
        }
    }
    if !cur.trim().is_empty() {
        nums.push(cur.trim().parse::<f32>().unwrap());
    }
    nums.chunks(width).map(<[f32]>::to_vec).collect()
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let ckpt = args.get(1).cloned().unwrap_or_else(|| "/tmp/theta200m/model.safetensors".into());
    let ref_json = args
        .get(2)
        .cloned()
        .unwrap_or_else(|| "/tmp/theta200m/ref_out.json".into());

    println!("loading checkpoint {ckpt} ...");
    let map: BTreeMap<String, theta_ws::Tensor> =
        theta_ws::read_safetensors(&ckpt).expect("read safetensors");
    let sd: theta_ws::StateDict = map.into_iter().collect();
    let net = theta_ws::ThetaNet::from_state_dict(&sd).expect("ThetaNet load");
    println!(
        "  d_model={} n_head={} latent={} layers={}",
        net.d_model,
        net.n_head,
        net.latent_dim,
        net.num_layers()
    );

    let text = std::fs::read_to_string(&ref_json).expect("read ref json");
    let tokens_in = parse_float_array(&text, "tokens_in", 256);
    let latents_ref = parse_float_array(&text, "latents", 128);
    let decoded_ref = parse_float_array(&text, "decoded", 256);
    println!(
        "  ref: tokens {} latents {} decoded {}",
        tokens_in.len(),
        latents_ref.len(),
        decoded_ref.len()
    );

    let positions: Vec<(u32, u32)> = vec![(0, 0); tokens_in.len()];

    // 1. Encode comparison.
    let latents_rust = net.encode(&tokens_in, &positions, None).expect("encode");
    let (max_err, cos) = compare(&latents_rust, &latents_ref);
    println!("\nENCODE  latents: max_abs_err={max_err:.6} cosine={cos:.6}");

    // 2. Decode comparison (feed the REFERENCE latents to isolate decode).
    let decoded_rust = net
        .decode(&latents_ref, &positions, None, None)
        .expect("decode");
    // Dump Rust decode output for numpy comparison.
    {
        let mut s = String::from("[");
        for (i, row) in decoded_rust.iter().enumerate() {
            if i > 0 { s.push(','); }
            s.push('[');
            for (j, v) in row.iter().enumerate() {
                if j > 0 { s.push(','); }
                s.push_str(&format!("{v:?}"));
            }
            s.push(']');
        }
        s.push(']');
        std::fs::write("/tmp/rust_decoded.json", s).ok();
    }
    let (max_err2, cos2) = compare(&decoded_rust, &decoded_ref);
    println!("DECODE  tokens:  max_abs_err={max_err2:.6} cosine={cos2:.6}");

    // Stage-by-stage debug comparison against reference intermediates.
    let dbg = net.decode_debug(&latents_ref, &positions, None, None).unwrap();
    println!("\nSTAGE COMPARISON (rust vs reference first-3 values):");
    println!("  input_layer: {:?} vs [0.211726, -0.081875, -0.208173]", &dbg.input_out[..3]);
    println!("  posemb:      {:?} vs [0.301225, 0.088770, 0.056267]", &dbg.posemb_out[..3]);
    println!("  cond(null): {:?} vs [-0.274203, -0.507181, -0.360091]", &dbg.cond[..3]);
    println!("  shift1:      {:?} vs [0.320660, 0.078494, 0.220540]", &dbg.shift1);
    println!("  h0:          {:?} vs [1.604430, -0.130587, -0.249851]", &dbg.h0);
    println!("  attn0(pre):  {:?} vs [0.137625, -0.962470, -0.661441]", &dbg.attn0);
    println!("  proj0(post): {:?} vs [-0.237889, 0.006158, -0.242930]", &dbg.proj0);
    println!("  x3:          {:?} vs [0.375979, 0.082668, -0.198903]", &dbg.x3_0);

    let norms = net.decode_block_norms(&latents_ref, &positions, None, None).unwrap();
    println!("RUST BLOCK NORMS: {:?}", norms.iter().map(|v| (v*1000.0).round()/1000.0).collect::<Vec<f32>>());
    std::fs::write("/tmp/rust_norms.json", format!("{:?}", norms)).ok();

    let ok = max_err < 5e-3 && max_err2 < 5e-3;
    println!("\n{}", if ok { "VALIDATION PASS" } else { "VALIDATION FAIL (tolerance 5e-3)" });
}

fn compare(a: &[Vec<f32>], b: &[Vec<f32>]) -> (f32, f32) {
    let mut max_err = 0.0f32;
    let mut dot = 0.0f32;
    let mut na = 0.0f32;
    let mut nb = 0.0f32;
    for (ra, rb) in a.iter().zip(b) {
        for (x, y) in ra.iter().zip(rb) {
            let d = (x - y).abs();
            if d > max_err {
                max_err = d;
            }
            dot += x * y;
            na += x * x;
            nb += y * y;
        }
    }
    let cos = dot / (na.sqrt() * nb.sqrt()).max(1e-12);
    (max_err, cos)
}
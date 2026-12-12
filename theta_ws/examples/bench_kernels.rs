//! Kernel benchmark: scalar per-row matmul vs blocked matmul at sizes
//! representative of Theta layers. Reports GFLOP/s and speedup.
use theta_ws::kernels::{linear_blocked, linear_rows};

fn bench(name: &str, rows: usize, in_dim: usize, out_dim: usize) {
    let x: Vec<Vec<f32>> = (0..rows)
        .map(|r| (0..in_dim).map(|c| ((r * 31 + c * 17) % 100) as f32 / 100.0 - 0.5).collect())
        .collect();
    let w: Vec<f32> = (0..out_dim * in_dim)
        .map(|i| ((i * 13) % 100) as f32 / 100.0 - 0.5)
        .collect();
    let mut c = vec![0.0f32; rows * out_dim];

    let flops = 2.0 * rows as f64 * in_dim as f64 * out_dim as f64;

    // Warmup + timed: scalar linear_rows.
    let iters = if rows * out_dim <= 1 << 20 { 20 } else { 3 };
    let t0 = std::time::Instant::now();
    for _ in 0..iters {
        let out = linear_rows(&x, &w, out_dim, None);
        std::hint::black_box(&out);
    }
    let scalar_s = t0.elapsed().as_secs_f64() / iters as f64;

    // Flatten rows; linear_blocked takes PyTorch-layout weights directly.
    let xf: Vec<f32> = x.iter().flatten().copied().collect();
    let t0 = std::time::Instant::now();
    for _ in 0..iters {
        linear_blocked(&xf, &w, rows, in_dim, out_dim, &mut c);
        std::hint::black_box(&c);
    }
    let blocked_s = t0.elapsed().as_secs_f64() / iters as f64;

    let gs_scalar = flops / scalar_s / 1e9;
    let gs_blocked = flops / blocked_s / 1e9;
    println!(
        "{name:<28} rows={rows:<5} in={in_dim:<5} out={out_dim:<5} | scalar {gs_scalar:>7.2} GFLOP/s ({:.1} ms) | blocked {gs_blocked:>7.2} GFLOP/s ({:.1} ms) | speedup {:>5.2}x",
        scalar_s * 1e3,
        blocked_s * 1e3,
        scalar_s / blocked_s
    );
}

fn main() {
    println!("theta_ws kernel benchmark (release, scalar f32, no SIMD/BLAS)\n");
    // Single-token decode/encode steps (theta-200M layer shapes).
    bench("c_attn 1 token", 1, 1024, 3072);
    bench("c_proj 1 token", 1, 1024, 1024);
    bench("mlp fc 1 token", 1, 1024, 4096);
    // Small batches.
    bench("c_attn 4 tokens", 4, 1024, 3072);
    bench("mlp fc 4 tokens", 4, 1024, 4096);
    bench("c_attn 64 tokens", 64, 1024, 3072);
    bench("mlp fc 64 tokens", 64, 1024, 4096);
    // Large batch (tokenization-scale workloads).
    bench("c_attn 1024 tokens", 1024, 1024, 3072);
}
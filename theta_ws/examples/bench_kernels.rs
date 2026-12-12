//! Kernel benchmark: per-row scalar dots vs serial blocked vs parallel
//! `linear_rows` (row-parallel blocked) at sizes representative of Theta
//! layers. Reports GFLOP/s and speedups.
use theta_ws::kernels::{linear_blocked, linear_rows, linear_vec};

fn bench(name: &str, rows: usize, in_dim: usize, out_dim: usize) {
    let x: Vec<Vec<f32>> = (0..rows)
        .map(|r| (0..in_dim).map(|c| ((r * 31 + c * 17) % 100) as f32 / 100.0 - 0.5).collect())
        .collect();
    let w: Vec<f32> = (0..out_dim * in_dim)
        .map(|i| ((i * 13) % 100) as f32 / 100.0 - 0.5)
        .collect();
    let xf: Vec<f32> = x.iter().flatten().copied().collect();
    let mut c = vec![0.0f32; rows * out_dim];
    let flops = 2.0 * rows as f64 * in_dim as f64 * out_dim as f64;
    let iters = if rows * out_dim <= 1 << 20 { 10 } else { 3 };

    fn timeit<F: FnMut()>(f: &mut F, iters: usize) -> f64 {
        let t0 = std::time::Instant::now();
        for _ in 0..iters {
            f();
        }
        t0.elapsed().as_secs_f64() / iters as f64
    }

    let s_scalar = timeit(&mut || {
        let out: Vec<Vec<f32>> = x.iter().map(|row| linear_vec(row, &w, out_dim, None)).collect();
        std::hint::black_box(&out);
    }, iters);
    let s_serial = timeit(&mut || {
        linear_blocked(&xf, &w, rows, in_dim, out_dim, &mut c);
        std::hint::black_box(&c);
    }, iters);
    let s_par = timeit(&mut || {
        let out = linear_rows(&x, &w, out_dim, None);
        std::hint::black_box(&out);
    }, iters);

    let g = |s: f64| flops / s / 1e9;
    println!(
        "{name:<24} rows={rows:<5} | scalar {:>6.2} | serial-blocked {:>6.2} | parallel {:>6.2} GFLOP/s | parallel speedup {:>5.2}x",
        g(s_scalar),
        g(s_serial),
        g(s_par),
        s_scalar / s_par
    );
}

fn main() {
    println!("theta_ws kernel benchmark (release, scalar f32, no SIMD/BLAS)\n");
    bench("c_attn 1 token", 1, 1024, 3072);
    bench("c_proj 1 token", 1, 1024, 1024);
    bench("mlp fc 1 token", 1, 1024, 4096);
    bench("c_attn 4 tokens", 4, 1024, 3072);
    bench("mlp fc 4 tokens", 4, 1024, 4096);
    bench("c_attn 64 tokens", 64, 1024, 3072);
    bench("mlp fc 64 tokens", 64, 1024, 4096);
    bench("c_attn 1024 tokens", 1024, 1024, 3072);
    bench("mlp fc 1024 tokens", 1024, 1024, 4096);
}
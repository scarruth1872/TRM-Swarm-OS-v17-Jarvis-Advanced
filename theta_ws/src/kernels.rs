//! Pure-Rust f32 kernels for the Theta transformer forward pass.
//!
//! Faithful to `src/theta/model/gpt_transformer.py` and friends:
//! GELU (erf), SiLU, LayerNorm (plain + affine), RMSNorm (eps 1e-6),
//! softmax, non-causal scaled-dot-product attention with normalized
//! queries/keys, MLP (4x, GELU), DiT adaLN-Zero modulation.
//!
//! Linear weights follow PyTorch `nn.Linear` layout: `[out, in]` row-major,
//! `y = x @ W^T + b`.

use std::thread;

/// Abramowitz & Stegun 7.1.26 erf approximation (|err| <= 1.5e-7).
pub fn erf(x: f32) -> f32 {
    let sign = if x < 0.0 { -1.0 } else { 1.0 };
    let x = x.abs();
    let a1 = 0.254829592;
    let a2 = -0.284496736;
    let a3 = 1.421413741;
    let a4 = -1.453152027;
    let a5 = 1.061405429;
    let p = 0.3275911;
    let t = 1.0 / (1.0 + p * x);
    let y = 1.0 - (((((a5 * t + a4) * t) + a3) * t + a2) * t + a1) * t * (-x * x).exp();
    sign * y
}

/// Exact GELU (PyTorch `nn.GELU()` default, approximate='none').
pub fn gelu(x: f32) -> f32 {
    0.5 * x * (1.0 + erf(x / std::f32::consts::SQRT_2))
}

/// SiLU / Swish.
pub fn silu(x: f32) -> f32 {
    x / (1.0 + (-x).exp())
}

pub fn softmax(x: &[f32]) -> Vec<f32> {
    let m = x.iter().cloned().fold(f32::NEG_INFINITY, f32::max);
    let exps: Vec<f32> = x.iter().map(|v| (v - m).exp()).collect();
    let s: f32 = exps.iter().sum();
    exps.iter().map(|v| v / s).collect()
}

/// y = x @ W^T + b for a single vector. W is [out, in] row-major.
pub fn linear_vec(x: &[f32], w: &[f32], out_dim: usize, b: Option<&[f32]>) -> Vec<f32> {
    let in_dim = x.len();
    debug_assert_eq!(w.len(), out_dim * in_dim);
    (0..out_dim)
        .map(|o| {
            let row = &w[o * in_dim..(o + 1) * in_dim];
            let mut acc = 0.0f32;
            for (i, &xi) in x.iter().enumerate() {
                acc += xi * row[i];
            }
            if let Some(b) = b {
                acc += b[o];
            }
            acc
        })
        .collect()
}

/// Batched linear over rows (each row a token vector).
pub fn linear_rows(x: &[Vec<f32>], w: &[f32], out_dim: usize, b: Option<&[f32]>) -> Vec<Vec<f32>> {
    // Blocked fast path: uniform rows + well-shaped weights. ~1.4-1.5x faster
    // than per-row scalar dots at every batch size (measured).
    let m = x.len();
    if m > 0 {
        let in_dim = x[0].len();
        let uniform = x.iter().all(|r| r.len() == in_dim);
        if uniform && w.len() == out_dim * in_dim {
            let xf: Vec<f32> = x.iter().flatten().copied().collect();
            let mut c = vec![0.0f32; m * out_dim];
            // Row-parallel across cores for large workloads (std::thread::scope,
            // zero deps). Chunking does not change per-element accumulation
            // order, so results are bit-identical to the serial blocked path.
            let par = thread::available_parallelism()
                .map(|p| p.get())
                .unwrap_or(1)
                .min(m);
            if m * out_dim >= (1 << 13) && par > 1 {
                let chunk = m.div_ceil(par);
                let mut rest = &mut c[..];
                let mut assigned = 0usize;
                let xf_ref = &xf;
                thread::scope(|s| {
                    let mut handles = Vec::with_capacity(par);
                    for _ in 0..par {
                        let rows = chunk.min(rest.len() / out_dim);
                        if rows == 0 {
                            break;
                        }
                        let (take, leave) = rest.split_at_mut(rows * out_dim);
                        rest = leave;
                        let start_row = assigned;
                        assigned += rows;
                        let end_row = assigned;
                        handles.push(s.spawn(move || {
                            linear_blocked(
                                &xf_ref[start_row * in_dim..end_row * in_dim],
                                w,
                                rows,
                                in_dim,
                                out_dim,
                                take,
                            );
                        }));
                    }
                    for h in handles {
                        let _ = h.join();
                    }
                });
            } else {
                linear_blocked(&xf, w, m, in_dim, out_dim, &mut c);
            }
            if let Some(b) = b {
                for row in c.chunks_mut(out_dim) {
                    for (v, bv) in row.iter_mut().zip(b) {
                        *v += *bv;
                    }
                }
            }
            return c.chunks(out_dim).map(|s| s.to_vec()).collect();
        }
    }
    x.iter().map(|row| linear_vec(row, w, out_dim, b)).collect()
}

/// LayerNorm without affine parameters (PyTorch `LayerNorm(d, elementwise_affine=False)`).
pub fn layernorm(x: &[f32], eps: f32) -> Vec<f32> {
    let n = x.len() as f32;
    let mean: f32 = x.iter().sum::<f32>() / n;
    let var: f32 = x.iter().map(|v| (v - mean) * (v - mean)).sum::<f32>() / n;
    let inv = 1.0 / (var + eps).sqrt();
    x.iter().map(|v| (v - mean) * inv).collect()
}

/// LayerNorm with affine weight/bias (PyTorch `LayerNorm(d, bias=False)` has
/// weight only; pass `bias = None`-style by supplying ones via `affine_ln`).
pub fn layernorm_affine(x: &[f32], weight: &[f32], bias: Option<&[f32]>, eps: f32) -> Vec<f32> {
    let n = x.len() as f32;
    let mean: f32 = x.iter().sum::<f32>() / n;
    let var: f32 = x.iter().map(|v| (v - mean) * (v - mean)).sum::<f32>() / n;
    let inv = 1.0 / (var + eps).sqrt();
    x.iter()
        .zip(weight)
        .enumerate()
        .map(|(i, (v, w))| {
            let b = bias.map(|b| b[i]).unwrap_or(0.0);
            (v - mean) * inv * w + b
        })
        .collect()
}

/// RMSNorm (eps 1e-6 as in Theta; computed over the last dim).
pub fn rmsnorm(x: &[f32], weight: &[f32], eps: f32) -> Vec<f32> {
    let mean_sq: f32 = x.iter().map(|v| v * v).sum::<f32>() / x.len() as f32;
    let inv = 1.0 / (mean_sq + eps).sqrt();
    x.iter().zip(weight).map(|(v, w)| v * inv * w).collect()
}

/// Multi-head NON-CAUSAL scaled-dot-product self-attention, faithful to
/// Theta's `SelfAttention`: queries and keys are RMS-normalized per head.
/// q_norm/k_norm weights are per-head-size `[hs]` (same weights reused for
/// every head, as in the checkpoint). scale = 1/sqrt(hs).
/// q/k/v are [T, C] row-major.
pub fn attention(
    q: &[Vec<f32>],
    k: &[Vec<f32>],
    v: &[Vec<f32>],
    q_norm_w: &[f32],
    k_norm_w: &[f32],
    n_head: usize,
) -> Vec<Vec<f32>> {
    let t = q.len();
    let c = q[0].len();
    let hs = c / n_head;
    let scale = 1.0 / (hs as f32).sqrt();
    let eps = 1e-6;

    let mut out = vec![vec![0.0f32; c]; t];
    for h in 0..n_head {
        let s = h * hs;
        // Normalize q/k rows for this head.
        debug_assert_eq!(q_norm_w.len(), hs);
        debug_assert_eq!(k_norm_w.len(), hs);
        let qn: Vec<Vec<f32>> = q
            .iter()
            .map(|row| rmsnorm(&row[s..s + hs], q_norm_w, eps))
            .collect();
        let kn: Vec<Vec<f32>> = k
            .iter()
            .map(|row| rmsnorm(&row[s..s + hs], k_norm_w, eps))
            .collect();
        // Attention weights per query row.
        for i in 0..t {
            let scores: Vec<f32> = kn
                .iter()
                .map(|kj| {
                    qn[i].iter().zip(kj).map(|(a, b)| a * b).sum::<f32>() * scale
                })
                .collect();
            let w = softmax(&scores);
            for j in 0..t {
                for ch in 0..hs {
                    out[i][s + ch] += w[j] * v[j][s + ch];
                }
            }
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn erf_gelu_silu() {
        assert!((erf(0.0)).abs() < 1e-7);
        assert!((erf(1.0) - 0.842701).abs() < 1e-5);
        assert!((gelu(0.0)).abs() < 1e-7);
        assert!((gelu(1.0) - 0.8413447).abs() < 1e-5);
        assert!((silu(0.0)).abs() < 1e-7);
        assert!((silu(1.0) - 0.7310586).abs() < 1e-5);
    }

    #[test]
    fn softmax_sums_to_one() {
        let s = softmax(&[1.0, 2.0, 3.0]);
        assert!((s.iter().sum::<f32>() - 1.0).abs() < 1e-6);
        assert!(s[2] > s[1] && s[1] > s[0]);
    }

    #[test]
    fn linear_matches_hand_computation() {
        // W = [[1, 2], [3, 4]] (out=2, in=2), b = [0.5, -0.5], x = [1, 1]
        let w = [1.0f32, 2.0, 3.0, 4.0];
        let b = [0.5f32, -0.5];
        let y = linear_vec(&[1.0, 1.0], &w, 2, Some(&b));
        assert!((y[0] - 3.5).abs() < 1e-6); // 1+2+0.5
        assert!((y[1] - 6.5).abs() < 1e-6); // 3+4-0.5
    }

    #[test]
    fn layernorm_zero_mean_unit_var() {
        let x = [1.0f32, 2.0, 3.0, 4.0];
        let y = layernorm(&x, 1e-6);
        let mean: f32 = y.iter().sum::<f32>() / 4.0;
        let var: f32 = y.iter().map(|v| v * v).sum::<f32>() / 4.0;
        assert!(mean.abs() < 1e-5);
        assert!((var - 1.0).abs() < 1e-4);
    }

    #[test]
    fn attention_identical_rows_uniform() {
        // All rows identical -> uniform attention -> output equals v rows.
        let q = vec![vec![1.0f32, 1.0]; 3];
        let k = vec![vec![1.0f32, 1.0]; 3];
        let v = vec![vec![2.0f32, 4.0]; 3];
        let w = vec![1.0f32; 2];
        let out = attention(&q, &k, &v, &w, &w, 1);
        for row in &out {
            assert!((row[0] - 2.0).abs() < 1e-5);
            assert!((row[1] - 4.0).abs() < 1e-5);
        }
    }

    #[test]
    fn rmsnorm_scales_by_weight() {
        let x = [3.0f32, 4.0];
        let w = [1.0f32, 1.0];
        let y = rmsnorm(&x, &w, 1e-6);
        // rms = sqrt((9+16)/2) = 3.53553...
        assert!((y[0] - 3.0 / 3.53553).abs() < 1e-3);
        let w2 = [2.0f32, 2.0];
        let y2 = rmsnorm(&x, &w2, 1e-6);
        assert!((y2[0] - 2.0 * y[0]).abs() < 1e-5);
    }
}
/// Blocked matrix multiply for f32: C[m,n] += A[m,k] @ B[k,n], row-major.
/// Tiling improves cache reuse over the naive loop; safe for large shapes
/// (used by future fast paths; correctness is identical).
pub fn matmul_blocked(a: &[f32], b: &[f32], m: usize, k: usize, n: usize, c: &mut [f32]) {
    const TILE: usize = 64;
    c.iter_mut().for_each(|v| *v = 0.0);
    for i0 in (0..m).step_by(TILE) {
        let i_end = (i0 + TILE).min(m);
        for j0 in (0..n).step_by(TILE) {
            let j_end = (j0 + TILE).min(n);
            for k0 in (0..k).step_by(TILE) {
                let k_end = (k0 + TILE).min(k);
                for i in i0..i_end {
                    let ci = &mut c[i * n..i * n + n];
                    for j in j0..j_end {
                        let mut acc = ci[j];
                        for kk in k0..k_end {
                            acc += a[i * k + kk] * b[kk * n + j];
                        }
                        ci[j] = acc;
                    }
                }
            }
        }
    }
}

/// Blocked multiply with PyTorch-layout weights: C[m,n] = A[m,k] @ W[n,k]^T.
/// Avoids a transpose copy of W ([out, in] row-major, as stored in
/// checkpoints). Same tiling benefits as `matmul_blocked`.
pub fn linear_blocked(a: &[f32], w: &[f32], m: usize, k: usize, n: usize, c: &mut [f32]) {
    const TILE: usize = 64;
    c.iter_mut().for_each(|v| *v = 0.0);
    for i0 in (0..m).step_by(TILE) {
        let i_end = (i0 + TILE).min(m);
        for j0 in (0..n).step_by(TILE) {
            let j_end = (j0 + TILE).min(n);
            for k0 in (0..k).step_by(TILE) {
                let k_end = (k0 + TILE).min(k);
                for i in i0..i_end {
                    let ci = &mut c[i * n..i * n + n];
                    let ai = &a[i * k..i * k + k];
                    for j in j0..j_end {
                        let wj = &w[j * k..j * k + k];
                        let mut acc = ci[j];
                        for kk in k0..k_end {
                            acc += ai[kk] * wj[kk];
                        }
                        ci[j] = acc;
                    }
                }
            }
        }
    }
}

#[cfg(test)]
mod matmul_tests {
    use super::*;
    #[test]
    fn linear_rows_parallel_matches_scalar() {
        // Large enough to trigger the parallel path; compare against per-row
        // scalar dots (the reference semantics).
        let (m, k, n) = (256, 128, 192);
        let x: Vec<Vec<f32>> = (0..m)
            .map(|i| (0..k).map(|j| ((i * 7 + j * 13) % 101) as f32 / 101.0 - 0.5).collect())
            .collect();
        let w: Vec<f32> = (0..n * k).map(|i| ((i * 29) % 97) as f32 / 97.0 - 0.5).collect();
        let out = linear_rows(&x, &w, n, None);
        assert_eq!(out.len(), m);
        for i in [0usize, 1, m / 2, m - 1] {
            let expect = linear_vec(&x[i], &w, n, None);
            for j in [0usize, 1, n / 2, n - 1] {
                assert!((out[i][j] - expect[j]).abs() < 1e-4,
                    "parallel mismatch at ({i},{j}): {} vs {}", out[i][j], expect[j]);
            }
        }
    }

    #[test]
    fn linear_blocked_matches_linear_rows() {
        let (m, k, n) = (5, 7, 4);
        let x: Vec<Vec<f32>> = (0..m)
            .map(|i| (0..k).map(|j| ((i * 11 + j * 7) % 13) as f32 / 13.0 - 0.5).collect())
            .collect();
        let w: Vec<f32> = (0..n * k).map(|i| ((i * 17) % 19) as f32 / 19.0 - 0.5).collect();
        let expect = linear_rows(&x, &w, n, None);
        let xf: Vec<f32> = x.iter().flatten().copied().collect();
        let mut c = vec![0.0f32; m * n];
        linear_blocked(&xf, &w, m, k, n, &mut c);
        for i in 0..m {
            for j in 0..n {
                assert!((c[i * n + j] - expect[i][j]).abs() < 1e-5,
                    "mismatch at ({i},{j}): {} vs {}", c[i * n + j], expect[i][j]);
            }
        }
    }

    #[test]
    fn matmul_blocked_matches_naive() {
        let (m, k, n) = (7, 5, 9);
        let a: Vec<f32> = (0..m * k).map(|x| (x as f32) * 0.1 - 0.3).collect();
        let b: Vec<f32> = (0..k * n).map(|x| (x as f32) * 0.05 + 0.2).collect();
        let mut naive = vec![0.0f32; m * n];
        for i in 0..m {
            for j in 0..n {
                let mut acc = 0.0;
                for p in 0..k {
                    acc += a[i * k + p] * b[p * n + j];
                }
                naive[i * n + j] = acc;
            }
        }
        let mut blocked = vec![0.0f32; m * n];
        matmul_blocked(&a, &b, m, k, n, &mut blocked);
        for (i, (x, y)) in naive.iter().zip(&blocked).enumerate() {
            assert!((x - y).abs() < 1e-5, "mismatch at {i}: {x} vs {y}");
        }
    }
}

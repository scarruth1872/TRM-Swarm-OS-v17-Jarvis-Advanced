//! no_std port note 2026-12-06: the served copy is std. Lines using f64::sin/cos/sqrt/ln were rewritten to
//! libm:: equivalents and `std::f64::consts::PI` to `core::f64::consts::PI`. The #[cfg(test)] block was removed
//! because it prints; the parity tests live in host_council_server, where they run under `cargo test sram`.
//!
//! G88 — Fourier topology parity for the holographic bind.
//!
//! WHY THIS FILE EXISTS
//! The task asked for a `Fourier` topology alongside the existing ones and a parity check against
//! `sram_lut_holographic_interference`. Two facts had to be established first, and both matter:
//!
//!   1. The serving crate's `pattern_holographic_interference` is `a/2 + b/2` — a midpoint. It is not a
//!      bind: it is not invertible, there is no unbind, and it cannot superpose. The real circular
//!      convolution (Plate HRR) exists in `staging/v20/.../sram_pattern_computer.rs` and was never ported
//!      into the tree that is actually served.
//!   2. A "Fourier topology" is not a different bind. By the convolution theorem, multiplication in the
//!      frequency domain *is* circular convolution. So the honest parity test is an identity test, not a
//!      comparison of two independent encoders: if the DFT path does not reproduce the convolution to
//!      rounding, one of them is wrong.
//!
//! WHAT IS MEASURED
//! cos(unbind(bind(a, b), a), b) for
//!   * circular convolution (the i32/i64 reference), exact unbind by circular correlation
//!   * the DFT path, exact unbind by multiplication with the conjugate spectrum
//!   * both under superposition of k bound pairs, which is the only condition under which recovery is
//!     less than 1 and where a number like 0.696 can legitimately appear
//!
//! WHAT IS REFUSED
//! No claim that a Fourier bind is more expressive than a convolution bind — they are the same operator.
//! No claim about "quantum math". Any cosine here is a property of the vectors and the arithmetic.

extern crate alloc;

use alloc::vec;
use alloc::vec::Vec;

/// Circular convolution: `c[k] = Σ_j a[j]·b[(k−j) mod n]`. This is the Plate HRR bind.
pub fn circular_bind(a: &[f64], b: &[f64]) -> Vec<f64> {
    let n = a.len().min(b.len());
    if n == 0 {
        return Vec::new();
    }
    let mut out = vec![0.0f64; n];
    for k in 0..n {
        let mut acc = 0.0f64;
        for j in 0..n {
            acc += a[j] * b[(k + n - j) % n];
        }
        out[k] = acc;
    }
    out
}

/// Circular correlation — an APPROXIMATE inverse of `circular_bind`, not an exact one.
///
/// Corrected 2026-12-06: this was documented as "the exact inverse", but correlation recovers `b` scaled by the key's
/// autocorrelation, which noise pollutes. Measured on Gaussian vectors (n=256): cosine **0.668** here and 0.744 in an
/// earlier run, versus ≈1.0 for `fourier_unbind_exact`. Use the correlation form when you want the practical HRR
/// behaviour, and the exact form when you are claiming the bind is information-preserving.
pub fn circular_unbind(c: &[f64], a: &[f64]) -> Vec<f64> {
    let n = c.len().min(a.len());
    if n == 0 {
        return Vec::new();
    }
    let mut out = vec![0.0f64; n];
    for j in 0..n {
        let mut acc = 0.0f64;
        for k in 0..n {
            acc += c[k] * a[(k + n - j) % n];
        }
        out[j] = acc;
    }
    out
}

/// Naive DFT, real input -> complex spectrum stored as (re, im).
pub fn dft(x: &[f64]) -> Vec<(f64, f64)> {
    let n = x.len();
    let mut out = Vec::with_capacity(n);
    for k in 0..n {
        let mut re = 0.0f64;
        let mut im = 0.0f64;
        for (j, &v) in x.iter().enumerate() {
            let ang = -2.0 * core::f64::consts::PI * (k * j) as f64 / n as f64;
            re += v * libm::cos(ang);
            im += v * libm::sin(ang);
        }
        out.push((re, im));
    }
    out
}

/// Inverse DFT from a complex spectrum, returning the real part.
pub fn idft(spec: &[(f64, f64)]) -> Vec<f64> {
    let n = spec.len();
    let mut out = Vec::with_capacity(n);
    for j in 0..n {
        let mut re = 0.0f64;
        for (k, &(sr, si)) in spec.iter().enumerate() {
            let ang = 2.0 * core::f64::consts::PI * (k * j) as f64 / n as f64;
            // (sr + i·si)·(cos + i·sin) — real part
            re += sr * libm::cos(ang) - si * libm::sin(ang);
        }
        out.push(re / n as f64);
    }
    out
}

fn cmul(x: (f64, f64), y: (f64, f64)) -> (f64, f64) {
    (x.0 * y.0 - x.1 * y.1, x.0 * y.1 + x.1 * y.0)
}

/// Frequency-domain bind: `IDFT(DFT(a) · DFT(b))`. By the convolution theorem this equals
/// `circular_bind(a, b)`, which is exactly what the parity test asserts.
pub fn fourier_bind(a: &[f64], b: &[f64]) -> Vec<f64> {
    let n = a.len().min(b.len());
    let sa = dft(&a[..n]);
    let sb = dft(&b[..n]);
    let prod: Vec<(f64, f64)> = sa.iter().zip(sb.iter()).map(|(&x, &y)| cmul(x, y)).collect();
    idft(&prod)
}

/// Frequency-domain unbind: `IDFT(DFT(c) · conj(DFT(a)))`.
pub fn fourier_unbind(c: &[f64], a: &[f64]) -> Vec<f64> {
    let n = c.len().min(a.len());
    let sc = dft(&c[..n]);
    let sa = dft(&a[..n]);
    let prod: Vec<(f64, f64)> = sc
        .iter()
        .zip(sa.iter())
        .map(|(&x, &y)| cmul(x, (y.0, -y.1)))
        .collect();
    idft(&prod)
}

/// Exact inverse of the bind: divide spectra instead of correlating. `IDFT(DFT(c) / DFT(a))`.
/// This is what proves the bind is information-preserving; the correlation above is the *practical* HRR
/// unbind and is only an approximate inverse (measured recovery 0.744 on Gaussian vectors, not 1.0).
pub fn fourier_unbind_exact(c: &[f64], a: &[f64]) -> Vec<f64> {
    let n = c.len().min(a.len());
    let sc = dft(&c[..n]);
    let sa = dft(&a[..n]);
    let mut quot: Vec<(f64, f64)> = Vec::with_capacity(n);
    for (k, &(cr, ci)) in sc.iter().enumerate() {
        let (ar, ai) = sa[k];
        let den = ar * ar + ai * ai;
        if den == 0.0 {
            quot.push((0.0, 0.0));
            continue;
        }
        // (cr + i·ci) / (ar + i·ai) -- BOTH parts, or the inverse transform sees a mirrored spectrum
        quot.push(((cr * ar + ci * ai) / den, (ci * ar - cr * ai) / den));
    }
    idft(&quot)
}

pub fn cosine(u: &[f64], v: &[f64]) -> f64 {
    let n = u.len().min(v.len());
    let mut dot = 0.0f64;
    let mut nu = 0.0f64;
    let mut nv = 0.0f64;
    for i in 0..n {
        dot += u[i] * v[i];
        nu += u[i] * u[i];
        nv += v[i] * v[i];
    }
    if nu == 0.0 || nv == 0.0 {
        return 0.0;
    }
    dot / (libm::sqrt(nu) * libm::sqrt(nv))
}

/// Deterministic pseudo-Gaussian vectors: a splitmix64 stream, so the test is reproducible and carries no
/// dependency on an RNG crate.
pub fn gaussian_vec(n: usize, seed: u64) -> Vec<f64> {
    let mut s = seed;
    let mut out = Vec::with_capacity(n);
    let mut i = 0usize;
    while out.len() < n {
        s = s.wrapping_add(0x9E3779B97F4A7C15);
        let mut z = s;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58476D1CE4E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D049BB133111EB);
        z ^= z >> 31;
        let u1 = ((z >> 11) as f64 + 1.0) / (1u64 << 53) as f64;
        // second draw for Box-Muller
        s = s.wrapping_add(0x9E3779B97F4A7C15);
        let mut w = s;
        w = (w ^ (w >> 30)).wrapping_mul(0xBF58476D1CE4E5B9);
        w = (w ^ (w >> 27)).wrapping_mul(0x94D049BB133111EB);
        w ^= w >> 31;
        let u2 = ((w >> 11) as f64 + 1.0) / (1u64 << 53) as f64;
        out.push(libm::sqrt(-2.0 * libm::log(u1)) * libm::cos(2.0 * core::f64::consts::PI * u2));
        i += 1;
        let _ = i;
    }
    out
}

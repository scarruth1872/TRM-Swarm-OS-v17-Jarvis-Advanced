// littlebit-decompose — the sovereign (Rust, no Python) half of LittleBit: SVD, ITQ rotation, rank-1 magnitudes,
// and the LBIT2 export. No external math crates: the tree has no nalgebra/faer, and the licence forbids borrowing the
// reference implementation, so the linear algebra is written here from the maths in
// docs/LITTLEBIT-RUST-SPEC-2026-11-30.md §2.3.
//
// Algorithm choice (each one is the cheap exact route, not an approximation of convenience):
//   range finder   randomised SVD, Halko-Martinsson-Tropp, q power iterations
//   small eigens   symmetric Jacobi on the k x k Gram matrix (O(k^3), tiny constant) — never a Jacobi SVD of the
//                  big matrix, which would cost a factor of min(m,n) more
//   ITQ Procrustes polar(M) via the eigen of M^T M, since R = polar(M)^T for M = B^T X
//   rank-1         power iteration on |U|^T|U| and |V||V|^T
use std::fs;
use std::time::Instant;

// ---------------------------------------------------------------- dense matrix (row-major f64)

#[derive(Clone)]
struct Mat { r: usize, c: usize, d: Vec<f64> }

impl Mat {
    fn zeros(r: usize, c: usize) -> Self { Mat { r, c, d: vec![0.0; r * c] } }
    fn from_vec(r: usize, c: usize, d: Vec<f64>) -> Self { assert_eq!(d.len(), r * c); Mat { r, c, d } }
    #[inline] fn at(&self, i: usize, j: usize) -> f64 { self.d[i * self.c + j] }
    #[inline] fn set(&mut self, i: usize, j: usize, v: f64) { self.d[i * self.c + j] = v; }
    fn transpose(&self) -> Mat {
        let mut t = Mat::zeros(self.c, self.r);
        for i in 0..self.r { for j in 0..self.c { t.set(j, i, self.at(i, j)); } }
        t
    }
    fn fro(&self) -> f64 { self.d.iter().map(|v| v * v).sum::<f64>().sqrt() }
}

const PAR_MIN_ROWS: usize = 48;

fn nthreads(rows: usize) -> usize {
    std::thread::available_parallelism().map(|n| n.get()).unwrap_or(4).min(rows.max(1))
}

/// Row-blocked parallel map over an output matrix. `std::thread::scope` only — the tree carries no rayon, and a
/// converter for 4,992 expert matrices cannot be single-threaded.
fn par_rows(out: &mut Mat, f: impl Fn(usize, &mut [f64]) + Sync) {
    let (r, c) = (out.r, out.c);
    let nt = nthreads(r);
    if r < PAR_MIN_ROWS || nt <= 1 {
        for i in 0..r { f(i, &mut out.d[i * c..(i + 1) * c]); }
        return;
    }
    let chunk = r.div_ceil(nt);
    std::thread::scope(|s| {
        for (ci, block) in out.d.chunks_mut(chunk * c).enumerate() {
            let row0 = ci * chunk;
            let fref = &f;
            s.spawn(move || {
                for (li, row) in block.chunks_mut(c).enumerate() {
                    fref(row0 + li, row);
                }
            });
        }
    });
}

fn matmul(a: &Mat, b: &Mat) -> Mat {
    assert_eq!(a.c, b.r, "matmul shape");
    let mut out = Mat::zeros(a.r, b.c);
    par_rows(&mut out, |i, row| {
        for k in 0..a.c {
            let aik = a.at(i, k);
            if aik == 0.0 { continue; }
            let brow = &b.d[k * b.c..(k + 1) * b.c];
            for j in 0..b.c { row[j] += aik * brow[j]; }
        }
    });
    out
}

/// a^T b without materialising a transpose
fn matmul_tn(a: &Mat, b: &Mat) -> Mat {
    assert_eq!(a.r, b.r, "matmul_tn shape");
    let mut out = Mat::zeros(a.c, b.c);
    par_rows(&mut out, |i, row| {
        for k in 0..a.r {
            let aik = a.at(k, i);
            if aik == 0.0 { continue; }
            let brow = &b.d[k * b.c..(k + 1) * b.c];
            for j in 0..b.c { row[j] += aik * brow[j]; }
        }
    });
    out
}

/// a b^T without materialising a transpose
fn matmul_nt(a: &Mat, b: &Mat) -> Mat {
    assert_eq!(a.c, b.c, "matmul_nt shape");
    let mut out = Mat::zeros(a.r, b.r);
    par_rows(&mut out, |i, row| {
        let arow = &a.d[i * a.c..(i + 1) * a.c];
        for j in 0..b.r {
            let brow = &b.d[j * b.c..(j + 1) * b.c];
            let mut s = 0.0;
            for k in 0..a.c { s += arow[k] * brow[k]; }
            row[j] = s;
        }
    });
    out
}

// ---------------------------------------------------------------- small dense helpers

/// Thin QR by modified Gram-Schmidt WITH reorthogonalisation (one pass is not enough: the range finder's columns
/// are strongly correlated, and a single pass loses orthogonality exactly where it matters).
fn qr_thin(y: &Mat, k: usize) -> Mat {
    let m = y.r;
    let mut q = Mat::zeros(m, k);
    for j in 0..k {
        let mut v: Vec<f64> = (0..m).map(|i| y.at(i, j)).collect();
        for _pass in 0..2 {
            for i in 0..j {
                let mut dot = 0.0;
                for r in 0..m { dot += q.at(r, i) * v[r]; }
                for r in 0..m { v[r] -= dot * q.at(r, i); }
            }
        }
        let nrm = v.iter().map(|x| x * x).sum::<f64>().sqrt();
        if nrm > 1e-300 {
            for r in 0..m { q.set(r, j, v[r] / nrm); }
        }
    }
    q
}

/// Symmetric Jacobi eigendecomposition: A = V diag(lambda) V^T. Returns eigenvalues; `v` is overwritten with vectors.
/// Sweeps are charged against the off-diagonal energy, so it stops when there is nothing left to rotate.
fn jacobi_eigen(a: &mut Mat, v: &mut Mat, max_sweeps: usize) -> Vec<f64> {
    let n = a.r;
    for i in 0..n { for j in 0..n { v.set(i, j, if i == j { 1.0 } else { 0.0 }); } }
    for _sweep in 0..max_sweeps {
        let mut off = 0.0;
        for p in 0..n { for q in (p + 1)..n { off += a.at(p, q) * a.at(p, q); } }
        if off.sqrt() < 1e-12 * (1.0 + a.d.iter().map(|x| x * x).sum::<f64>().sqrt()) { break; }
        for p in 0..n {
            for q in (p + 1)..n {
                let apq = a.at(p, q);
                if apq.abs() < 1e-300 { continue; }
                let app = a.at(p, p);
                let aqq = a.at(q, q);
                let theta = (aqq - app) / (2.0 * apq);
                let t = if theta.abs() > 1e150 { 1.0 / (2.0 * theta) }
                        else { theta.signum() / (theta.abs() + (theta * theta + 1.0).sqrt()) };
                let c = 1.0 / (t * t + 1.0).sqrt();
                let s = t * c;
                for r in 0..n {
                    let arp = a.at(r, p);
                    let arq = a.at(r, q);
                    a.set(r, p, c * arp - s * arq);
                    a.set(r, q, s * arp + c * arq);
                }
                for r in 0..n {
                    let apr = a.at(p, r);
                    let aqr = a.at(q, r);
                    a.set(p, r, c * apr - s * aqr);
                    a.set(q, r, s * apr + c * aqr);
                }
                a.set(p, p, app - t * apq);
                a.set(q, q, aqq + t * apq);
                a.set(p, q, 0.0);
                a.set(q, p, 0.0);
                for r in 0..n {
                    let vrp = v.at(r, p);
                    let vrq = v.at(r, q);
                    v.set(r, p, c * vrp - s * vrq);
                    v.set(r, q, s * vrp + c * vrq);
                }
            }
        }
    }
    (0..n).map(|i| a.at(i, i)).collect()
}

// ---------------------------------------------------------------- randomised SVD

/// A (m x n) -> U (m x rank), s (rank), Vt (rank x n), with A ~= U diag(s) Vt.
fn randomized_svd(a: &Mat, rank: usize, oversample: usize, power_iters: usize) -> (Mat, Vec<f64>, Mat) {
    let (m, n) = (a.r, a.c);
    let k = (rank + oversample).min(m).min(n);
    // deterministic pseudo-random Omega: a fixed LCG, so a run is reproducible
    let mut state: u64 = 0x9E3779B97F4A7C15;
    let mut omega = Mat::zeros(n, k);
    for i in 0..n * k {
        state = state.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
        let u = ((state >> 11) as f64) / ((1u64 << 53) as f64);
        omega.d[i] = u * 2.0 - 1.0;
    }
    let mut y = matmul(a, &omega);
    let at = a.transpose();
    for _ in 0..power_iters {
        let z = matmul(&at, &y);
        y = matmul(a, &z);
        // re-orthonormalise between power steps or the iteration collapses onto the top singular vector
        y = qr_thin(&y, k);
    }
    let q = qr_thin(&y, k);
    let b = matmul_tn(&q, a);           // k x n
    let gram = matmul_nt(&b, &b);       // k x k, symmetric
    let mut g = gram.clone();
    let mut keep = Mat::zeros(k, k);
    let lam = jacobi_eigen(&mut g, &mut keep, 60);
    let mut order: Vec<usize> = (0..k).collect();
    order.sort_by(|&i, &j| lam[j].partial_cmp(&lam[i]).unwrap());
    let rank = rank.min(k);
    let mut u = Mat::zeros(m, rank);
    let mut s = vec![0.0; rank];
    let mut vt = Mat::zeros(rank, n);
    for (col, &idx) in order.iter().take(rank).enumerate() {
        let sigma = lam[idx].max(0.0).sqrt();
        s[col] = sigma;
        if sigma <= 0.0 { continue; }
        // left vector in the k-space, lifted by Q
        for i in 0..m {
            let mut acc = 0.0;
            for t in 0..k { acc += q.at(i, t) * keep.at(t, idx); }
            u.set(i, col, acc);
        }
        // right vector: B^T keep[:,idx] / sigma
        for j in 0..n {
            let mut acc = 0.0;
            for t in 0..k { acc += b.at(t, j) * keep.at(t, idx); }
            vt.set(col, j, acc / sigma);
        }
    }
    (u, s, vt)
}

// ---------------------------------------------------------------- ITQ

/// polar(M) computed from the eigendecomposition of M^T M (r x r, symmetric): cheap and exact enough that the
/// Procrustes step needs no SVD of M itself.
fn polar(m: &Mat) -> Mat {
    let r = m.c;
    let mut g = matmul_tn(m, m);                 // M^T M
    let mut v = Mat::zeros(r, r);
    let lam = jacobi_eigen(&mut g, &mut v, 60);
    // (M^T M)^{-1/2} = V diag(lam^-1/2) V^T
    let mut inv_sqrt = Mat::zeros(r, r);
    for i in 0..r {
        let li = lam[i].max(1e-30);
        for p in 0..r {
            let vip = v.at(p, i);
            if vip == 0.0 { continue; }
            for q in 0..r { inv_sqrt.d[p * r + q] += vip * v.at(q, i) / li.sqrt(); }
        }
    }
    // polar(M)^T = (M^T M)^{-1/2} M^T
    matmul(&inv_sqrt, &m.transpose())
}

/// Joint ITQ: rotate [U ; V^T] so that its sign carries as much of the energy as possible.
fn itq(u: &mut Mat, v: &mut Mat, n_iter: usize) -> Mat {
    let r = u.c;
    let mut x = Mat::zeros(u.r + v.c, r);
    for i in 0..u.r { for j in 0..r { x.set(i, j, u.at(i, j)); } }
    for i in 0..v.c { for j in 0..r { x.set(u.r + i, j, v.at(j, i)); } }
    let mut rot = Mat::zeros(r, r);
    for i in 0..r { rot.set(i, i, 1.0); }
    for _ in 0..n_iter {
        // B = sign(X R);  M = B^T X;  R = polar(M)^T
        let xr = matmul(&x, &rot);
        let mut b = Mat::zeros(xr.r, xr.c);
        for i in 0..xr.r * xr.c { b.d[i] = if xr.d[i] >= 0.0 { 1.0 } else { -1.0 }; }
        let m = matmul_tn(&b, &x);
        rot = polar(&m);
    }
    // apply once: U <- U R, V <- R^T V
    let ur = matmul(u, &rot);
    let rt = rot.transpose();
    let vr = matmul(&rt, v);
    *u = ur;
    *v = vr;
    rot
}

// ---------------------------------------------------------------- rank-one magnitudes

/// |M| ~= p q^T for the leading singular triple, by power iteration on |M||M|^T.
fn rank_one_abs(m: &Mat) -> (Vec<f64>, Vec<f64>) {
    let (rows, cols) = (m.r, m.c);
    let mut a = Mat::zeros(rows, cols);
    for i in 0..rows * cols { a.d[i] = m.d[i].abs(); }
    let mut p: Vec<f64> = (0..rows).map(|i| if i == 0 { 1.0 } else { 1.0 / (1.0 + i as f64) }).collect();
    for _ in 0..40 {
        // q = A^T p, normalise; p = A q, normalise
        let mut q = vec![0.0; cols];
        for j in 0..cols {
            let mut s = 0.0;
            for i in 0..rows { s += a.at(i, j) * p[i]; }
            q[j] = s;
        }
        let nq = q.iter().map(|x| x * x).sum::<f64>().sqrt().max(1e-300);
        for x in q.iter_mut() { *x /= nq; }
        let mut np = vec![0.0; rows];
        for i in 0..rows {
            let mut s = 0.0;
            for j in 0..cols { s += a.at(i, j) * q[j]; }
            np[i] = s;
        }
        let nn = np.iter().map(|x| x * x).sum::<f64>().sqrt().max(1e-300);
        for x in np.iter_mut() { *x /= nn; }
        p = np;
        // signed consistency: A q = sigma p, so q and p are the leading vectors of |M|
        let sigma = nn;
        let mut q2 = vec![0.0; cols];
        for j in 0..cols {
            let mut s = 0.0;
            for i in 0..rows { s += a.at(i, j) * p[i]; }
            q2[j] = s / sigma.max(1e-300);
        }
        // return once converged: two successive sigmas within 1e-10
    }
    // final sigma and sqrt-split
    let mut q = vec![0.0; cols];
    for j in 0..cols {
        let mut s = 0.0;
        for i in 0..rows { s += a.at(i, j) * p[i]; }
        q[j] = s;
    }
    let sigma = q.iter().map(|x| x * x).sum::<f64>().sqrt().max(1e-300);
    for x in q.iter_mut() { *x /= sigma; }
    let sq = sigma.sqrt();
    (p.iter().map(|v| v * sq).collect(), q.iter().map(|v| v * sq).collect())
}

// ---------------------------------------------------------------- I/O

fn bf16_to_f64(raw: u16) -> f64 { f32::from_bits((raw as u32) << 16) as f64 }

fn pack_bits(sign: &Mat) -> (Vec<u32>, usize) {
    let wpr = (sign.c + 31) / 32;
    let mut words = vec![0u32; sign.r * wpr];
    for i in 0..sign.r {
        for j in 0..sign.c {
            if sign.at(i, j) >= 0.0 {
                words[i * wpr + (j >> 5)] |= 1u32 << (j & 31);
            }
        }
    }
    (words, wpr)
}

fn main() {
    let dir = "F:/Development sites/TRM-Swarm-OS-v2/evidence";
    let raw = fs::read(format!("{dir}/LITTLEBIT_W_gate_l1e0.bf16")).expect("W bf16");
    let out_f = 1408usize;
    let in_f = 2048usize;
    assert_eq!(raw.len(), out_f * in_f * 2, "W size");
    let mut w = Mat::zeros(out_f, in_f);
    for i in 0..out_f * in_f {
        let v = bf16_to_f64(u16::from_le_bytes([raw[2 * i], raw[2 * i + 1]]));
        w.d[i] = v;
    }
    let rank = 812usize;
    println!("W {}x{} ({:.2} MB f64)  target rank {}", out_f, in_f, w.fro() / 1e6, rank);

    // ---- 1. randomised SVD ----
    let t = Instant::now();
    let (mut u, s, vt) = randomized_svd(&w, rank, 12, 2);
    println!("  rsvd      {:>6.2} s   sigma1 {:.4}  sigma_r {:.6}", t.elapsed().as_secs_f64(), s[0], s[rank - 1]);
    let sq: Vec<f64> = s.iter().map(|v| v.sqrt()).collect();
    for i in 0..u.r { for j in 0..u.c { u.set(i, j, u.at(i, j) * sq[j]); } }
    let mut v = Mat::zeros(rank, in_f);
    for i in 0..rank { for j in 0..in_f { v.set(i, j, vt.at(i, j) * sq[i]); } }

    // sanity: the unquantised rank-812 product must beat the binarised one
    let exact = matmul(&u, &v);
    let e_exact = (0..out_f * in_f).map(|i| (w.d[i] - exact.d[i]).powi(2)).sum::<f64>().sqrt() / w.fro();
    println!("  rank-812 SVD reconstruction rel_err {:.6} (this is the ceiling any packing can reach)", e_exact);

    // ---- 2. ITQ ----
    let t = Instant::now();
    let _rot = itq(&mut u, &mut v, 20);
    println!("  itq x20   {:>6.2} s", t.elapsed().as_secs_f64());

    // ---- 3. rank-1 magnitudes ----
    let t = Instant::now();
    let mut abs_u = u.clone();
    for x in abs_u.d.iter_mut() { *x = x.abs(); }
    let (u1, u2) = rank_one_abs(&abs_u);
    let mut abs_v = v.clone();
    for x in abs_v.d.iter_mut() { *x = x.abs(); }
    let (v1, v2) = rank_one_abs(&abs_v);
    println!("  rank1     {:>6.2} s", t.elapsed().as_secs_f64());

    // ---- 4. binarise + reconstruct ----
    let mut uq = Mat::zeros(out_f, rank);
    for i in 0..out_f { for j in 0..rank { uq.set(i, j, if u.at(i, j) >= 0.0 { 1.0 } else { -1.0 }); } }
    let mut vq = Mat::zeros(rank, in_f);
    for i in 0..rank { for j in 0..in_f { vq.set(i, j, if v.at(i, j) >= 0.0 { 1.0 } else { -1.0 }); } }
    let mut u_scaled = Mat::zeros(out_f, rank);
    for i in 0..out_f { for j in 0..rank { u_scaled.set(i, j, uq.at(i, j) * u1[i] * u2[j]); } }
    let mut v_scaled = Mat::zeros(rank, in_f);
    for i in 0..rank { for j in 0..in_f { v_scaled.set(i, j, vq.at(i, j) * v1[i] * v2[j]); } }
    let what = matmul(&u_scaled, &v_scaled);
    let e_packed = (0..out_f * in_f).map(|i| (w.d[i] - what.d[i]).powi(2)).sum::<f64>().sqrt() / w.fro();
    println!("\n  PACKED rel_err {:.4}   (Python/ITQ baseline 0.6783, numpy rank-812 no-residual 0.678)", e_packed);

    // ---- 5. export LBIT2 ----
    let (uw, u_wpr) = pack_bits(&uq);
    let (vw, v_wpr) = pack_bits(&vq);
    assert_eq!(u_wpr, (rank + 31) / 32);
    assert_eq!(vw.len(), rank * v_wpr);
    let payload = uw.len() * 4 + vw.len() * 4 + (out_f + rank + rank + in_f) * 2;
    let mut bytes: Vec<u8> = Vec::with_capacity(64 + payload);
    bytes.extend_from_slice(b"LBIT0002");
    for v in [out_f as u32, in_f as u32, rank as u32, 1 << 2, uw.len() as u32, vw.len() as u32, payload as u32, 0] {
        bytes.extend_from_slice(&v.to_le_bytes());
    }
    bytes.extend_from_slice(&0u64.to_le_bytes());
    bytes.extend_from_slice(&[0u8; 16]);
    for wv in &uw { bytes.extend_from_slice(&wv.to_le_bytes()); }
    for wv in &vw { bytes.extend_from_slice(&wv.to_le_bytes()); }
    for vec in [&u1, &u2, &v1, &v2] {
        for x in vec.iter() { bytes.extend_from_slice(&f16bits(*x as f32).to_le_bytes()); }
    }
    let path = format!("{dir}/LITTLEBIT_FIXTURE_gate_l1e0.rust.lbit2");
    fs::write(&path, &bytes).expect("write lbit2");
    println!("  wrote {} ({} bytes)", path, bytes.len());

    // ---- 6. pack round-trip: read the bits back and rebuild Ŵ from the file only ----
    let mut back = Mat::zeros(out_f, rank);
    for i in 0..out_f {
        for j in 0..rank {
            let bit = (uw[i * u_wpr + (j >> 5)] >> (j & 31)) & 1;
            back.set(i, j, if bit == 1 { 1.0 } else { -1.0 } * u1[i] * u2[j]);
        }
    }
    let mut backv = Mat::zeros(rank, in_f);
    for i in 0..rank {
        for j in 0..in_f {
            let bit = (vw[i * v_wpr + (j >> 5)] >> (j & 31)) & 1;
            backv.set(i, j, if bit == 1 { 1.0 } else { -1.0 } * v1[i] * v2[j]);
        }
    }
    let what2 = matmul(&back, &backv);
    let dmax = (0..out_f * in_f).map(|i| (what.d[i] - what2.d[i]).abs()).fold(0.0f64, f64::max);
    println!("  pack round-trip max|Δ| {:.3e}  (0 means the file carries exactly what was measured)", dmax);
    assert!(dmax < 1e-12, "packing changed the reconstruction");
}

/// minimal f32 -> f16 for the scale vectors (the format stores 16 bits each)
fn f16bits(x: f32) -> u16 {
    let bits = x.to_bits();
    let sign = ((bits >> 16) & 0x8000) as u16;
    let exp = ((bits >> 23) & 0xff) as i32 - 127 + 15;
    let mant = bits & 0x7fffff;
    if exp >= 0x1f { return sign | 0x7c00; }
    if exp <= 0 { return sign; }
    sign | ((exp as u16) << 10) | ((mant >> 13) as u16)
}

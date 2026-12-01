// substrate-bench — the four tiers the platform claims to run as one, measured separately and then under contention.
//
//   cpu      FMA throughput on a fixed working set          (GFLOP/s)
//   ram      streaming copy of a large buffer                (GB/s)
//   storage  buffered sequential read from a large file      (GB/s)
//   all      all three at once, in threads, reporting each    <- the "as one" number
//
// The GPU leg is measured by tools/littlebit_parity (it owns the wgpu device) and the voltage rails by polling
// /system, so this binary stays dependency-free and measures only what a std binary can measure honestly.
use std::io::Read;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::Arc;
use std::time::Instant;

fn cpu_leg(seconds: f64) -> f64 {
    // 8 independent FMA chains so the loop is not latency-bound, on a 4096-element working set (fits L1).
    let n = 4096usize;
    let mut a = vec![0.0f64; n];
    let mut b = vec![0.0f64; n];
    for i in 0..n { a[i] = (i as f64) * 1e-6; b[i] = 1.0 + (i as f64) * 1e-9; }
    let mut acc = [0.0f64; 8];
    let t0 = Instant::now();
    let mut iters: u64 = 0;
    while t0.elapsed().as_secs_f64() < seconds {
        for _ in 0..1000 {
            let chunk = n / 8;
            for k in 0..8 {
                let mut x = acc[k];
                let lo = k * chunk;
                for i in lo..(lo + chunk) { x = x.mul_add(b[i], a[i]); }
                acc[k] = x;
            }
        }
        iters += 1000;
    }
    let el = t0.elapsed().as_secs_f64();
    std::hint::black_box(&acc);
    // one FMA = 2 flops, n per inner pass
    (iters as f64 * n as f64 * 2.0) / el / 1e9
}

fn ram_leg(bytes: usize) -> f64 {
    let mut src = vec![1.0f64; bytes / 8];
    let mut dst = vec![0.0f64; bytes / 8];
    let t0 = Instant::now();
    dst.copy_from_slice(&src);
    let el = t0.elapsed().as_secs_f64();
    std::hint::black_box(&dst);
    src[0] = 2.0;
    // read + write: a copy moves twice the buffer, and reporting one side halves the number
    (2.0 * bytes as f64 / 1e9) / el
}

fn storage_leg(path: &str, target_bytes: u64) -> (f64, u64) {
    let mut f = std::fs::File::open(path).expect("open storage target");
    let mut buf = vec![0u8; 8 << 20];
    let mut total: u64 = 0;
    let t0 = Instant::now();
    loop {
        match f.read(&mut buf) {
            Ok(0) => break,
            Ok(n) => {
                total += n as u64;
                if total >= target_bytes { break; }
            }
            Err(_) => break,
        }
    }
    let el = t0.elapsed().as_secs_f64();
    (total as f64 / 1e9 / el, total)
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let mode = args.get(1).map(|s| s.as_str()).unwrap_or("all");
    let secs: f64 = args.get(2).and_then(|s| s.parse().ok()).unwrap_or(3.0);
    let storage_path = args.get(3).cloned().unwrap_or_else(|| "F:/models/gpt-oss-20b/gpt-oss-20b-MXFP4.gguf".to_string());
    let storage_bytes: u64 = args.get(4).and_then(|s| s.parse().ok()).unwrap_or(1_000_000_000);

    match mode {
        "cpu" => println!("cpu_gflops {:.2}", cpu_leg(secs)),
        "ram" => println!("ram_gbps {:.2}", ram_leg(512 << 20)),
        "storage" => {
            let (g, b) = storage_leg(&storage_path, storage_bytes);
            println!("storage_gbps {:.2} bytes {}", g, b);
        }
        _ => {
            // ALL AT ONCE: three tiers contending for the same machine. Each reports its own number, and the
            // comparison against the solo runs is the measurement — "all work as one" is a contention claim.
            let stop = Arc::new(AtomicBool::new(false));
            let cpu_out = Arc::new(AtomicU64::new(0));
            let ram_out = Arc::new(AtomicU64::new(0));
            let st_out = Arc::new(AtomicU64::new(0));
            let mut hs = Vec::new();
            {
                let (s, o) = (stop.clone(), cpu_out.clone());
                let a = secs;
                hs.push(std::thread::spawn(move || {
                    let v = cpu_leg(a);
                    o.store((v * 100.0) as u64, Ordering::Relaxed);
                    s.store(true, Ordering::Relaxed);
                }));
            }
            {
                let (s, o) = (stop.clone(), ram_out.clone());
                hs.push(std::thread::spawn(move || {
                    let mut best = 0.0f64;
                    while !s.load(Ordering::Relaxed) {
                        let v = ram_leg(256 << 20);
                        if v > best { best = v; }
                    }
                    o.store((best * 100.0) as u64, Ordering::Relaxed);
                }));
            }
            {
                let (s, o) = (stop.clone(), st_out.clone());
                let p = storage_path.clone();
                hs.push(std::thread::spawn(move || {
                    let mut best = 0.0f64;
                    while !s.load(Ordering::Relaxed) {
                        let (g, _) = storage_leg(&p, 400_000_000);
                        if g > best { best = g; }
                    }
                    o.store((best * 100.0) as u64, Ordering::Relaxed);
                }));
            }
            for h in hs { let _ = h.join(); }
            println!("concurrent_cpu_gflops {:.2}", cpu_out.load(Ordering::Relaxed) as f64 / 100.0);
            println!("concurrent_ram_gbps {:.2}", ram_out.load(Ordering::Relaxed) as f64 / 100.0);
            println!("concurrent_storage_gbps {:.2}", st_out.load(Ordering::Relaxed) as f64 / 100.0);
        }
    }
}

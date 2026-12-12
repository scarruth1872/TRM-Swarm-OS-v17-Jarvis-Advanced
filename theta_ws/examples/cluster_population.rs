//! Cluster the theta-embeddings population (50k models) with deterministic
//! k-means and report per-cluster composition.
//! Usage: cargo run --release --example cluster_population -- <population.txt> [k] [iters]
use std::collections::BTreeMap;
use theta_ws::embeddings::{kmeans, load_embeddings};

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let path = args.get(1).cloned().unwrap_or_else(|| "/tmp/theta_emb/population.txt".into());
    let k: usize = args.get(2).and_then(|s| s.parse().ok()).unwrap_or(8);
    let iters: usize = args.get(3).and_then(|s| s.parse().ok()).unwrap_or(25);

    let embs = load_embeddings(&path).expect("load embeddings");
    println!("loaded {} embeddings (dim {})", embs.len(), embs[0].latent.len());

    // Unit-normalize: latent direction carries the model-family signal; raw
    // norms have a heavy tail (median 0.57, max >2000) that hijacks centroids.
    let data: Vec<Vec<f32>> = embs
        .iter()
        .map(|e| {
            let n: f32 = e.latent.iter().map(|v| v * v).sum::<f32>().sqrt();
            let n = n.max(1e-9);
            e.latent.iter().map(|v| v / n).collect()
        })
        .collect();
    let t0 = std::time::Instant::now();
    let assign = kmeans(&data, k, iters, 0x7E724_0000_0000_001).expect("kmeans");
    println!("k-means done in {:.1}s", t0.elapsed().as_secs_f32());

    // Per-cluster composition.
    let mut sizes = vec![0usize; k];
    let mut domains: Vec<BTreeMap<String, usize>> = (0..k).map(|_| BTreeMap::new()).collect();
    let mut types: Vec<BTreeMap<String, usize>> = (0..k).map(|_| BTreeMap::new()).collect();
    for (emb, a) in embs.iter().zip(&assign) {
        let c = *a;
        sizes[c] += 1;
        *domains[c].entry(emb.domain.clone()).or_default() += 1;
        *types[c].entry(emb.model_type.clone()).or_default() += 1;
    }
    let top = |m: &BTreeMap<String, usize>| -> String {
        let mut v: Vec<(&String, &usize)> = m.iter().collect();
        v.sort_by(|a, b| b.1.cmp(a.1));
        v.iter()
            .take(3)
            .map(|(s, c)| format!("{s}:{c}"))
            .collect::<Vec<_>>()
            .join(", ")
    };
    println!("\n{:<3} {:>7}  {:<38} {}", "k", "size", "top domains", "top model_types");
    for c in 0..k {
        println!("{:<3} {:>7}  {:<38} {}", c, sizes[c], top(&domains[c]), top(&types[c]));
    }
}
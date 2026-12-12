//! Model-inventory embeddings: line-based loader + deterministic k-means.
//!
//! Pairs with `tools/parquet_to_lines.py`, which converts a
//! `weightspacelabs/theta-embeddings` population parquet into:
//! `<idx> <domain> <task_group> <model_type> <f1> ... <f128>` per line.
//! Zero dependencies, no_std-friendly parsing, deterministic clustering.

/// One model's embedding + coarse metadata.
#[derive(Debug, Clone)]
pub struct Embedding {
    pub idx: u64,
    pub domain: String,
    pub task_group: String,
    pub model_type: String,
    pub latent: Vec<f32>,
}

/// Parse the line-based population format.
pub fn load_embeddings(path: &str) -> Result<Vec<Embedding>, String> {
    let text = std::fs::read_to_string(path).map_err(|e| format!("read {path}: {e}"))?;
    let mut out = Vec::new();
    for (lineno, line) in text.lines().enumerate() {
        let line = line.trim_end();
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        let mut it = line.split_whitespace();
        let idx: u64 = it
            .next()
            .and_then(|s| s.parse().ok())
            .ok_or_else(|| format!("line {}: bad idx", lineno + 1))?;
        let domain = it.next().unwrap_or("unknown").to_string();
        let task_group = it.next().unwrap_or("unknown").to_string();
        let model_type = it.next().unwrap_or("unknown").to_string();
        let latent: Vec<f32> = it.filter_map(|s| s.parse().ok()).collect();
        if latent.is_empty() {
            return Err(format!("line {}: no latent floats", lineno + 1));
        }
        out.push(Embedding { idx, domain, task_group, model_type, latent });
    }
    if out.is_empty() {
        return Err("no embeddings parsed".into());
    }
    Ok(out)
}

fn dist2(a: &[f32], b: &[f32]) -> f32 {
    a.iter()
        .zip(b)
        .map(|(x, y)| (x - y) * (x - y))
        .sum()
}

/// Deterministic k-means (Euclidean). Initial centroids via k-means++ D²
/// sampling driven by an LCG (robust to outliers compared with farthest-point
/// sampling). Returns the cluster assignment per input row.
pub fn kmeans(data: &[Vec<f32>], k: usize, iters: usize, seed: u64) -> Result<Vec<usize>, String> {
    if k == 0 || data.is_empty() {
        return Err("kmeans: need data and k >= 1".into());
    }
    let dim = data[0].len();
    if data.iter().any(|r| r.len() != dim) {
        return Err("kmeans: ragged input".into());
    }
    // k-means++ init: first centroid = point 0; each next centroid sampled
    // with probability proportional to squared distance to the nearest chosen.
    let mut seed = seed;
    let mut rand_f32 = || {
        seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
        ((seed >> 33) as f32 + 1.0) / ((1u32 << 31) as f32 + 2.0)
    };
    let mut centroids: Vec<Vec<f32>> = vec![data[0].clone()];
    while centroids.len() < k {
        let mut weights: Vec<f32> = Vec::with_capacity(data.len());
        let mut total = 0.0f32;
        for row in data {
            let d = centroids.iter().map(|c| dist2(row, c)).fold(f32::INFINITY, |a, b| a.min(b));
            weights.push(d);
            total += d;
        }
        // Sample one index by the weights (deterministic via LCG).
        let target = rand_f32() * total;
        let mut acc = 0.0f32;
        let mut pick = data.len() - 1;
        for (i, w) in weights.iter().enumerate() {
            acc += w;
            if acc >= target {
                pick = i;
                break;
            }
        }
        centroids.push(data[pick].clone());
    }
    let mut assign = vec![0usize; data.len()];
    for _ in 0..iters.max(1) {
        // Assign.
        let mut changed = false;
        for (i, row) in data.iter().enumerate() {
            let mut best = 0usize;
            let mut best_d = f32::INFINITY;
            for (c, cent) in centroids.iter().enumerate() {
                let d = dist2(row, cent);
                if d < best_d {
                    best_d = d;
                    best = c;
                }
            }
            if assign[i] != best {
                changed = true;
            }
            assign[i] = best;
        }
        // Update.
        let mut sums = vec![vec![0.0f32; dim]; k];
        let mut counts = vec![0usize; k];
        for (i, row) in data.iter().enumerate() {
            let c = assign[i];
            counts[c] += 1;
            for (j, v) in row.iter().enumerate() {
                sums[c][j] += *v;
            }
        }
        for c in 0..k {
            if counts[c] > 0 {
                let n = counts[c] as f32;
                for j in 0..dim {
                    centroids[c][j] = sums[c][j] / n;
                }
            }
        }
        if !changed {
            break;
        }
    }
    Ok(assign)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn kmeans_separates_two_blobs() {
        let mut data = Vec::new();
        for i in 0..20 {
            let base = if i < 10 { 0.0 } else { 10.0 };
            data.push(vec![base + (i as f32) * 0.01, base]);
        }
        let assign = kmeans(&data, 2, 25, 1).unwrap();
        assert!(assign.iter().take(10).all(|&a| a == assign[0]));
        assert!(assign.iter().skip(10).all(|&a| a == assign[10]));
        assert_ne!(assign[0], assign[10]);
    }

    #[test]
    fn kmeans_deterministic() {
        let data: Vec<Vec<f32>> = (0..50)
            .map(|i| vec![(i as f32) * 0.1, ((i * 7) % 13) as f32 * 0.3])
            .collect();
        let a = kmeans(&data, 3, 10, 42).unwrap();
        let b = kmeans(&data, 3, 10, 42).unwrap();
        assert_eq!(a, b);
    }

    #[test]
    fn load_rejects_bad_lines() {
        let dir = std::env::temp_dir().join("theta_ws_emb_test");
        let _ = std::fs::create_dir_all(&dir);
        let p = dir.join("bad.txt");
        std::fs::write(&p, "notanint text generative bert\n").unwrap();
        assert!(load_embeddings(p.to_str().unwrap()).is_err());
        let p2 = dir.join("ok.txt");
        std::fs::write(
            &p2,
            "0 text generative bert 0.1 0.2 0.3\n1 vision cls vit 0.4 0.5 0.6\n",
        )
        .unwrap();
        let embs = load_embeddings(p2.to_str().unwrap()).unwrap();
        assert_eq!(embs.len(), 2);
        assert_eq!(embs[0].model_type, "bert");
        assert_eq!(embs[1].latent, vec![0.4, 0.5, 0.6]);
    }
}
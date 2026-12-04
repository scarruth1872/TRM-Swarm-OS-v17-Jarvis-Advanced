//! In-process evidence retrieval — the last Python dependency in the decision path, removed.
//!
//! WHY
//! ---
//! `local_inference::evidence_for` used to fetch documents from the Python Council API on
//! :8099. Measured cost of that dependency (same directive, twice each way):
//!
//!     :8099 UP    "cover the watchdog with a regression test"  -> CONSENSUS  A12/R1  (x2)
//!     :8099 DOWN  same directive                               -> REJECTED   A1/R13 (x2)
//!
//! So the council's verdict depended on a Python process reached over HTTP — against the
//! platform's own doctrine — while `/council/propose` reported `evidence_used: 0`, hiding it.
//!
//! HOW
//! ---
//! The Python retriever already persists `data/council_evidence_index.json`: 558 paragraph
//! chunks from 105 files, each with its 768-dim vector. That file is reused as-is, so nothing
//! is re-embedded at startup and the ranking is identical by construction:
//!
//!   * query embedded with nomic-embed-text on :8593 (one vector, same model)
//!   * cosine over the stored vectors, floor 0.30, top-k — same numbers as `retrieve()`
//!
//! An empty result still means "no evidence found", never "evidence supports this".

use std::io::{Read, Write};
use std::net::TcpStream;
use std::sync::OnceLock;
use std::time::Duration;

const EMB_HOST: &str = "127.0.0.1";
const EMB_PORT: u16 = 8593;
/// Same floor as swarm_v2/core/evidence_retriever.py::retrieve(min_score=0.30).
const MIN_SCORE: f32 = 0.30;

struct Chunk {
    source: String,
    text: String,
    vec: Vec<f32>,
}

static INDEX: OnceLock<Vec<Chunk>> = OnceLock::new();

fn index_path() -> Option<std::path::PathBuf> {
    if let Ok(p) = std::env::var("TRM_EVIDENCE_INDEX") {
        let pb = std::path::PathBuf::from(p);
        return pb.exists().then_some(pb);
    }
    // The council binary runs with its own crate directory as cwd, so walk upward. DISCOVER the newest version
    // instead of listing filenames: the previous version hardcoded v4→v3→v2→v1, so the next build would be
    // silently ignored and the retriever would answer from an older corpus while the manifest said otherwise.
    let mut dir = std::env::current_dir().ok()?;
    for _ in 0..5 {
        let data = dir.join("data");
        let mut best: Option<(u32, std::path::PathBuf)> = None;
        if let Ok(rd) = std::fs::read_dir(&data) {
            for e in rd.flatten() {
                let name = e.file_name().to_string_lossy().to_string();
                if let Some(rest) = name.strip_prefix("council_evidence_index_v") {
                    if let Some(num) = rest.strip_suffix(".json").and_then(|s| s.parse::<u32>().ok()) {
                        let p = e.path();
                        if best.as_ref().map(|(b, _)| num > *b).unwrap_or(true) {
                            best = Some((num, p));
                        }
                    }
                }
            }
        }
        if let Some((_, p)) = best {
            return Some(p);
        }
        let base = data.join("council_evidence_index.json");
        if base.exists() {
            return Some(base);
        }
        if !dir.pop() {
            break;
        }
    }
    None
}

fn load() -> Vec<Chunk> {
    let path = match index_path() {
        Some(p) => p,
        None => {
            eprintln!("[evidence] index not found — retrieval disabled, verdicts will run without citations");
            return Vec::new();
        }
    };
    let raw = match std::fs::read_to_string(&path) {
        Ok(r) => r,
        Err(e) => {
            eprintln!("[evidence] cannot read {}: {}", path.display(), e);
            return Vec::new();
        }
    };
    let v: serde_json::Value = match serde_json::from_str(&raw) {
        Ok(v) => v,
        Err(e) => {
            eprintln!("[evidence] index is not valid JSON: {}", e);
            return Vec::new();
        }
    };
    let arr = match v.get("chunks").and_then(|c| c.as_array()) {
        Some(a) => a,
        None => return Vec::new(),
    };
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        let source = item.get("source").and_then(|x| x.as_str()).unwrap_or("?").to_string();
        let text = item.get("text").and_then(|x| x.as_str()).unwrap_or("").to_string();
        let vec: Vec<f32> = match item.get("vec").and_then(|x| x.as_array()) {
            Some(a) => a.iter().filter_map(|n| n.as_f64().map(|f| f as f32)).collect(),
            None => continue,
        };
        if vec.is_empty() || text.is_empty() {
            continue;
        }
        out.push(Chunk { source, text, vec });
    }
    let _ = LOADED_FROM.set(path.file_name().map(|n| n.to_string_lossy().to_string()).unwrap_or_default());
    eprintln!("[evidence] native index loaded: {} chunks from {}", out.len(), path.display());
    out
}

fn chunks() -> &'static Vec<Chunk> {
    INDEX.get_or_init(load)
}

/// The file the running process actually loaded its vectors from.
///
/// `index_path()` answers "which file would be used if we loaded now"; the vectors in memory came from whatever was
/// present when `load()` first ran. After a rebuild those differ, and reporting the discovered name beside the loaded
/// count produced a payload that said v6 while serving v5's 2,994 chunks. A reader deserves the file that is in use and
/// a flag saying a restart is needed to pick up the new one.
static LOADED_FROM: std::sync::OnceLock<String> = std::sync::OnceLock::new();

fn json_escape(s: &str) -> String {
    let mut o = String::with_capacity(s.len() + 8);
    for c in s.chars() {
        match c {
            '"' => o.push_str("\\\""),
            '\\' => o.push_str("\\\\"),
            '\n' => o.push_str("\\n"),
            '\r' => o.push_str("\\r"),
            '\t' => o.push_str("\\t"),
            c if (c as u32) < 0x20 => o.push(' '),
            c => o.push(c),
        }
    }
    o
}

/// Embed one query with the same model the index was built with.
fn embed_query(query: &str) -> Option<Vec<f32>> {
    let addr = format!("{}:{}", EMB_HOST, EMB_PORT);
    let mut s = TcpStream::connect(&addr).ok()?;
    let _ = s.set_read_timeout(Some(Duration::from_secs(30)));
    let _ = s.set_write_timeout(Some(Duration::from_secs(10)));
    let body = format!("{{\"input\":[\"{}\"]}}", json_escape(query));
    let req = format!(
        "POST /embeddings HTTP/1.1\r\nHost: {}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
        addr,
        body.len(),
        body
    );
    s.write_all(req.as_bytes()).ok()?;
    let mut raw = String::new();
    let _ = s.read_to_string(&mut raw);

    let body_start = raw.find("\r\n\r\n").map(|i| i + 4).unwrap_or(0);
    let body = &raw[body_start..];
    let (a, b) = match (body.find('['), body.rfind(']')) {
        (Some(a), Some(b)) if b > a => (a, b + 1),
        _ => return None,
    };
    let v: serde_json::Value = serde_json::from_str(&body[a..b]).ok()?;
    let first = v.get(0)?;
    let mut emb = first.get("embedding")?;
    // llama-server nests the vector: [[768 floats]]
    while emb.as_array().map(|x| x.len() == 1).unwrap_or(false)
        && emb.get(0).map(|x| x.is_array()).unwrap_or(false)
    {
        emb = emb.get(0)?;
    }
    let out: Vec<f32> = emb
        .as_array()?
        .iter()
        .filter_map(|n| n.as_f64().map(|f| f as f32))
        .collect();
    (!out.is_empty()).then_some(out)
}

/// Public wrapper so the continuum path shares the exact same query embedding.
/// Duplicating the llama-server request shape in a second module is how two retrievers drift apart.
pub fn embed_query_pub(query: &str) -> Option<Vec<f32>> {
    embed_query(query)
}

fn cosine(a: &[f32], b: &[f32]) -> f32 {
    if a.len() != b.len() || a.is_empty() {
        return 0.0;
    }
    let (mut dot, mut na, mut nb) = (0.0f32, 0.0f32, 0.0f32);
    for i in 0..a.len() {
        dot += a[i] * b[i];
        na += a[i] * a[i];
        nb += b[i] * b[i];
    }
    if na == 0.0 || nb == 0.0 {
        return 0.0;
    }
    dot / (na.sqrt() * nb.sqrt())
}

/// Compact "[source] snippet" block for the top-k chunks.
/// Empty string means retrieval is unavailable or found nothing — callers must treat that as
/// "no evidence", never as "evidence supports this".
/// Which ranker answers: "continuum" (integer facet dot over the K3CX artefact) by default when it is
/// loaded, "f32" to force the previous path. Measured before switching: the continuum keeps 0.944
/// recall@10 of the f32 ranking at 4.0x less memory and served 4/4 platform facts (docs/TRM_Continuum_Rust_2026-11-24.md).
/// Public name of the ranker that would answer right now ("continuum" or "f32"), so the proposal
/// record can state which one produced its citations instead of leaving a reader to infer it.
pub fn ranker_name() -> &'static str {
    if ranker().eq_ignore_ascii_case("f32") {
        "f32"
    } else if crate::continuum::loaded().is_some() {
        "continuum(i8 facets, i32 dot)"
    } else {
        "f32(fallback: no continuum)"
    }
}

fn ranker() -> &'static str {
    std::env::var("TRM_EVIDENCE_RANKER")
        .map(|s| Box::leak(s.into_boxed_str()) as &'static str)
        .unwrap_or("continuum")
}

pub fn evidence_for(query: &str, k: usize) -> String {
    // Caught by `empty_query_returns_no_evidence` after the ranker swap: the embedder happily embeds the
    // empty string, so without this guard an empty query returned a full evidence block from whichever
    // ranker ran first. An empty query must mean "no evidence", never "here is the nearest thing".
    if query.trim().is_empty() {
        return String::new();
    }
    // The continuum path is tried first; an empty result from it is NOT treated as "no evidence" unless
    // it actually answered, so a missing artefact falls through to the f32 index rather than silently
    // blanking every citation.
    if !ranker().eq_ignore_ascii_case("f32") {
        if let Some(c) = crate::continuum::loaded() {
            if let Some(block) = c.evidence_for(query, k, MIN_SCORE) {
                if !block.trim().is_empty() {
                    return block;
                }
            }
        }
    }
    let cs = chunks();
    if cs.is_empty() || query.trim().is_empty() {
        return String::new();
    }
    let qv = match embed_query(query) {
        Some(v) => v,
        None => return String::new(),
    };
    let mut scored: Vec<(f32, &Chunk)> = cs
        .iter()
        .map(|c| (cosine(&qv, &c.vec), c))
        .filter(|(s, _)| *s >= MIN_SCORE)
        .collect();
    scored.sort_by(|a, b| b.0.partial_cmp(&a.0).unwrap_or(std::cmp::Ordering::Equal));

    let mut out = String::new();
    for (_, c) in scored.into_iter().take(k.max(1)) {
        let snip: String = c.text.chars().take(240).collect();
        out.push_str(&format!("[{}] {}\n", c.source, snip.replace('\n', " ")));
    }
    out
}

/// Number of indexed chunks, for health reporting.
pub fn index_size() -> usize {
    chunks().len()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cosine_is_exact_for_identical_vectors() {
        let v = vec![0.5f32, -0.25, 0.75];
        assert!((cosine(&v, &v) - 1.0).abs() < 1e-6);
        let w = vec![-0.5f32, 0.25, -0.75];
        assert!((cosine(&v, &w) + 1.0).abs() < 1e-6);
        assert_eq!(cosine(&v, &[0.0, 0.0, 0.0]), 0.0);
        assert_eq!(cosine(&v, &[1.0]), 0.0);
    }

    #[test]
    fn empty_query_returns_no_evidence() {
        assert_eq!(evidence_for("", 2), "");
    }
}


/// One retrieval hit, with the source it came from and the cosine that justified it.
#[derive(Debug, Clone)]
pub struct Hit {
    pub source: String,
    pub text: String,
    pub score: f32,
}

/// Top-k chunks by cosine against the query embedding, above [`MIN_SCORE`].
///
/// This is the same ranking `evidence_for` uses, exposed as structure instead of prose so a reader pipeline can
/// attach offsets and citations rather than parse a formatted string back apart.
pub fn search(query: &str, k: usize) -> Vec<Hit> {
    let Some(qv) = embed_query(query) else {
        return Vec::new();
    };
    let mut scored: Vec<Hit> = chunks()
        .iter()
        .filter_map(|c| {
            let s = cosine(&qv, &c.vec);
            (s >= MIN_SCORE).then(|| Hit { source: c.source.clone(), text: c.text.clone(), score: s })
        })
        .collect();
    scored.sort_by(|a, b| b.score.partial_cmp(&a.score).unwrap_or(std::cmp::Ordering::Equal));
    scored.truncate(k.max(1));
    scored
}

/// Chunks found by CONTENT-WORD OVERLAP rather than embedding similarity.
///
/// Measured 2026-12-02: `search` is cosine-only with MIN_SCORE, so a sentence that exists verbatim in the corpus was
/// not retrieved for its own claim — three of twelve true claims were abstained on with 87 and 513 candidate sentences
/// considered and **coverage 0.0**, because the chunk holding the sentence never made the top-k. An embedding is a
/// summary of a whole chunk; a short claim that states one sentence of a long chunk can rank below 50 chunks of
/// vaguely related prose. Overlap on the claim's own content words is the signal that finds it.
///
/// Uses `claims::content_tokens`, the same tokenizer `coverage` scores with, so a sentence found here cannot then
/// score zero on a tokenisation mismatch.
pub fn search_lexical(query: &str, k: usize) -> Vec<Hit> {
    let qt: Vec<String> = trm_uefi_kernel::claims::content_tokens(query);
    if qt.is_empty() {
        return Vec::new();
    }
    let mut scored: Vec<Hit> = chunks()
        .iter()
        .filter_map(|c| {
            let ct: Vec<String> = trm_uefi_kernel::claims::content_tokens(&c.text);
            let hit = qt.iter().filter(|t| ct.contains(t)).count();
            let frac = hit as f32 / qt.len() as f32;
            (frac >= LEXICAL_MIN_COVERAGE).then(|| Hit {
                source: c.source.clone(),
                text: c.text.clone(),
                score: frac,
            })
        })
        .collect();
    // Ties are the norm here (many chunks contain the same words), so keep a wide pool and let the caller score
    // sentences: a narrower cut is what silently discarded the chunk holding the claim.
    scored.sort_by(|a, b| b.score.partial_cmp(&a.score).unwrap_or(std::cmp::Ordering::Equal));
    scored.truncate(k.max(1).max(50));
    scored
}

/// Minimum share of the claim's content words a chunk must contain to be returned lexically.
///
/// 0.80, not the 0.60 a sentence needs to count as "about the claim": the arm exists to find the chunk that STATES
/// the claim, and at 0.60 dozens of loosely related chunks tie at the top, so an arbitrary 10 were kept and the
/// source could still fall outside them (measured 2026-12-02: unchanged results after widening the pool).
const LEXICAL_MIN_COVERAGE: f32 = 0.80;

/// Maximal Marginal Relevance selection over the retrieved candidates.
///
/// Greedy: each step takes the chunk maximising `lambda * sim(query, c) - (1 - lambda) * max sim(c, chosen)`.
/// With `lambda = 1.0` this is plain top-k; with lower values it prefers chunks that say something new. The
/// redundancy between the returned chunks is computed by the caller from the scores this function reports, so
/// a "diverse" summary can be checked rather than asserted.
pub fn mmr(query: &str, k: usize, lambda: f32, pool: usize) -> Vec<Hit> {
    let candidates = search(query, pool.max(k));
    if candidates.len() <= 1 {
        return candidates;
    }
    let Some(qv) = embed_query(query) else {
        return Vec::new();
    };
    let lam = lambda.clamp(0.0, 1.0);
    // Vectors for the candidates, ALIGNED TO `candidates`. The previous version filtered `chunks()` and collected
    // in CHUNK order, then indexed the result by candidate index, so the redundancy term compared unrelated pairs and
    // MMR degenerated toward top-k: measured 2026-12-04, MMR was "less redundant" on only 3 of 8 queries with
    // differences of 0.002-0.022, which is noise. A diversity method that never sees the right vectors cannot
    // diversify, and the harness was right to fail it.
    let all = chunks();
    let pool_vecs: Vec<Option<&Vec<f32>>> = candidates
        .iter()
        .map(|h| all.iter().find(|c| c.source == h.source && c.text == h.text).map(|c| &c.vec))
        .collect();

    let mut chosen: Vec<usize> = Vec::new();
    let mut remaining: Vec<usize> = (0..candidates.len()).collect();
    while chosen.len() < k && !remaining.is_empty() {
        let mut best_idx = 0usize;
        let mut best_val = f32::NEG_INFINITY;
        for (pos, &ci) in remaining.iter().enumerate() {
            let rel = candidates[ci].score;
            let red = chosen
                .iter()
                .filter_map(|&cj| {
                    let a = pool_vecs.get(ci).copied().flatten()?;
                    let b = pool_vecs.get(cj).copied().flatten()?;
                    Some(cosine(a, b))
                })
                .fold(0.0f32, f32::max);
            let val = lam * rel - (1.0 - lam) * red;
            if val > best_val {
                best_val = val;
                best_idx = pos;
            }
        }
        chosen.push(remaining.remove(best_idx));
    }
    chosen.into_iter().map(|i| candidates[i].clone()).collect()
}

/// Pairwise redundancy of a hit list: mean cosine between distinct chunks. Used to prove that MMR is actually
/// less repetitive than plain top-k rather than merely claiming to be.
pub fn mean_pairwise_redundancy(hits: &[Hit]) -> f32 {
    let all = chunks();
    let vecs: Vec<&Vec<f32>> = hits
        .iter()
        .filter_map(|h| all.iter().find(|c| c.source == h.source && c.text == h.text).map(|c| &c.vec))
        .collect();
    if vecs.len() < 2 {
        return 0.0;
    }
    let mut sum = 0.0f32;
    let mut n = 0usize;
    for i in 0..vecs.len() {
        for j in (i + 1)..vecs.len() {
            sum += cosine(vecs[i], vecs[j]);
            n += 1;
        }
    }
    if n > 0 { sum / n as f32 } else { 0.0 }
}


/// Corpus freshness, so staleness is a reported number instead of an invisible cause.
///
/// A stale index cannot be seen in any verdict it produces: retrieval finds nothing for a document written after the
/// last build, and the checker honestly answers UNKNOWN. That reads as caution and is really an out-of-date corpus —
/// it is what made tasks 585 and 591 look like broken reasoners. Nothing here rebuilds anything; it only measures the
/// gap and says how many documents are newer than the index that is being used.
pub fn status() -> serde_json::Value {
    let mtime_s = |p: &std::path::Path| -> u64 {
        std::fs::metadata(p)
            .ok()
            .and_then(|m| m.modified().ok())
            .and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok())
            .map(|d| d.as_secs())
            .unwrap_or(0)
    };

    let idx = index_path();
    let idx_mtime = idx.as_ref().map(|p| mtime_s(p)).unwrap_or(0);

    // repo root: the nearest ancestor holding both `data` and `docs`, walked the same way index_path walks
    let mut root: Option<std::path::PathBuf> = None;
    if let Ok(mut dir) = std::env::current_dir() {
        for _ in 0..5 {
            if dir.join("data").is_dir() && dir.join("docs").is_dir() {
                root = Some(dir.clone());
                break;
            }
            if !dir.pop() {
                break;
            }
        }
    }

    let mut total_docs = 0usize;
    let mut stale_docs = 0usize;
    let mut newest: Option<(u64, String)> = None;
    if let Some(r) = &root {
        if let Ok(rd) = std::fs::read_dir(r.join("docs")) {
            for e in rd.flatten() {
                let p = e.path();
                if p.extension().map(|x| x == "md").unwrap_or(false) {
                    total_docs += 1;
                    let m = mtime_s(&p);
                    if idx_mtime > 0 && m > idx_mtime {
                        stale_docs += 1;
                    }
                    let name = p.file_name().map(|n| n.to_string_lossy().to_string()).unwrap_or_default();
                    if newest.as_ref().map(|(t, _)| m > *t).unwrap_or(true) {
                        newest = Some((m, name));
                    }
                }
            }
        }
    }

    // NB: no binding may be named `chunks` here — it would shadow the chunks() fn that the LOADED_FROM lookup needs.
    let (n_chunks, n_files) = {
        let c = chunks();
        let mut set = std::collections::BTreeSet::new();
        for x in c.iter() {
            set.insert(x.source.clone());
        }
        (c.len(), set.len())
    };

    let discovered = idx
        .as_ref()
        .and_then(|p| p.file_name().map(|n| n.to_string_lossy().to_string()))
        .unwrap_or_else(|| "none".to_string());
    // the file in use is the one load() read, which is not necessarily the one discovery would pick now
    let _ = chunks(); // ensures load() has run, so LOADED_FROM is set when it succeeded
    let index_file = LOADED_FROM
        .get()
        .cloned()
        .filter(|s| !s.is_empty())
        .unwrap_or_else(|| discovered.clone());

    serde_json::json!({
        "index_file": index_file,
        "index_file_discovered": discovered,
        "reload_required": discovered != index_file,
        "chunks": n_chunks,
        "files": n_files,
        "index_age_s": if idx_mtime > 0 { now_s().saturating_sub(idx_mtime) } else { 0 },
        "docs_on_disk": total_docs,
        "docs_newer_than_index": stale_docs,
        "newest_doc": newest.map(|(_, n)| n).unwrap_or_default(),
        "stale": stale_docs > 0,
        // the sentence a reader needs, in the API rather than in a wiki page
        "semantics": "docs_newer_than_index>0 means retrieval cannot cite those documents: a claim about them answers UNKNOWN, which reads as caution and is an out-of-date corpus. reload_required means a newer index exists on disk that this process has not loaded",
        "rebuild": "python tools/build_council_index.py --out v<N+1>; evidence_index.rs discovers the highest vN",
    })
}

fn now_s() -> u64 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0)
}

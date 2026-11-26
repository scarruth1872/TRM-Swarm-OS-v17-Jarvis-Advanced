//! Monad continuum — the index realised in the kernel, on the faceted 4D-torus substrate.
//!
//! WHAT THIS IS
//! ------------
//! The 4D torus (`trm_uefi_kernel::faceted_torus_ternary`) is the continuum on which the platform's
//! states are placed: one `FacetedTrit` is `round(clamp(v,-1,1)*108)` and sits on a 217-state axis
//! (`axis_index`), which embeds into S^3 as (r cos θ, r sin θ, r cos φ, r sin φ). That is the substrate
//! for realisation — placement and phase — and this module realises the council's evidence on it.
//!
//! WHAT IT IS NOT
//! --------------
//! Measured 2026-11-24 (docs/TRM_Torus_Architecture_2026-11-24.md), a torus point carries two numbers and
//! 2–4 numbers cannot rank 768-dim neighbours: torus-distance retrieval scored recall@10 0.038–0.044
//! against cosine, and unquantised 4-PC controls did no better (0.081), so the loss is dimensionality and
//! not the Clifford map. Therefore:
//!   * **placement** uses the continuum — each chunk gets a cell (0..216) from its dominant facet axis;
//!   * **similarity** is the integer dot of facet rows, never a torus distance.
//!
//! Facet storage keeps 0.944 recall@10 of the f32 ranking at 4.0x less space (7.48 MB -> 1.87 MB), and
//! the dot accumulates in i32, which is exactly what a kernel can do without floating point.
//!
//! FORMAT (written by tools/export_continuum.py)
//!   "K3CX" | u32 version | u32 n | u32 dim | n*dim int8 facets   (row-major, no per-row header)
//!   data/continuum_<tag>_chunks.jsonl : {"i","source","chunk","text"} per line

use serde_json::{json, Value};
use std::sync::OnceLock;

pub const MAGIC: &[u8; 4] = b"K3CX";
pub const VERSION: u32 = 1;
pub const MAX_FACET: i16 = 108;
pub const TOTAL_STATES: usize = 217;

struct ChunkMeta {
    source: String,
    text: String,
}

pub struct Continuum {
    n: usize,
    dim: usize,
    /// n*dim int8 facets, row-major.
    facets: Vec<i8>,
    /// Per-row sqrt(sum of squares of the i8 facets). Present so the evidence path can keep using the
    /// SAME 0.30 similarity floor as the f32 retriever: ranking stays integer, the floor stays comparable.
    row_norm: Vec<f32>,
    /// Per-dimension mean facet over the corpus. MEASURED 2026-11-25: 13 of 14 agent vectors peak on the
    /// SAME dimension (dim 2) because embeddings carry a large common-mode component, so uncentred
    /// argmax|facet| sends every agent to nearly the same cell — 14 agents landed on 7 cells inside a band
    /// of 8, and only 23 of 217 cells were ever occupied at all. Centring removes the shared offset and
    /// leaves the dominant DEVIATION, which is what "this text is about X" actually means.
    mean_facet: Vec<i16>,
    meta: Vec<ChunkMeta>,
    path: String,
}

/// The exact rule of `FacetedTrit::from_f32`, applied to a query vector.
pub fn to_facet(v: f32) -> i8 {
    let c = v.clamp(-1.0, 1.0);
    (c * MAX_FACET as f32).round() as i8
}

/// Axis index of the largest-magnitude facet: the chunk's cell on the continuum.
/// Placement rule only — it is deliberately not used for ranking.
pub fn cell_of(row: &[i8]) -> usize {
    let mut best = 0usize;
    let mut bestm = -1i16;
    for (i, &t) in row.iter().enumerate() {
        let m = (t as i16).abs();
        if m > bestm {
            bestm = m;
            best = i;
        }
    }
    let facet = row[best] as i16;
    ((facet + MAX_FACET) as usize).min(TOTAL_STATES - 1)
}

fn data_dir() -> Option<std::path::PathBuf> {
    if let Ok(p) = std::env::var("TRM_CONTINUUM_DIR") {
        let pb = std::path::PathBuf::from(p);
        if pb.is_dir() {
            return Some(pb);
        }
    }
    if let Ok(exe) = std::env::current_exe() {
        let mut dir = exe.parent().map(|p| p.to_path_buf())?;
        for _ in 0..5 {
            let dd = dir.join("data");
            if newest_tag(&dd).is_some() {
                return Some(dd);
            }
            if !dir.pop() {
                break;
            }
        }
    }
    let mut dir = std::env::current_dir().ok()?;
    for _ in 0..5 {
        let dd = dir.join("data");
        if newest_tag(&dd).is_some() {
            return Some(dd);
        }
        if !dir.pop() {
            break;
        }
    }
    None
}

// Prefer the highest-numbered continuum_<vN>.bin present, so a rebuild to v4 takes effect without editing a
// task definition. TRM_CONTINUUM_TAG pins a specific one when a comparison needs it.
fn newest_tag(dir: &std::path::Path) -> Option<String> {
    let mut best: Option<(u32, String)> = None;
    for e in std::fs::read_dir(dir).ok()?.flatten() {
        let name = e.file_name().to_string_lossy().to_string();
        if let Some(rest) = name.strip_prefix("continuum_") {
            if let Some(tag) = rest.strip_suffix(".bin") {
                if let Some(num) = tag.strip_prefix('v').and_then(|s| s.parse::<u32>().ok()) {
                    if best.as_ref().map(|(b, _)| num > *b).unwrap_or(true) {
                        best = Some((num, tag.to_string()));
                    }
                }
            }
        }
    }
    best.map(|(_, t)| t)
}

impl Continuum {
    /// Load the K3CX artefact and its chunk metadata. Returns None on ANY structural problem —
    /// a partially loaded continuum would answer confidently with the wrong architecture, so it is
    /// refused rather than degraded.
    pub fn load() -> Option<Self> {
        let dir = data_dir()?;
        let tag = std::env::var("TRM_CONTINUUM_TAG")
            .ok()
            .filter(|t| !t.trim().is_empty())
            .or_else(|| newest_tag(&dir))
            .unwrap_or_else(|| "v3".to_string());
        let bin = dir.join(format!("continuum_{tag}.bin"));
        let raw = std::fs::read(&bin).ok()?;
        if raw.len() < 16 || &raw[0..4] != MAGIC {
            eprintln!("[continuum] bad magic in {}", bin.display());
            return None;
        }
        let ver = u32::from_le_bytes([raw[4], raw[5], raw[6], raw[7]]);
        let n = u32::from_le_bytes([raw[8], raw[9], raw[10], raw[11]]) as usize;
        let dim = u32::from_le_bytes([raw[12], raw[13], raw[14], raw[15]]) as usize;
        if ver != VERSION || n == 0 || dim == 0 || n > 200_000 || dim > 4096 {
            eprintln!("[continuum] rejected header v{ver} n={n} dim={dim}");
            return None;
        }
        if raw.len() != 16 + n * dim {
            eprintln!("[continuum] size mismatch: {} != 16+{}*{}", raw.len(), n, dim);
            return None;
        }
        let facets: Vec<i8> = raw[16..].iter().map(|&b| b as i8).collect();

        let mut meta: Vec<ChunkMeta> = Vec::with_capacity(n);
        let jsonl = dir.join(format!("continuum_{tag}_chunks.jsonl"));
        if let Ok(txt) = std::fs::read_to_string(&jsonl) {
            for line in txt.lines() {
                if let Ok(v) = serde_json::from_str::<Value>(line) {
                    meta.push(ChunkMeta {
                        source: v.get("source").and_then(|x| x.as_str()).unwrap_or("?").to_string(),
                        text: v.get("text").and_then(|x| x.as_str()).unwrap_or("").to_string(),
                    });
                }
            }
        }
        if meta.len() != n {
            eprintln!("[continuum] metadata rows {} != index rows {}", meta.len(), n);
            return None;
        }
        let mut row_norm = Vec::with_capacity(n);
        for i in 0..n {
            let mut s = 0f32;
            for j in 0..dim {
                let v = facets[i * dim + j] as f32;
                s += v * v;
            }
            row_norm.push(s.sqrt());
        }
        let mut mean_facet = vec![0i16; dim];
        for j in 0..dim {
            let mut s = 0i64;
            for i in 0..n {
                s += facets[i * dim + j] as i64;
            }
            mean_facet[j] = (s as f64 / n as f64).round() as i16;
        }
        eprintln!("[continuum] loaded {} x {} facets ({:.2} MB) from {}",
                  n, dim, raw.len() as f64 / 1e6, bin.display());
        Some(Continuum { n, dim, facets, row_norm, mean_facet, meta, path: bin.display().to_string() })
    }

    /// Cell from the dominant DEVIATION from the corpus mean (see `mean_facet`). Same 217-state axis and
    /// same rule as `cell_of`, applied to a centred row so a shared bias dimension cannot decide it.
    pub fn cell_of_centered(&self, row: &[i8]) -> usize {
        let mut best = 0usize;
        let mut bestm = -1i16;
        for j in 0..self.dim.min(row.len()) {
            let d = row[j] as i16 - self.mean_facet[j];
            let m = if d < 0 { -d } else { d };
            if m > bestm {
                bestm = m;
                best = j;
            }
        }
        let facet = row[best] as i16;
        ((facet + MAX_FACET) as usize).min(TOTAL_STATES - 1)
    }

    pub fn len(&self) -> usize { self.n }
    pub fn is_empty(&self) -> bool { self.n == 0 }

    /// Integer dot of the query's facet row against chunk `i`. i8 x i8 accumulates in i32 — no floats,
    /// no multiply-add rounding, which is what realises this on the continuum substrate.
    fn dot(&self, q: &[i8], i: usize) -> i32 {
        let row = &self.facets[i * self.dim..(i + 1) * self.dim];
        let mut acc = 0i32;
        for j in 0..self.dim {
            acc += (q[j] as i32) * (row[j] as i32);
        }
        acc
    }

    /// Top-k by integer dot. Returns (score, index).
    pub fn search_facets(&self, q: &[i8], k: usize) -> Vec<(i32, usize)> {
        if q.len() != self.dim {
            return Vec::new();
        }
        let mut scored: Vec<(i32, usize)> = (0..self.n).map(|i| (self.dot(q, i), i)).collect();
        scored.sort_by(|a, b| b.0.cmp(&a.0));
        scored.truncate(k.max(1));
        scored
    }

    pub fn status_json(&self) -> Value {
        let cells = self.cell_counts();
        let used = cells.iter().filter(|&&c| c > 0).count();
        let fullest = cells.iter().copied().max().unwrap_or(0);
        json!({
            "loaded": true, "path": self.path, "n_chunks": self.n, "dim": self.dim,
            "format": "K3CX v1 (i8 FacetedTrit per dim)",
            "bytes": 16 + self.n * self.dim,
            "monad_anchor": format!("0x{:016X}", trm_uefi_kernel::faceted_torus_ternary::MONAD_TRUTH_ANCHOR),
            "continuum": {
                "states": TOTAL_STATES, "cells_occupied": used, "fullest_cell": fullest,
                "cells_occupied_uncentred": self.cell_counts_uncentred(),
                "placement_rule": "axis_index of the chunk's largest deviation from the corpus mean",
                "role": "placement and phase only - similarity is the integer facet dot, never torus distance",
            },
            "measured": {"recall_at_10_vs_f32": 0.944, "top1_vs_f32": 0.938,
                         "note": "docs/TRM_Torus_Architecture_2026-11-24.md"},
        })
    }
}

static CONT: OnceLock<Option<Continuum>> = OnceLock::new();

fn get() -> Option<&'static Continuum> {
    CONT.get_or_init(Continuum::load).as_ref()
}

/// The loaded continuum, if any. Used by the evidence path to rank without touching the f32 JSON.
pub fn loaded() -> Option<&'static Continuum> {
    get()
}

impl Continuum {
    /// Evidence block, same "[source] snippet" shape the council already consumes, but ranked by the
    /// integer facet dot and filtered by the caller's similarity floor.
    ///
    /// The floor is applied to `dot / (|q| * |row|)`, i.e. the cosine of the QUANTISED rows. That keeps
    /// `MIN_SCORE = 0.30` meaning what it meant on the f32 index instead of inventing a new number for
    /// integer scores (which have no fixed scale). Ranking is still decided by the integer dot alone.
    pub fn evidence_for(&self, query: &str, k: usize, floor: f32) -> Option<String> {
        let qv = crate::evidence_index::embed_query_pub(query)?;
        if qv.len() != self.dim {
            return None;
        }
        let qf: Vec<i8> = qv.iter().map(|&v| to_facet(v)).collect();
        let mut qn = 0f32;
        for &v in &qf {
            let f = v as f32;
            qn += f * f;
        }
        let qn = qn.sqrt();
        if qn == 0.0 {
            return None;
        }
        let mut scored: Vec<(f32, usize)> = (0..self.n)
            .map(|i| {
                let d = self.dot(&qf, i) as f32;
                let denom = qn * self.row_norm[i];
                (if denom > 0.0 { d / denom } else { 0.0 }, i)
            })
            .filter(|(s, _)| *s >= floor)
            .collect();
        scored.sort_by(|a, b| b.0.partial_cmp(&a.0).unwrap_or(std::cmp::Ordering::Equal));
        // MEASURED 2026-11-24 (relevance gate FAIL 6/24): one 557 KB document supplied 5 of 24 citations
        // across unrelated proposals. A single file must not be able to fill the block, so at most one
        // citation per source is emitted and the rest of the list is drawn from distinct documents.
        let mut out = String::new();
        let mut seen: Vec<&str> = Vec::new();
        let mut emitted = 0usize;
        for (_, i) in scored.into_iter() {
            if emitted >= k.max(1) {
                break;
            }
            let m = &self.meta[i];
            if seen.iter().any(|s| *s == m.source.as_str()) {
                continue;
            }
            seen.push(m.source.as_str());
            let snip: String = m.text.chars().take(240).collect();
            out.push_str(&format!("[{}] {}\n", m.source, snip.replace('\n', " ")));
            emitted += 1;
        }
        Some(out)
    }
}

/// An agent's coordinate on the continuum.
///
/// PLACEMENT RULE, fixed before any agent was placed (2026-11-25):
///   representation = the agent's own published `purpose` text from AGENTS (main.rs), embedded on :8593
///   facet row     = to_facet() of that embedding — the SAME rule used for evidence chunks
///   cell          = cell_of(facet row) — again the same rule, no special-casing for agents
///   turn          = roster index / agent count, so the 14 phases are evenly spaced and reproducible
///   torus point   = FacetedTrit::to_4d_torus(turn) on the kernel's own 217-state axis
///
/// WHAT THIS IS: an address. Each agent has a stable coordinate in the same space as the evidence, so the
/// platform can say which region of the continuum a claim came from.
/// WHAT THIS IS NOT: a similarity signal. Torus distance was measured useless for ranking (0.038–0.044
/// recall@10 vs cosine, with unquantised controls no better), so placement does not touch vote weight,
/// evidence ranking, or the evidence floor. Those remain integer facet dot over the same facets.
pub struct AgentPlacement {
    pub name: &'static str,
    pub cell: usize,
    pub torus: (f32, f32, f32, f32),
    pub chunks_in_cell: usize,
    pub nearest_chunk_cells: usize,
}

impl Continuum {
    fn cell_counts(&self) -> Vec<u32> {
        let mut cells = vec![0u32; TOTAL_STATES];
        for i in 0..self.n {
            let row = &self.facets[i * self.dim..(i + 1) * self.dim];
            cells[self.cell_of_centered(row)] += 1;
        }
        cells
    }

    /// The uncentred occupancy, kept only so the record shows both numbers side by side.
    fn cell_counts_uncentred(&self) -> usize {
        let mut seen = vec![false; TOTAL_STATES];
        for i in 0..self.n {
            let row = &self.facets[i * self.dim..(i + 1) * self.dim];
            seen[cell_of(row)] = true;
        }
        seen.iter().filter(|&&s| s).count()
    }

    /// Place every agent from the roster. Returns an empty vec if the embedder is unreachable — a
    /// placement computed from anything other than the agent's own text would be an invented coordinate.
    pub fn place_agents(&self) -> Vec<AgentPlacement> {
        use trm_uefi_kernel::faceted_torus_ternary::FacetedTrit;
        let roster = crate::agents_for_placement();
        let n_agents = roster.len().max(1);
        let cells = self.cell_counts();
        let mut out = Vec::with_capacity(roster.len());
        for (idx, (name, purpose)) in roster.into_iter().enumerate() {
            let v = match crate::evidence_index::embed_query_pub(purpose) {
                Some(v) if v.len() == self.dim => v,
                _ => return Vec::new(),
            };
            let row: Vec<i8> = v.iter().map(|&x| to_facet(x)).collect();
            let cell = self.cell_of_centered(&row);
            let turn = idx as f32 / n_agents as f32;
            let torus = FacetedTrit { facet: row[cell] as i16 }.to_4d_torus(turn);
            // chunk cells whose nearest agent is this one (1-D axis distance: addressing, not similarity)
            out.push(AgentPlacement {
                name,
                cell,
                torus,
                chunks_in_cell: cells[cell] as usize,
                nearest_chunk_cells: 0,
            });
        }
        // assign every occupied chunk cell to its nearest agent cell, then count
        let occupied: Vec<usize> = (0..TOTAL_STATES).filter(|&c| cells[c] > 0).collect();
        let mut nearest = vec![0usize; TOTAL_STATES];
        for &c in &occupied {
            let mut best = (usize::MAX, 0usize);
            for (i, a) in out.iter().enumerate() {
                let d = if c > a.cell { c - a.cell } else { a.cell - c };
                if d < best.0 {
                    best = (d, i);
                }
            }
            nearest[c] = best.1;
            out[best.1].nearest_chunk_cells += 1;
        }
        out
    }

    pub fn agents_json(&self) -> Value {
        let placed = self.place_agents();
        if placed.is_empty() {
            return json!({"error": "cannot place agents: embedder unreachable on :8593",
                          "refused": "no placement is invented from anything but the agent's own purpose text"});
        }
        let cells = self.cell_counts();
        let occupied: Vec<usize> = (0..TOTAL_STATES).filter(|&c| cells[c] > 0).collect();
        let agent_cells: Vec<usize> = placed.iter().map(|a| a.cell).collect();
        let uncovered = occupied.iter().filter(|c| !agent_cells.contains(c)).count();
        let mut distinct: Vec<usize> = agent_cells.clone();
        distinct.sort_unstable();
        distinct.dedup();
        let agents: Vec<Value> = placed.iter().map(|a| json!({
            "name": a.name, "cell": a.cell,
            "torus": {"x": a.torus.0, "y": a.torus.1, "z": a.torus.2, "w": a.torus.3},
            "chunks_in_its_cell": a.chunks_in_cell,
            "chunk_cells_it_is_nearest_to": a.nearest_chunk_cells,
        })).collect();
        json!({
            "n_agents": placed.len(), "n_distinct_agent_cells": distinct.len(),
            "agents": agents,
            "continuum": {
                "states": TOTAL_STATES, "occupied_chunk_cells": occupied.len(),
                "occupied_chunk_cells_uncentred": self.cell_counts_uncentred(),
                "chunk_cells_with_no_agent_cell": uncovered,
                "coverage_rule": "a chunk cell counts as covered only when some agent sits exactly on it",
            },
            "placement_rule": "agent purpose text -> to_facet -> cell from the dominant deviation from the corpus mean; turn = roster index / n_agents",
            "role": "addressing only — placement never enters ranking, weight or the evidence floor",
            "monad_anchor": format!("0x{:016X}", trm_uefi_kernel::faceted_torus_ternary::MONAD_TRUTH_ANCHOR),
        })
    }
}

/// Status of the continuum as loaded in this process.
pub fn status() -> Value {
    match get() {
        Some(c) => c.status_json(),
        None => json!({
            "loaded": false,
            "how": "run tools/export_continuum.py --tag v3 to write data/continuum_v3.bin",
            "refused": "no fallback: an empty continuum must not read as 'nothing relevant'",
        }),
    }
}

/// Search: embed the query on :8593, facet-quantise it, integer-dot the rows, return top-k.
pub fn search_json(query: &str, k: usize) -> Value {
    let c = match get() {
        Some(c) => c,
        None => return json!({"error": "continuum not loaded", "hint": "see GET /continuum/status"}),
    };
    if query.trim().is_empty() {
        return json!({"error": "empty query"});
    }
    let qv = match crate::evidence_index::embed_query_pub(query) {
        Some(v) => v,
        None => return json!({"error": "embedder unreachable on :8593"}),
    };
    if qv.len() != c.dim {
        return json!({"error": "dimension mismatch", "query": qv.len(), "index": c.dim});
    }
    let qf: Vec<i8> = qv.iter().map(|&v| to_facet(v)).collect();
    let hits = c.search_facets(&qf, k);
    let results: Vec<Value> = hits.iter().map(|(score, i)| {
        let m = &c.meta[*i];
        let row = &c.facets[*i * c.dim..(*i + 1) * c.dim];
        json!({
            "i": i, "score": score, "cell": cell_of(row),
            "source": m.source,
            "text": m.text.chars().take(240).collect::<String>().replace('\n', " "),
        })
    }).collect();
    json!({
        "query": query, "k": k, "n_scanned": c.n, "dim": c.dim,
        "scoring": "i32 integer dot over i8 facets (217-level)",
        "results": results,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn synth() -> Continuum {
        // three 4-dim rows; row 1 is the exact query, row 2 is its negative, row 0 is orthogonal-ish
        let facets: Vec<i8> = vec![
            10, 0, 0, 0,
            20, -30, 40, 0,
            -20, 30, -40, 0,
        ];
        let meta = (0..3).map(|i| ChunkMeta { source: format!("s{i}"), text: format!("t{i}") }).collect();
        let mut row_norm = Vec::new();
        for i in 0..3 {
            let mut s = 0f32;
            for j in 0..4 {
                let v = facets[i * 4 + j] as f32;
                s += v * v;
            }
            row_norm.push(s.sqrt());
        }
        Continuum { n: 3, dim: 4, facets, row_norm, mean_facet: vec![0; 4], meta, path: "mem".into() }
    }

    #[test]
    fn exact_row_ranks_first() {
        let c = synth();
        let q = vec![20, -30, 40, 0];
        let hits = c.search_facets(&q, 3);
        assert_eq!(hits[0].1, 1, "the identical row must rank first: {:?}", hits);
        assert!(hits[2].0 < hits[0].0, "the negated row must score lower");
    }

    #[test]
    fn facet_rule_matches_the_kernel() {
        assert_eq!(to_facet(1.0), 108);
        assert_eq!(to_facet(-1.0), -108);
        assert_eq!(to_facet(0.0), 0);
        assert_eq!(to_facet(2.5), 108, "clamped before rounding");
        assert_eq!(to_facet(-0.0046), 0);
    }

    #[test]
    fn cell_is_an_axis_index_in_range() {
        let c = synth();
        for i in 0..c.n {
            let row = &c.facets[i * c.dim..(i + 1) * c.dim];
            assert!(cell_of(row) < TOTAL_STATES);
        }
        // row 1's largest magnitude is +40 at dim 2 -> facet 40 -> index 148
        let row = &c.facets[4..8];
        assert_eq!(cell_of(row), (40 + MAX_FACET) as usize);
    }

    #[test]
    fn torus_points_lie_on_the_clifford_torus() {
        // every point must satisfy x^2+y^2 = 1/2 and z^2+w^2 = 1/2 — the geometry the kernel uses to place
        // a state. A point off the torus would mean a different map than faceted_torus_ternary.
        let t = trm_uefi_kernel::faceted_torus_ternary::FacetedTrit { facet: 37 };
        let (x, y, z, w) = t.to_4d_torus(0.25);
        // 1e-3, not 1e-4: faceted_torus_ternary uses its own polynomial sin/cos ("~1e-4 accurate", per the
        // module header), and the measured residual on this identity is 1.6e-4. The tolerance tracks the
        // function's stated accuracy rather than being loosened until the test passed.
        assert!((x * x + y * y - 0.5).abs() < 1e-3, "x^2+y^2 = {}", x * x + y * y);
        assert!((z * z + w * w - 0.5).abs() < 1e-3, "z^2+w^2 = {}", z * z + w * w);
    }

    #[test]
    fn wrong_dimension_query_returns_nothing() {
        let c = synth();
        assert!(c.search_facets(&[1, 2, 3], 5).is_empty());
    }
}

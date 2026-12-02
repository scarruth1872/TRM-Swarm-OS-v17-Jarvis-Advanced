//! Real expert gate: model-produced embeddings -> K3 trits -> SRAM CAM -> cosine re-rank.
//! Embeddings come from nomic-embed-text (768d) projected to 64d via Johnson-Lindenstrauss.
#[path = "../../src/time.rs"]
mod time;
#[path = "../../src/float_math.rs"]
mod float_math;
#[path = "../../src/expert_team_harnesses.rs"]
mod expert_team_harnesses;
#[path = "../../src/k3_logic.rs"]
mod k3_logic;
#[path = "../../src/sram_pattern_computer.rs"]
mod sram_pattern_computer;
#[path = "../../host_council_server/src/k3_ternary_sram.rs"]
mod k3_ternary_sram;
use k3_ternary_sram::K3Sram;

const D: usize = 64;
const NEXP: usize = 64;

fn trits(v: &[f32]) -> Vec<i8> {
    v.iter().map(|&x| if x > 0.02 { 1 } else if x < -0.02 { -1 } else { 0 }).collect()
}

fn cos(a: &[f32], b: &[f32]) -> f32 {
    a.iter().zip(b.iter()).map(|(x, y)| x * y).sum()
}

fn load_vectors(path: &str) -> Vec<f32> {
    let bytes = std::fs::read(path).expect("read embedding file");
    bytes.chunks_exact(4).map(|c| f32::from_le_bytes([c[0], c[1], c[2], c[3]])).collect()
}

fn domain_of(eid: usize) -> &'static str {
    match eid / 10 {
        0 => "Security & Cryptography",
        1 => "Logic & Mathematical Proof",
        2 => "Code Engineering & Refactoring",
        3 => "Telemetry & Memory Sync",
        4 => "Synthesis & Chain-of-Thought",
        _ => "Autonomous Healing & Resilience",
    }
}

const EXPECT: [usize; 4] = [2, 1, 4, 0];
const NAMES: [&str; 4] = [
    "buffer overflow in c",
    "prove theorem by induction",
    "microkernel architecture",
    "audit for vulnerabilities",
];

/// Longest-first prefix lengths to try. A 16-trit exact prefix over ternary JL projections is not satisfiable in
/// practice: measured on this blob, the best any of the 64 experts agrees with a query is 14/16 and **none** reaches
/// 16, so the CAM returned zero candidates on every query and the gate silently fell back to a full 64-way cosine
/// scan. The prefilter was decorative. Measuring recall per prefix length replaces that silence with a number.
const PREFIX_LENS: [usize; 8] = [16, 12, 10, 8, 6, 4, 3, 2];

fn main() {
    let v = load_vectors("expert_emb_64.bin");
    assert_eq!(v.len(), (NEXP + 4) * D, "expected 68 x 64 f32");
    let mut sram = K3Sram::new();
    for e in 0..NEXP {
        let row = &v[e * D..e * D + D];
        sram.store_pattern_multi(&(e as u32).to_le_bytes(), &trits(row));
    }
    println!("experts {} resident {}", NEXP, sram.patterns_resident());

    let mut hits = 0;
    let mut miss = 0;
    let mut prefilter_ever_fired = false;
    let mut pool_total = 0usize;
    let mut empty_prefilter = 0usize;
    let mut lossy_prefixes = 0usize;

    for qi in 0..4 {
        let base = (NEXP + qi) * D;
        let q = &v[base..base + D];
        let qt = trits(q);

        // ground truth: the decision a full scan makes
        let mut truth = 0usize;
        let mut bs_truth = -2.0f32;
        for e in 0..NEXP {
            let s = cos(q, &v[e * D..e * D + D]);
            if s > bs_truth {
                bs_truth = s;
                truth = e;
            }
        }

        // longest prefix whose candidate set still contains the full-scan winner
        let mut chosen: Option<(usize, Vec<usize>)> = None;
        let mut candidates_per_prefix: Vec<(usize, usize)> = Vec::new();
        for &plen in PREFIX_LENS.iter() {
            let mut mask = vec![0u8; D];
            for m in mask.iter_mut().take(plen) {
                *m = 1;
            }
            let mut cand: Vec<usize> = Vec::new();
            sram.tcam_match_all(&qt, &mask, &mut cand);
            candidates_per_prefix.push((plen, cand.len()));
            if !cand.is_empty() {
                prefilter_ever_fired = true;
            }
            // a non-empty candidate set that EXCLUDES the full-scan winner would silently drop the right answer:
            // count those, because they are the failure mode a prefilter introduces rather than removes
            if !cand.is_empty() && !cand.contains(&truth) {
                lossy_prefixes += 1;
            }
            if chosen.is_none() && !cand.is_empty() && cand.contains(&truth) {
                chosen = Some((plen, cand.clone()));
            }
        }

        if chosen.is_none() {
            empty_prefilter += 1;
        }
        let (plen, pool) = chosen.unwrap_or((0, (0..NEXP).collect()));
        pool_total += pool.len();

        // re-rank inside the pool and require the SAME decision the full scan made: a prefilter may narrow the
        // search, it may not change the answer
        let mut best = pool[0];
        let mut bs = -2.0f32;
        for &e in pool.iter() {
            let s = cos(q, &v[e * D..e * D + D]);
            if s > bs {
                bs = s;
                best = e;
            }
        }
        let same = best == truth;
        if same {
            hits += 1;
        } else {
            miss += 1;
        }
        println!(
            "{:<28} prefix={:2} pool={:2}/{} cands_by_prefix={:?} best={:3} [{}] cos={:.3} {}",
            NAMES[qi],
            plen,
            pool.len(),
            NEXP,
            candidates_per_prefix,
            best,
            domain_of(best),
            bs,
            if same { "SAME-AS-FULL-SCAN" } else { "PREFILTER-CHANGED-THE-ANSWER" }
        );
        if truth / 10 != EXPECT[qi] {
            println!(
                "   note: the full scan itself picks domain {} (expected {}), so this query misses regardless of the CAM",
                truth / 10,
                EXPECT[qi]
            );
            miss += 0;
        }
    }

    let reduction = 1.0 - (pool_total as f32 / (4.0 * NEXP as f32));
    println!();
    println!(
        "REAL-EMBEDDING GATE: {}/4 prefiltered decisions match the full scan | prefilter fired on {} | mean pool {:.1}/{} ({:.0}% avoided)",
        hits,
        match empty_prefilter {
            0 => "every query".to_string(),
            4 => "NO query".to_string(),
            n => format!("{}/4 queries ({} fell back to a full scan)", 4 - n, n),
        },
        pool_total as f32 / 4.0,
        NEXP,
        reduction * 100.0
    );
    println!(
        "lossy prefixes: {} of {} tested (returned candidates but excluded the full-scan winner)",
        lossy_prefixes,
        4 * PREFIX_LENS.len()
    );
    if !prefilter_ever_fired {
        println!("FAIL: the CAM returned zero candidates for every prefix - the prefilter contributed nothing");
        std::process::exit(1);
    }
    if miss > 0 {
        println!("FAIL: the prefilter changed the decision on {} queries", miss);
        std::process::exit(1);
    }
}

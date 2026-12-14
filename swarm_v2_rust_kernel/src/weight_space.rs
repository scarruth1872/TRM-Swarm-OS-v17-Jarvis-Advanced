//! TRM Swarm OS — Weight-Space Distillation Council Hook
//!
//! Proposes `(teacher, strategy, λ)` combos over checkpoints found in a
//! manifest, distills student variants with `theta_ws` (training-free,
//! weight-space only), scores each variant with:
//!
//! 1. a built-in weight-space proxy scorer (teacher alignment + student
//!    preservation), and optionally
//! 2. an external evaluator command (any existing benchmark; `{variant}`
//!    placeholder receives the variant's safetensors path),
//!
//! then feeds the top-ranked variants to the 14-agent Native Swarm Council
//! (K3 ternary voting, PBFT quorum >= 10, Monad sealing). Variants that
//! reach consensus are written to the output directory as safetensors.
//!
//! Manifest format (line-based, sovereign, no JSON):
//!
//! ```text
//! # comment
//! teacher /path/to/teacher_a.safetensors
//! teacher /path/to/teacher_b.safetensors
//! student /path/to/student.safetensors
//! ```

use std::collections::BTreeMap;
use std::process::Command;

use theta_ws::{distill, write_safetensors, DistillStrategy, StateDict};

use crate::council::{NativeSwarmCouncil, ProposalCategory};

/// A checkpoint role + path from the manifest.
#[derive(Debug, Clone)]
pub struct ManifestEntry {
    pub role: String,
    pub path: String,
}

/// Parse a line-based manifest.
pub fn parse_manifest(text: &str) -> Vec<ManifestEntry> {
    text.lines()
        .map(str::trim)
        .filter(|l| !l.is_empty() && !l.starts_with('#'))
        .filter_map(|l| {
            let mut parts = l.split_whitespace();
            let role = parts.next()?.to_lowercase();
            let path = parts.next()?.to_string();
            if role != "teacher" && role != "student" {
                return None;
            }
            Some(ManifestEntry { role, path })
        })
        .collect()
}

/// Load a safetensors file into a theta_ws StateDict (sorted by name).
fn load_state(path: &str) -> Result<StateDict, String> {
    let map = theta_ws::read_safetensors(path)?;
    Ok(map.into_iter().collect())
}

/// One proposed distillation variant and its scores.
#[derive(Debug, Clone)]
pub struct Variant {
    pub student: String,
    pub teacher: String,
    pub strategy: DistillStrategy,
    #[allow(dead_code)] // retained for reporting/serialization
    pub lambda: Option<f32>,
    pub proxy_score: f32,
    pub external_score: Option<f32>,
    pub data: StateDict,
}

impl Variant {
    /// Composite ranking score: external eval wins when available.
    pub fn rank_score(&self) -> f32 {
        match self.external_score {
            Some(e) => e,
            None => self.proxy_score,
        }
    }

    pub fn label(&self) -> String {
        let base = |p: &str| {
            p.rsplit('/')
                .next()
                .unwrap_or(p)
                .trim_end_matches(".safetensors")
                .to_string()
        };
        let strat = match self.strategy {
            DistillStrategy::Copy => "copy".to_string(),
            DistillStrategy::ScaleAlign => "scale-align".to_string(),
            DistillStrategy::TaskVector { lambda } => format!("task-vector λ={lambda:.2}"),
            DistillStrategy::Slerp { lambda } => format!("slerp λ={lambda:.2}"),
        };
        format!("{} <- {} via {}", base(&self.student), base(&self.teacher), strat)
    }
}

/// Built-in weight-space proxy component: preservation of the student's
/// per-layer norms (1 - mean relative drift over updated layers).
pub fn student_preservation(student: &StateDict, updated: &StateDict) -> f32 {
    let mut drift_sum = 0.0f32;
    let mut drift_n = 0usize;
    for (name, st) in student {
        let Some((_, up)) = updated.iter().find(|(n, _)| n == name) else {
            continue;
        };
        if st.shape != up.shape || st.data.is_empty() || st.data == up.data {
            continue;
        }
        let ns: f32 = st.data.iter().map(|x| x * x).sum::<f32>().sqrt();
        let nu: f32 = up.data.iter().map(|x| x * x).sum::<f32>().sqrt();
        if ns > 0.0 {
            drift_sum += ((nu - ns) / ns).abs();
            drift_n += 1;
        }
    }
    if drift_n == 0 {
        1.0
    } else {
        (1.0 - (drift_sum / drift_n as f32).min(1.0)).clamp(0.0, 1.0)
    }
}

/// Mean cosine alignment of the updated layers against the teacher layers.
pub fn teacher_alignment(updated: &StateDict, teacher: &StateDict) -> f32 {
    let mut sum = 0.0f32;
    let mut n = 0usize;
    for (name, up) in updated {
        let Some((_, tt)) = teacher.iter().find(|(t, _)| t == name) else {
            continue;
        };
        if up.shape == tt.shape && !up.data.is_empty() {
            sum += theta_ws::cosine(&up.data, &tt.data);
            n += 1;
        }
    }
    if n == 0 {
        0.0
    } else {
        (sum / n as f32).clamp(0.0, 1.0)
    }
}

/// Enumerate every (student, teacher, strategy, λ) combo from the manifest.
pub fn propose_variants(
    manifest: &[ManifestEntry],
    lambdas: &[f32],
    eval_cmd: Option<&str>,
    keep: usize,
) -> Result<Vec<Variant>, String> {
    let teachers: Vec<&ManifestEntry> = manifest.iter().filter(|e| e.role == "teacher").collect();
    let students: Vec<&ManifestEntry> = manifest.iter().filter(|e| e.role == "student").collect();
    if teachers.is_empty() || students.is_empty() {
        return Err("manifest needs at least one teacher and one student".into());
    }

    // Pass 1: score every (student, teacher, strategy) combo WITHOUT retaining
    // the variant weights — large checkpoints would OOM if all variants were
    // materialized at once. Only scores/labels are kept.
    struct Combo {
        student_path: String,
        teacher_path: String,
        strategy: DistillStrategy,
        lambda: Option<f32>,
        proxy: f32,
        external: Option<f32>,
    }
    let mut combos: Vec<Combo> = Vec::new();
    for student in &students {
        let stu = load_state(&student.path)?;
        for teacher in &teachers {
            let tch = load_state(&teacher.path)?;
            let mut strategies: Vec<DistillStrategy> = vec![
                DistillStrategy::Copy,
                DistillStrategy::ScaleAlign,
            ];
            for &l in lambdas {
                strategies.push(DistillStrategy::TaskVector { lambda: l });
                strategies.push(DistillStrategy::Slerp { lambda: l });
            }
            for strategy in strategies {
                let (updated, _report) = distill(&stu, &tch, strategy);
                let lambda = match strategy {
                    DistillStrategy::TaskVector { lambda } | DistillStrategy::Slerp { lambda } => Some(lambda),
                    _ => None,
                };
                let proxy = {
                    let preservation = student_preservation(&stu, &updated);
                    let align = teacher_alignment(&updated, &tch);
                    (0.6 * align + 0.4 * preservation).clamp(0.0, 1.0)
                };
                let external_score = eval_cmd.map(|cmd| run_external_eval(cmd, &updated));
                combos.push(Combo {
                    student_path: student.path.clone(),
                    teacher_path: teacher.path.clone(),
                    strategy,
                    lambda,
                    proxy,
                    external: external_score,
                });
                // `updated` drops here; peak memory stays at one variant.
            }
        }
    }

    // Rank, keep the top `keep`, then re-materialize only those.
    let keep = keep.max(1);
    combos.sort_by(|a, b| {
        let ra = a.external.unwrap_or(a.proxy);
        let rb = b.external.unwrap_or(b.proxy);
        rb.partial_cmp(&ra).unwrap()
    });
    combos.truncate(keep);

    let mut variants = Vec::with_capacity(combos.len());
    for c in combos {
        let stu = load_state(&c.student_path)?;
        let tch = load_state(&c.teacher_path)?;
        let (data, _report) = distill(&stu, &tch, c.strategy);
        variants.push(Variant {
            student: c.student_path,
            teacher: c.teacher_path,
            strategy: c.strategy,
            lambda: c.lambda,
            proxy_score: c.proxy,
            external_score: c.external,
            data,
        });
    }
    Ok(variants)
}

/// Run an external evaluator. `{variant}` is replaced with a temp file path
/// holding the variant's safetensors; the evaluator's stdout is parsed for
/// the last float as the score. Failure or no float => 0.0.
fn run_external_eval(cmd_template: &str, updated: &StateDict) -> f32 {
    // Platform-aware temp path: the hardcoded "/tmp/..." resolved to
    // <drive>:\tmp\ on Windows (nonexistent) and silently scored every variant 0.0.
    let path = std::env::temp_dir()
        .join(format!("trm_variant_{}.safetensors", std::process::id()))
        .to_string_lossy()
        .into_owned();
    let map: BTreeMap<String, theta_ws::Tensor> =
        updated.iter().map(|(n, t)| (n.clone(), t.clone())).collect();
    if write_safetensors(&path, &map).is_err() {
        return 0.0;
    }
    let cmd = cmd_template.replace("{variant}", &path);
    let mut parts = cmd.split_whitespace();
    let Some(program) = parts.next() else {
        return 0.0;
    };
    let output = match Command::new(program)
        .args(parts)
        .output()
    {
        Ok(o) => o,
        Err(_) => return 0.0,
    };
    let stdout = String::from_utf8_lossy(&output.stdout).to_string();
    std::fs::remove_file(&path).ok();
    if !output.status.success() {
        return 0.0;
    }
    stdout
        .lines()
        .rev()
        .find_map(|line| {
            line.split_whitespace()
                .rev()
                .find_map(|w| w.trim_matches(|c: char| !c.is_numeric() && c != '.' && c != '-').parse::<f32>().ok())
        })
        .unwrap_or(0.0)
}

/// Council verdict for one variant.
#[derive(Debug, Clone)]
pub struct CouncilVerdict {
    pub variant_label: String,
    pub approved: bool,
    pub weighted_score: f32,
    pub approve_count: usize,
    pub reject_count: usize,
}

/// Put the top-N variants through the 14-agent council.
/// Topic encodes the combo + scores so the K3 vote is evidence-based.
pub fn council_gate(variants: &[Variant], top: usize) -> Vec<CouncilVerdict> {
    let mut ranked: Vec<&Variant> = variants.iter().collect();
    ranked.sort_by(|a, b| b.rank_score().partial_cmp(&a.rank_score()).unwrap());
    ranked.truncate(top);

    ranked
        .into_iter()
        .map(|v| {
            let topic = format!(
                "DISTILL-ENACT: {} | proxy={:.3} ext={} rank={:.3}",
                v.label(),
                v.proxy_score,
                v.external_score
                    .map(|e| format!("{e:.3}"))
                    .unwrap_or_else(|| "n/a".to_string()),
                v.rank_score()
            );
            let proposal = NativeSwarmCouncil::evaluate(&topic, ProposalCategory::Research, "theta_ws");
            CouncilVerdict {
                variant_label: v.label(),
                approved: proposal.consensus_reached,
                weighted_score: proposal.weighted_score,
                approve_count: proposal.approve_count,
                reject_count: proposal.reject_count,
            }
        })
        .collect()
}

/// Write council-approved variants to `out_dir` as `<slug>.safetensors`.
pub fn enact(variants: &[Variant], verdicts: &[CouncilVerdict], out_dir: &str) -> Result<Vec<String>, String> {
    std::fs::create_dir_all(out_dir).map_err(|e| e.to_string())?;
    let mut written = Vec::new();
    for v in variants {
        let Some(verdict) = verdicts.iter().find(|c| c.variant_label == v.label()) else {
            continue;
        };
        if !verdict.approved {
            continue;
        }
        let slug = v
            .label()
            .chars()
            .map(|c| if c.is_alphanumeric() { c.to_ascii_lowercase() } else { '_' })
            .collect::<String>();
        let path = format!("{out_dir}/{slug}.safetensors");
        let map: BTreeMap<String, theta_ws::Tensor> =
            v.data.iter().map(|(n, t)| (n.clone(), t.clone())).collect();
        write_safetensors(&path, &map)?;
        written.push(path);
    }
    Ok(written)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn manifest_parsing() {
        let m = parse_manifest("# comment\nteacher a.safetensors\nstudent b.safetensors\nbogus c\n");
        assert_eq!(m.len(), 2);
        assert_eq!(m[0].role, "teacher");
        assert_eq!(m[1].role, "student");
    }

    #[test]
    fn proxy_and_alignment() {
        let t = |data: Vec<f32>| theta_ws::Tensor { shape: vec![data.len()], data };
        let student: StateDict = vec![("w".into(), t(vec![1.0, 0.0, 0.0]))];
        let teacher: StateDict = vec![("w".into(), t(vec![0.0, 1.0, 0.0]))];
        let (updated, _) = distill(&student, &teacher, DistillStrategy::TaskVector { lambda: 1.0 });
        // lambda=1 → teacher exactly: alignment 1.
        assert!((teacher_alignment(&updated, &teacher) - 1.0).abs() < 1e-5);
    }

    #[test]
    fn variant_ranking() {
        let t = |data: Vec<f32>| theta_ws::Tensor { shape: vec![data.len()], data };
        let mk = |proxy: f32, ext: Option<f32>| Variant {
            student: "s".into(),
            teacher: "t".into(),
            strategy: DistillStrategy::Copy,
            lambda: None,
            proxy_score: proxy,
            external_score: ext,
            data: vec![("w".into(), t(vec![1.0]))],
        };
        assert!(mk(0.9, Some(0.2)).rank_score() < mk(0.1, Some(0.8)).rank_score());
        assert!(mk(0.9, None).rank_score() > mk(0.1, None).rank_score());
    }
}
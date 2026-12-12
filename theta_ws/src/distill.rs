//! Training-free teacher distillation.
//!
//! Idea: a *teacher* is any existing checkpoint whose weights you already
//! have. A *student* is updated **in weight space only** — no gradients, no
//! training data, no forward passes through the student. This is the
//! "teacher where training isn't needed, only updated weights; we use what
//! exists" primitive for TRM Swarm OS.
//!
//! Strategies (all zero-dep, pure Rust):
//!
//! - [`DistillStrategy::Copy`]: take teacher weights where shapes match.
//! - [`DistillStrategy::ScaleAlign`]: rescale each student layer so its
//!   per-layer mean/std matches the teacher's (statistical distillation;
//!   preserves student shape, adopts teacher activation statistics).
//! - [`DistillStrategy::TaskVector`]: `W' = W_s + lambda * (W_t - W_s)`
//!   per matched layer (task arithmetic; lambda in [0, 1]).
//! - [`DistillStrategy::Slerp`]: spherical interpolation per matched layer.
//!
//! Layers are matched by name (exact, then fuzzy token overlap); unmatched
//! student layers are left untouched. The result is a new state dict plus a
//! report of what changed.

use crate::latent::{cosine, slerp, task_vector};
use crate::safetensors::Tensor;
use crate::StateDict;

#[derive(Debug, Clone, Copy, PartialEq)]
pub enum DistillStrategy {
    /// Copy teacher weights into same-shaped student layers.
    Copy,
    /// Match student layer mean/std to teacher's.
    ScaleAlign,
    /// Interpolate toward teacher by `lambda` (task arithmetic).
    TaskVector { lambda: f32 },
    /// Spherical interpolation toward teacher by `lambda`.
    Slerp { lambda: f32 },
}

/// Per-layer distillation outcome.
#[derive(Debug, Clone)]
pub struct LayerReport {
    pub name: String,
    pub action: String,
    /// Cosine similarity between updated and teacher layer (diagnostic).
    pub teacher_alignment: f32,
}

#[derive(Debug, Clone)]
pub struct DistillReport {
    pub layers: Vec<LayerReport>,
    pub copied: usize,
    pub updated: usize,
    pub skipped: usize,
}

/// Name similarity: fraction of shared tokens (fuzzy fallback when exact
/// name match fails, e.g. prefix differences between frameworks).
fn name_similarity(a: &str, b: &str) -> f32 {
    let ta: Vec<&str> = a.split(|c: char| !c.is_alphanumeric()).filter(|s| !s.is_empty()).collect();
    let tb: Vec<&str> = b.split(|c: char| !c.is_alphanumeric()).filter(|s| !s.is_empty()).collect();
    if ta.is_empty() || tb.is_empty() {
        return 0.0;
    }
    let shared = ta.iter().filter(|t| tb.contains(t)).count();
    shared as f32 / ta.len().min(tb.len()) as f32
}

fn find_match<'a>(name: &str, teacher: &'a StateDict) -> Option<&'a (String, Tensor)> {
    // Exact first.
    if let Some(hit) = teacher.iter().find(|(n, _)| n == name) {
        return Some(hit);
    }
    // Fuzzy: best token-overlap match above 0.5.
    teacher
        .iter()
        .map(|(n, _)| (n, name_similarity(name, n)))
        .filter(|(_, s)| *s > 0.5)
        .max_by(|(_, a), (_, b)| a.partial_cmp(b).unwrap())
        .map(|(n, _)| teacher.iter().find(|(m, _)| m == n).unwrap())
}

fn mean_std(v: &[f32]) -> (f32, f32) {
    if v.is_empty() {
        return (0.0, 1.0);
    }
    let m = v.iter().sum::<f32>() / v.len() as f32;
    let var = v.iter().map(|x| (x - m) * (x - m)).sum::<f32>() / v.len() as f32;
    (m, var.sqrt().max(1e-8))
}

/// Distill `teacher` weights into `student`, training-free.
pub fn distill(student: &StateDict, teacher: &StateDict, strategy: DistillStrategy) -> (StateDict, DistillReport) {
    let mut out: StateDict = Vec::with_capacity(student.len());
    let mut report = DistillReport {
        layers: Vec::new(),
        copied: 0,
        updated: 0,
        skipped: 0,
    };

    for (name, st) in student {
        let Some((tname, tt)) = find_match(name, teacher) else {
            out.push((name.clone(), st.clone()));
            report.skipped += 1;
            report.layers.push(LayerReport {
                name: name.clone(),
                action: "skipped (no teacher match)".into(),
                teacher_alignment: 0.0,
            });
            continue;
        };

        let (action, new_data) = match strategy {
            DistillStrategy::Copy if st.shape == tt.shape => {
                ("copied".to_string(), tt.data.clone())
            }
            DistillStrategy::Copy => ("skipped (shape mismatch)".to_string(), st.data.clone()),
            DistillStrategy::ScaleAlign => {
                // Shift student mean to teacher mean, then rescale std to
                // teacher std (statistical distillation, no gradients).
                let (tm, ts) = mean_std(&tt.data);
                let (sm, ss) = mean_std(&st.data);
                let data: Vec<f32> = st
                    .data
                    .iter()
                    .map(|x| tm + (x - sm) * (ts / ss))
                    .collect();
                ("scale-aligned".to_string(), data)
            }
            DistillStrategy::TaskVector { lambda } => {
                if st.shape != tt.shape {
                    ("skipped (shape mismatch)".to_string(), st.data.clone())
                } else {
                    ("task-vector".to_string(), task_vector(&st.data, &tt.data, lambda))
                }
            }
            DistillStrategy::Slerp { lambda } => {
                if st.shape != tt.shape {
                    ("skipped (shape mismatch)".to_string(), st.data.clone())
                } else {
                    ("slerp".to_string(), slerp(&st.data, &tt.data, lambda))
                }
            }
        };

        let alignment = if st.shape == tt.shape && !st.data.is_empty() {
            cosine(&new_data, &tt.data)
        } else {
            0.0
        };
        if action.starts_with("skipped") {
            report.skipped += 1;
        } else {
            report.updated += 1;
            if action == "copied" {
                report.copied += 1;
            }
        }
        report.layers.push(LayerReport {
            name: format!("{name} <- {tname}"),
            action,
            teacher_alignment: alignment,
        });
        out.push((name.clone(), Tensor { shape: st.shape.clone(), data: new_data }));
    }

    (out, report)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn tensor(shape: Vec<usize>, data: Vec<f32>) -> Tensor {
        Tensor { shape, data }
    }

    #[test]
    fn copy_matches_shapes_only() {
        let student: StateDict = vec![
            ("a".into(), tensor(vec![2, 2], vec![0.0; 4])),
            ("b".into(), tensor(vec![3], vec![1.0, 1.0, 1.0])),
        ];
        let teacher: StateDict = vec![
            ("a".into(), tensor(vec![2, 2], vec![5.0; 4])),
            ("b".into(), tensor(vec![4], vec![1.0; 4])), // shape mismatch
        ];
        let (out, rep) = distill(&student, &teacher, DistillStrategy::Copy);
        assert_eq!(rep.copied, 1);
        assert_eq!(rep.skipped, 1);
        assert_eq!(out[0].1.data, vec![5.0; 4]);
        assert_eq!(out[1].1.data, vec![1.0, 1.0, 1.0]);
    }

    #[test]
    fn task_vector_lambda_one_equals_teacher() {
        let student: StateDict = vec![("a".into(), tensor(vec![4], vec![0.0; 4]))];
        let teacher: StateDict = vec![("a".into(), tensor(vec![4], vec![2.0; 4]))];
        let (out, _) = distill(&student, &teacher, DistillStrategy::TaskVector { lambda: 1.0 });
        assert_eq!(out[0].1.data, vec![2.0; 4]);
    }

    #[test]
    fn scale_align_adopts_teacher_stats() {
        let student: StateDict = vec![("a".into(), tensor(vec![4], vec![0.0, 1.0, 2.0, 3.0]))];
        let teacher: StateDict = vec![("a".into(), tensor(vec![4], vec![10.0, 12.0, 14.0, 16.0]))];
        let (out, rep) = distill(&student, &teacher, DistillStrategy::ScaleAlign);
        assert_eq!(rep.updated, 1);
        let (m, s) = mean_std(&out[0].1.data);
        let (tm, ts) = mean_std(&teacher[0].1.data);
        assert!((m - tm).abs() < 1e-4, "mean {m} vs {tm}");
        assert!((s - ts).abs() < 1e-4, "std {s} vs {ts}");
    }

    #[test]
    fn fuzzy_name_match() {
        let student: StateDict = vec![("model.layers.0.weight".into(), tensor(vec![2], vec![0.0, 0.0]))];
        let teacher: StateDict = vec![("transformer.layers.0.weight".into(), tensor(vec![2], vec![1.0, 1.0]))];
        let (out, rep) = distill(&student, &teacher, DistillStrategy::Copy);
        assert_eq!(rep.copied, 1);
        assert_eq!(out[0].1.data, vec![1.0, 1.0]);
    }
}
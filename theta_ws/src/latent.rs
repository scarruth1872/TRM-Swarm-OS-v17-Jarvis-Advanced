//! Latent / weight-space algebra.
//!
//! Theta compresses models to 128-dim latents; the same algebra applies to
//! flattened weight vectors ("weight space" in the large). These are the
//! training-free operations used by [`crate::distill`].

/// Euclidean norm.
pub fn l2_norm(v: &[f32]) -> f32 {
    v.iter().map(|x| x * x).sum::<f32>().sqrt()
}

/// Cosine similarity between two equal-length vectors.
pub fn cosine(a: &[f32], b: &[f32]) -> f32 {
    assert_eq!(a.len(), b.len());
    let dot: f32 = a.iter().zip(b).map(|(x, y)| x * y).sum();
    let na = l2_norm(a);
    let nb = l2_norm(b);
    if na == 0.0 || nb == 0.0 {
        0.0
    } else {
        dot / (na * nb)
    }
}

/// Spherical linear interpolation between two vectors (as directions in
/// weight space). `t = 0` -> `a`, `t = 1` -> `b`. Falls back to lerp for
/// near-parallel vectors.
pub fn slerp(a: &[f32], b: &[f32], t: f32) -> Vec<f32> {
    assert_eq!(a.len(), b.len());
    let na = l2_norm(a);
    let nb = l2_norm(b);
    if na == 0.0 || nb == 0.0 {
        return a.iter().zip(b).map(|(x, y)| x + t * (y - x)).collect();
    }
    // Normalize.
    let an: Vec<f32> = a.iter().map(|x| x / na).collect();
    let bn: Vec<f32> = b.iter().map(|x| x / nb).collect();
    let dot = an.iter().zip(&bn).map(|(x, y)| x * y).sum::<f32>().clamp(-1.0, 1.0);
    if dot.abs() > 0.9995 {
        // Nearly parallel: linear interpolation is stable.
        return an
            .iter()
            .zip(&bn)
            .map(|(x, y)| x + t * (y - x))
            .map(|v| v * (na + t * (nb - na)))
            .collect();
    }
    let theta = dot.acos();
    let sin_t = theta.sin();
    let wa = ((1.0 - t) * theta).sin() / sin_t;
    let wb = (t * theta).sin() / sin_t;
    an.iter()
        .zip(&bn)
        .map(|(x, y)| (wa * x + wb * y) * (na + t * (nb - na)))
        .collect()
}

/// Task vector: `student + lambda * (teacher - student)`.
/// `lambda = 0` -> student, `lambda = 1` -> teacher. Interpolates the
/// *difference* (task arithmetic), which is the classic training-free
/// model-merge / weight-update operator.
pub fn task_vector(student: &[f32], teacher: &[f32], lambda: f32) -> Vec<f32> {
    assert_eq!(student.len(), teacher.len());
    student
        .iter()
        .zip(teacher)
        .map(|(s, t)| s + lambda * (t - s))
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn slerp_endpoints() {
        let a = vec![1.0, 0.0];
        let b = vec![0.0, 1.0];
        let s0 = slerp(&a, &b, 0.0);
        let s1 = slerp(&a, &b, 1.0);
        assert!((s0[0] - 1.0).abs() < 1e-5 && s0[1].abs() < 1e-5);
        assert!(s1[0].abs() < 1e-5 && (s1[1] - 1.0).abs() < 1e-5);
        let mid = slerp(&a, &b, 0.5);
        assert!((mid[0] - mid[1]).abs() < 1e-5);
    }

    #[test]
    fn task_vector_endpoints() {
        let s = vec![1.0, 2.0];
        let t = vec![3.0, 4.0];
        assert_eq!(task_vector(&s, &t, 0.0), s);
        let full = task_vector(&s, &t, 1.0);
        assert_eq!(full, t);
        let half = task_vector(&s, &t, 0.5);
        assert_eq!(half, vec![2.0, 3.0]);
    }

    #[test]
    fn cosine_basic() {
        assert!((cosine(&[1.0, 0.0], &[1.0, 0.0]) - 1.0).abs() < 1e-6);
        assert!(cosine(&[1.0, 0.0], &[0.0, 1.0]).abs() < 1e-6);
    }
}
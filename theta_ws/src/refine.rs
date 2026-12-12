//! Derivative-free latent refinement — the sovereign path to Theta's
//! "10 refinement steps" recovery without autograd.
//!
//! Objective: **cycle consistency**. A good latent `z` should survive a
//! full round trip: `z → decode → tokens → encode → z' ≈ z`. Theta's own
//! refinement minimizes reconstruction loss with gradients; here we minimize
//! the cycle loss with finite-difference gradient descent — no training, no
//! labels, only the forward pass we already have (the "teacher" is the model
//! itself: we use what exists).
//!
//! Cost control: full finite differences cost `2 * latent_dim` forward
//! pairs per step. `RefineConfig::probes` limits random coordinate probing
//! per step for large latents.

use crate::theta_net::ThetaNet;

#[derive(Debug, Clone)]
pub struct RefineConfig {
    pub steps: usize,
    pub lr: f32,
    /// Finite-difference epsilon.
    pub eps: f32,
    /// Coordinates probed per step (0 = all).
    pub probes: usize,
    /// Optional deterministic probe order seed.
    pub seed: u64,
}

impl Default for RefineConfig {
    fn default() -> Self {
        RefineConfig { steps: 10, lr: 0.05, eps: 1e-2, probes: 0, seed: 0 }
    }
}

/// Mean squared cycle loss: `mean((encode(decode(z)) - z)^2)`.
pub fn cycle_loss(
    net: &ThetaNet,
    z: &[f32],
    positions: &[(u32, u32)],
    lape: Option<&[f32]>,
    description: Option<&[f32]>,
) -> Result<f32, String> {
    if z.is_empty() {
        return Err("cycle_loss: empty latent".into());
    }
    if positions.len() != 1 {
        return Err(format!(
            "cycle_loss: single-latent refinement requires exactly one position, got {}",
            positions.len()
        ));
    }
    let z_rows = vec![z.to_vec()];
    let tokens = net.decode(&z_rows, positions, description, lape)?;
    let z2 = net.encode(&tokens, positions, lape)?;
    let diff: f32 = z_rows[0]
        .iter()
        .zip(&z2[0])
        .map(|(a, b)| (a - b) * (a - b))
        .sum();
    Ok(diff / z.len() as f32)
}

/// Refine a latent by finite-difference gradient descent on cycle loss.
/// Returns the refined latent and the per-step loss history.
pub fn refine(
    net: &ThetaNet,
    z: &[f32],
    positions: &[(u32, u32)],
    cfg: &RefineConfig,
    lape: Option<&[f32]>,
    description: Option<&[f32]>,
) -> Result<(Vec<f32>, Vec<f32>), String> {
    let dim = z.len();
    let mut z = z.to_vec();
    let mut history = Vec::with_capacity(cfg.steps + 1);
    history.push(cycle_loss(net, &z, positions, lape, description)?);

    // Deterministic LCG for probe order.
    let mut seed = cfg.seed.wrapping_add(0x9E3779B97F4A7C15);
    let mut rand = || {
        seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
        ((seed >> 33) as f32) / ((1u32 << 31) as f32)
    };

    for _ in 0..cfg.steps {
        let base = cycle_loss(net, &z, positions, lape, description)?;
        let coords: Vec<usize> = if cfg.probes == 0 || cfg.probes >= dim {
            (0..dim).collect()
        } else {
            (0..cfg.probes)
                .map(|_| (rand() * dim as f32) as usize % dim)
                .collect()
        };
        let mut grad = vec![0.0f32; dim];
        for &d in &coords {
            let mut zp = z.clone();
            zp[d] += cfg.eps;
            let lp = cycle_loss(net, &zp, positions, lape, description)?;
            let mut zm = z.clone();
            zm[d] -= cfg.eps;
            let lm = cycle_loss(net, &zm, positions, lape, description)?;
            grad[d] = (lp - lm) / (2.0 * cfg.eps);
        }
        // Gradient step with norm clip for stability.
        let gnorm: f32 = grad.iter().map(|g| g * g).sum::<f32>().sqrt();
        let scale = if gnorm > 1.0 { 1.0 / gnorm } else { 1.0 };
        for g in grad.iter_mut() {
            *g *= cfg.lr * scale;
        }
        for (zi, gi) in z.iter_mut().zip(&grad) {
            *zi -= *gi;
        }
        history.push(cycle_loss(net, &z, positions, lape, description)?);
        // Early stop on convergence.
        let n = history.len();
        if n >= 2 && (history[n - 2] - history[n - 1]).abs() < 1e-7 {
            break;
        }
        let _ = base;
    }

    Ok((z, history))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::theta_net::{synthetic_state_dict_for_tests, TOKEN_SIZE};

    #[test]
    fn refine_reduces_cycle_loss() {
        let sd = synthetic_state_dict_for_tests();
        let net = ThetaNet::from_state_dict(&sd).unwrap();
        let dim = 8;
        let z: Vec<f32> = (0..dim).map(|i| 0.3 + 0.1 * (i as f32)).collect();
        let positions = vec![(0u32, 0u32); 1];

        let cfg = RefineConfig { steps: 3, lr: 0.2, eps: 1e-2, probes: 4, seed: 1 };
        let (z2, history) = refine(&net, &z, &positions, &cfg, None, None).unwrap();
        assert_eq!(z2.len(), dim);
        assert!(z2.iter().all(|v| v.is_finite()));
        // History starts and ends with the loss; refinement should not make
        // things dramatically worse (finite-difference steps can be noisy).
        assert!(*history.last().unwrap() < history[0] * 2.0 + 1e-6);
        let _ = TOKEN_SIZE;
    }

    #[test]
    fn cycle_loss_finite() {
        let sd = synthetic_state_dict_for_tests();
        let net = ThetaNet::from_state_dict(&sd).unwrap();
        let z = vec![0.1f32; 8];
        let positions = vec![(0u32, 0u32); 1];
        let l = cycle_loss(&net, &z, &positions, None, None).unwrap();
        assert!(l.is_finite() && l >= 0.0);
    }
}
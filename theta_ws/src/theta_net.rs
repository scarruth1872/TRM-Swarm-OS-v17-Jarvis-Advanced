//! Pure-Rust Theta forward pass (encoder + decoder + sampler), faithful to
//! the released checkpoints.
//!
//! The VAE is **per-token**: each 256-float weight token is encoded to a
//! 128-d latent and decoded back to a 256-float token. No pooling — the
//! Gaussian sampler (`fc_mean`) is applied per token.
//!
//! Conditioning (from `configuration.py`):
//! - LAPE (512-d) → `position_encoding_concat` Linear(512 → d_model),
//!   concatenated into the positional mix input — **encoder and decoder**.
//! - description (512-d) → ConditionEmbedder bottleneck (512→128, SiLU,
//!   128→128, LayerNorm) → adaLN — **decoder only**. Absent/zero
//!   descriptions are replaced by the learned null vector.
//!
//! Weight names follow the checkpoint exactly, e.g.
//! `autoencoder.encoder.transformer.transformer.0.attn.c_attn.weight`.

use crate::kernels::{attention, gelu, layernorm, layernorm_affine, linear_rows, linear_vec, silu};
use crate::StateDict;

pub const TOKEN_SIZE: usize = 256;

/// Positional sinusoidal mix: concat(extra_signal, sin/cos interleaved per
/// position column). `pos` values are (row, col) — structure columns [1,2].
fn positional_emb(pos: (u32, u32), div_term: &[f32], d_model: usize) -> Vec<f32> {
    let mut out = Vec::with_capacity(2 * d_model);
    for &p in &[pos.0 as f32, pos.1 as f32] {
        for i in 0..div_term.len() {
            let a = p * div_term[i];
            out.push(a.sin());
            out.push(a.cos());
        }
    }
    debug_assert_eq!(out.len(), 2 * d_model);
    out
}

struct EncBlock {
    ln1_w: Vec<f32>,
    ln2_w: Vec<f32>,
    c_attn: Vec<f32>,
    c_proj: Vec<f32>,
    q_norm: Vec<f32>,
    k_norm: Vec<f32>,
    mlp_fc: Vec<f32>,
    mlp_proj: Vec<f32>,
}

struct DecBlock {
    adaln_w: Vec<f32>,
    adaln_b: Vec<f32>,
    c_attn: Vec<f32>,
    c_proj: Vec<f32>,
    q_norm: Vec<f32>,
    k_norm: Vec<f32>,
    mlp_fc: Vec<f32>,
    mlp_proj: Vec<f32>,
}

/// A loaded Theta autoencoder (encoder + decoder + sampler + signals).
pub struct ThetaNet {
    pub d_model: usize,
    pub n_head: usize,
    pub latent_dim: usize,
    div_term: Vec<f32>,
    // encoder
    enc_input_w: Vec<f32>,
    enc_mix_w: Vec<f32>,
    enc_mix_b: Vec<f32>,
    enc_blocks: Vec<EncBlock>,
    enc_out_w: Vec<f32>,
    enc_out_b: Vec<f32>,
    // decoder
    dec_input_w: Vec<f32>,
    dec_mix_w: Vec<f32>,
    dec_mix_b: Vec<f32>,
    dec_blocks: Vec<DecBlock>,
    dec_final_adaln_w: Vec<f32>,
    dec_final_adaln_b: Vec<f32>,
    dec_out_w: Vec<f32>,
    dec_out_b: Vec<f32>,
    // sampler
    sampler_mean_w: Vec<f32>,
    sampler_mean_b: Vec<f32>,
    // signals
    lape_enc_w: Vec<f32>,
    lape_enc_b: Vec<f32>,
    lape_dec_w: Vec<f32>,
    lape_dec_b: Vec<f32>,
    desc_w1: Vec<f32>,
    desc_b1: Vec<f32>,
    desc_w2: Vec<f32>,
    desc_b2: Vec<f32>,
    desc_ln_w: Vec<f32>,
    desc_ln_b: Vec<f32>,
    null_description: Option<Vec<f32>>,
}

fn get<'a>(sd: &'a StateDict, key: &str) -> Result<&'a Vec<f32>, String> {
    sd.iter()
        .find(|(n, _)| n == key)
        .map(|(_, t)| &t.data)
        .ok_or_else(|| format!("missing tensor {key}"))
}

fn get_opt(sd: &StateDict, key: &str) -> Option<Vec<f32>> {
    sd.iter().find(|(n, _)| n == key).map(|(_, t)| t.data.clone())
}

impl ThetaNet {
    /// Load from a full Theta checkpoint state dict (keys as in the released
    /// safetensors, e.g. `autoencoder.encoder.input_layer.weight`).
    /// `d_model`/`n_head` are inferred from tensor shapes.
    pub fn from_state_dict(sd: &StateDict) -> Result<Self, String> {
        let d_model = get(sd, "autoencoder.encoder.input_layer.weight")?
            .len()
            / TOKEN_SIZE;
        let n_head = {
            // c_attn is [3*d_model, d_model]; head dim is 128 in released
            // checkpoints. Infer from q_norm length only if consistent;
            // otherwise default 128 when d_model divisible.
            if d_model % 128 == 0 {
                d_model / 128
            } else {
                1
            }
        };
        let latent_dim = get(sd, "autoencoder.encoder.output_layer.weight")?.len() / d_model;

        let n_layers = {
            let mut max = 0usize;
            for (name, _) in sd {
                if let Some(rest) = name
                    .strip_prefix("autoencoder.encoder.transformer.transformer.")
                {
                    if let Some(idx) = rest.split('.').next() {
                        if let Ok(i) = idx.parse::<usize>() {
                            max = max.max(i + 1);
                        }
                    }
                }
            }
            if max == 0 {
                return Err("no encoder transformer blocks found".into());
            }
            max
        };

        let mut enc_blocks = Vec::with_capacity(n_layers);
        let mut dec_blocks = Vec::with_capacity(n_layers);
        for i in 0..n_layers {
            let p = format!("autoencoder.encoder.transformer.transformer.{i}");
            let d = format!("autoencoder.decoder.transformer.transformer.{i}");
            enc_blocks.push(EncBlock {
                ln1_w: get(sd, &format!("{p}.ln_1.weight"))?.clone(),
                ln2_w: get(sd, &format!("{p}.ln_2.weight"))?.clone(),
                c_attn: get(sd, &format!("{p}.attn.c_attn.weight"))?.clone(),
                c_proj: get(sd, &format!("{p}.attn.c_proj.weight"))?.clone(),
                q_norm: get(sd, &format!("{p}.attn.q_norm.weight"))?.clone(),
                k_norm: get(sd, &format!("{p}.attn.k_norm.weight"))?.clone(),
                mlp_fc: get(sd, &format!("{p}.mlp.c_fc.weight"))?.clone(),
                mlp_proj: get(sd, &format!("{p}.mlp.c_proj.weight"))?.clone(),
            });
            dec_blocks.push(DecBlock {
                adaln_w: get(sd, &format!("{d}.adaln.linear.weight"))?.clone(),
                adaln_b: get(sd, &format!("{d}.adaln.linear.bias"))?.clone(),
                c_attn: get(sd, &format!("{d}.attn.c_attn.weight"))?.clone(),
                c_proj: get(sd, &format!("{d}.attn.c_proj.weight"))?.clone(),
                q_norm: get(sd, &format!("{d}.attn.q_norm.weight"))?.clone(),
                k_norm: get(sd, &format!("{d}.attn.k_norm.weight"))?.clone(),
                mlp_fc: get(sd, &format!("{d}.mlp.c_fc.weight"))?.clone(),
                mlp_proj: get(sd, &format!("{d}.mlp.c_proj.weight"))?.clone(),
            });
        }

        Ok(ThetaNet {
            d_model,
            n_head,
            latent_dim,
            div_term: get_opt(sd, "autoencoder.encoder.position_embedding.div_term")
                .unwrap_or_else(|| {
                    (0..d_model / 2)
                        .map(|i| {
                            (i as f32 * 2.0) * (-10000f32.ln() / d_model as f32)
                        })
                        .map(|x| x.exp())
                        .collect()
                }),
            enc_input_w: get(sd, "autoencoder.encoder.input_layer.weight")?.clone(),
            enc_mix_w: get(sd, "autoencoder.encoder.position_embedding.mix.weight")?.clone(),
            enc_mix_b: get(sd, "autoencoder.encoder.position_embedding.mix.bias")?.clone(),
            enc_blocks,
            enc_out_w: get(sd, "autoencoder.encoder.output_layer.weight")?.clone(),
            enc_out_b: get(sd, "autoencoder.encoder.output_layer.bias")?.clone(),
            dec_input_w: get(sd, "autoencoder.decoder.input_layer.weight")?.clone(),
            dec_mix_w: get(sd, "autoencoder.decoder.position_embedding.mix.weight")?.clone(),
            dec_mix_b: get(sd, "autoencoder.decoder.position_embedding.mix.bias")?.clone(),
            dec_blocks,
            dec_final_adaln_w: get(sd, "autoencoder.decoder.transformer.final_adaln.linear.weight")?.clone(),
            dec_final_adaln_b: get(sd, "autoencoder.decoder.transformer.final_adaln.linear.bias")?.clone(),
            dec_out_w: get(sd, "autoencoder.decoder.output_layer.weight")?.clone(),
            dec_out_b: get(sd, "autoencoder.decoder.output_layer.bias")?.clone(),
            sampler_mean_w: get(sd, "autoencoder.sampler.fc_mean.weight")?.clone(),
            sampler_mean_b: get(sd, "autoencoder.sampler.fc_mean.bias")?.clone(),
            lape_enc_w: get(sd, "autoencoder.signal_modules.encoder.position_encoding_concat.lape.weight")?.clone(),
            lape_enc_b: get(sd, "autoencoder.signal_modules.encoder.position_encoding_concat.lape.bias")?.clone(),
            lape_dec_w: get(sd, "autoencoder.signal_modules.decoder.position_encoding_concat.lape.weight")?.clone(),
            lape_dec_b: get(sd, "autoencoder.signal_modules.decoder.position_encoding_concat.lape.bias")?.clone(),
            desc_w1: get(sd, "autoencoder.signal_modules.decoder.adaln.description.bottleneck.0.weight")?.clone(),
            desc_b1: get(sd, "autoencoder.signal_modules.decoder.adaln.description.bottleneck.0.bias")?.clone(),
            desc_w2: get(sd, "autoencoder.signal_modules.decoder.adaln.description.bottleneck.2.weight")?.clone(),
            desc_b2: get(sd, "autoencoder.signal_modules.decoder.adaln.description.bottleneck.2.bias")?.clone(),
            desc_ln_w: get(sd, "autoencoder.signal_modules.decoder.adaln.description.bottleneck.3.weight")?.clone(),
            desc_ln_b: get(sd, "autoencoder.signal_modules.decoder.adaln.description.bottleneck.3.bias")?.clone(),
            null_description: get_opt(sd, "autoencoder.conditioning_dropout.nulls.description"),
        })
    }

    /// Number of transformer layers (encoder and decoder have the same).
    pub fn num_layers(&self) -> usize {
        self.enc_blocks.len()
    }

    fn lape_signal(&self, lape: Option<&[f32]>, w: &[f32], b: &[f32]) -> Vec<f32> {
        let zeros = [0.0f32; 512];
        let z: &[f32] = lape.unwrap_or(&zeros);
        linear_vec(z, w, self.d_model, Some(b))
    }

    fn pos_mix(&self, x: &[Vec<f32>], positions: &[(u32, u32)], extra: &[f32], mix_w: &[f32], mix_b: &[f32]) -> Vec<Vec<f32>> {
        x.iter()
            .zip(positions)
            .map(|(row, pos)| {
                let pe = positional_emb(*pos, &self.div_term, self.d_model);
                let mut input: Vec<f32> = extra.to_vec();
                input.extend_from_slice(&pe);
                let mut mixed = linear_vec(&input, mix_w, self.d_model, Some(mix_b));
                for (m, r) in mixed.iter_mut().zip(row) {
                    *m += *r;
                }
                mixed
            })
            .collect()
    }

    /// Encode weight tokens to per-token latents (after the Gaussian sampler
    /// mean). `positions` are (row, col) per token, from the tokenizer's
    /// structure columns [2, 3].
    pub fn encode(
        &self,
        tokens: &[Vec<f32>],
        positions: &[(u32, u32)],
        lape: Option<&[f32]>,
    ) -> Result<Vec<Vec<f32>>, String> {
        if tokens.len() != positions.len() || tokens.is_empty() {
            return Err("tokens/positions length mismatch or empty".into());
        }
        // input_layer: Linear(token_size -> d_model, no bias)
        let mut x = linear_rows(tokens, &self.enc_input_w, self.d_model, None);
        let extra = self.lape_signal(lape, &self.lape_enc_w, &self.lape_enc_b);
        x = self.pos_mix(&x, positions, &extra, &self.enc_mix_w, &self.enc_mix_b);

        // Encoder blocks: unconditioned (affine LN eps 1e-5, no adaLN).
        for b in &self.enc_blocks {
            let ln: Vec<Vec<f32>> = x
                .iter()
                .map(|row| layernorm_affine(row, &b.ln1_w, None, 1e-5))
                .collect();
            let qkv = linear_rows(&ln, &b.c_attn, 3 * self.d_model, None);
            let (q, k, v): (Vec<Vec<f32>>, Vec<Vec<f32>>, Vec<Vec<f32>>) =
                qkv.iter().fold(
                    (vec![], vec![], vec![]),
                    |(mut q, mut k, mut v), row| {
                        q.push(row[..self.d_model].to_vec());
                        k.push(row[self.d_model..2 * self.d_model].to_vec());
                        v.push(row[2 * self.d_model..].to_vec());
                        (q, k, v)
                    },
                );
            let attn = attention(&q, &k, &v, &b.q_norm, &b.k_norm, self.n_head);
            let proj = linear_rows(&attn, &b.c_proj, self.d_model, None);
            x = x
                .iter()
                .zip(&proj)
                .map(|(r, p)| r.iter().zip(p).map(|(a, c)| a + c).collect())
                .collect();

            let ln2: Vec<Vec<f32>> = x
                .iter()
                .map(|row| layernorm_affine(row, &b.ln2_w, None, 1e-5))
                .collect();
            let h = linear_rows(&ln2, &b.mlp_fc, 4 * self.d_model, None);
            let h: Vec<Vec<f32>> = h
                .iter()
                .map(|row| row.iter().map(|&v| gelu(v)).collect())
                .collect();
            let mlp = linear_rows(&h, &b.mlp_proj, self.d_model, None);
            x = x
                .iter()
                .zip(&mlp)
                .map(|(r, p)| r.iter().zip(p).map(|(a, c)| a + c).collect())
                .collect();
        }

        // output_layer + sampler fc_mean, per token.
        let pre = linear_rows(&x, &self.enc_out_w, self.latent_dim, Some(&self.enc_out_b));
        Ok(linear_rows(
            &pre,
            &self.sampler_mean_w,
            self.latent_dim,
            Some(&self.sampler_mean_b),
        ))
    }

    fn description_condition(&self, description: Option<&[f32]>) -> Vec<f32> {
        let d: Vec<f32> = match description {
            Some(d) if !d.iter().all(|&v| v == 0.0) => d.to_vec(),
            _ => self
                .null_description
                .clone()
                .unwrap_or_else(|| vec![0.0; 512]),
        };
        // ConditionEmbedder: Linear(512->128), SiLU, Linear(128->128), LayerNorm.
        let h = linear_vec(&d, &self.desc_w1, self.latent_dim, Some(&self.desc_b1));
        let h: Vec<f32> = h.iter().map(|&v| silu(v)).collect();
        let h = linear_vec(&h, &self.desc_w2, self.latent_dim, Some(&self.desc_b2));
        layernorm_affine(&h, &self.desc_ln_w, Some(&self.desc_ln_b), 1e-5)
    }

    /// Decode per-token latents back to weight tokens.
    pub fn decode(
        &self,
        latents: &[Vec<f32>],
        positions: &[(u32, u32)],
        description: Option<&[f32]>,
        lape: Option<&[f32]>,
    ) -> Result<Vec<Vec<f32>>, String> {
        if latents.len() != positions.len() || latents.is_empty() {
            return Err("latents/positions length mismatch or empty".into());
        }
        let mut x = linear_rows(latents, &self.dec_input_w, self.d_model, None);
        let extra = self.lape_signal(lape, &self.lape_dec_w, &self.lape_dec_b);
        x = self.pos_mix(&x, positions, &extra, &self.dec_mix_w, &self.dec_mix_b);

        let cond = self.description_condition(description);

        // Decoder blocks: adaLN-Zero (plain LN eps 1e-6, gated attn/mlp).
        // AdaLNHead: linear(SiLU(condition)).chunk(6) ->
        // shift_1, scale_1, gate_1, shift_2, scale_2, gate_2.
        let cond_silu: Vec<f32> = cond.iter().map(|&v| silu(v)).collect();
        for b in &self.dec_blocks {
            let modulation =
                linear_vec(&cond_silu, &b.adaln_w, 6 * self.d_model, Some(&b.adaln_b));
            let (shift1, scale1, gate1) = (
                &modulation[0..self.d_model],
                &modulation[self.d_model..2 * self.d_model],
                &modulation[2 * self.d_model..3 * self.d_model],
            );
            let (shift2, scale2, gate2) = (
                &modulation[3 * self.d_model..4 * self.d_model],
                &modulation[4 * self.d_model..5 * self.d_model],
                &modulation[5 * self.d_model..],
            );

            let modulate = |row: &[f32], sc: &[f32], sh: &[f32]| -> Vec<f32> {
                let n = layernorm(row, 1e-6);
                n.iter()
                    .zip(sc)
                    .map(|(v, s)| v * (1.0 + *s))
                    .zip(sh)
                    .map(|(v, shv)| v + *shv)
                    .collect()
            };

            let ln: Vec<Vec<f32>> = x.iter().map(|row| modulate(row, scale1, shift1)).collect();
            let qkv = linear_rows(&ln, &b.c_attn, 3 * self.d_model, None);
            let (q, k, v): (Vec<Vec<f32>>, Vec<Vec<f32>>, Vec<Vec<f32>>) =
                qkv.into_iter().fold((vec![], vec![], vec![]), |(mut q, mut k, mut v), row| {
                    q.push(row[..self.d_model].to_vec());
                    k.push(row[self.d_model..2 * self.d_model].to_vec());
                    v.push(row[2 * self.d_model..].to_vec());
                    (q, k, v)
                });
            let attn = attention(&q, &k, &v, &b.q_norm, &b.k_norm, self.n_head);
            let proj = linear_rows(&attn, &b.c_proj, self.d_model, None);
            // gate1 is a per-feature vector shared by all rows (broadcast, not row-zip).
            x = x
                .iter()
                .zip(&proj)
                .map(|(r, p)| {
                    r.iter().zip(p).zip(gate1).map(|((a, c), g)| a + *g * c).collect()
                })
                .collect();

            let ln2: Vec<Vec<f32>> = x.iter().map(|row| modulate(row, scale2, shift2)).collect();
            let h = linear_rows(&ln2, &b.mlp_fc, 4 * self.d_model, None);
            let h: Vec<Vec<f32>> = h
                .iter()
                .map(|row| row.iter().map(|&v| gelu(v)).collect())
                .collect();
            let mlp = linear_rows(&h, &b.mlp_proj, self.d_model, None);
            // gate2 broadcast per-feature across rows.
            x = x
                .iter()
                .zip(&mlp)
                .map(|(r, p)| {
                    r.iter().zip(p).zip(gate2).map(|((a, c), g)| a + *g * c).collect()
                })
                .collect();
        }

        // Final: ln_f(x) * (1 + scale) + shift, then output_layer.
        let final_mod = linear_vec(
            &cond_silu,
            &self.dec_final_adaln_w,
            2 * self.d_model,
            Some(&self.dec_final_adaln_b),
        );
        let (shift, scale) =
            (&final_mod[0..self.d_model], &final_mod[self.d_model..]);
        let mut x: Vec<Vec<f32>> = x
            .iter()
            .map(|row| {
                let n = layernorm(row, 1e-6);
                n.iter()
                    .zip(scale)
                    .map(|(v, s)| v * (1.0 + *s))
                    .zip(shift)
                    .map(|(v, sh)| v + *sh)
                    .collect()
            })
            .collect();
        x = linear_rows(&x, &self.dec_out_w, TOKEN_SIZE, Some(&self.dec_out_b));
        Ok(x)
    }

    /// Debug: run the full decode, returning row-0 norm of x after each block.
    #[doc(hidden)]
    pub fn decode_block_norms(
        &self,
        latents: &[Vec<f32>],
        positions: &[(u32, u32)],
        description: Option<&[f32]>,
        lape: Option<&[f32]>,
    ) -> Result<Vec<f32>, String> {
        let mut x = linear_rows(latents, &self.dec_input_w, self.d_model, None);
        let extra = self.lape_signal(lape, &self.lape_dec_w, &self.lape_dec_b);
        x = self.pos_mix(&x, positions, &extra, &self.dec_mix_w, &self.dec_mix_b);
        let cond = self.description_condition(description);
        let cond_silu: Vec<f32> = cond.iter().map(|&v| silu(v)).collect();
        let nrm = |r: &[f32]| (r.iter().map(|x| x * x).sum::<f32>()).sqrt();
        let mut norms = vec![nrm(&x[0])];
        for b in &self.dec_blocks {
            let modulation =
                linear_vec(&cond_silu, &b.adaln_w, 6 * self.d_model, Some(&b.adaln_b));
            let (shift1, scale1, gate1) = (
                &modulation[0..self.d_model],
                &modulation[self.d_model..2 * self.d_model],
                &modulation[2 * self.d_model..3 * self.d_model],
            );
            let (shift2, scale2, gate2) = (
                &modulation[3 * self.d_model..4 * self.d_model],
                &modulation[4 * self.d_model..5 * self.d_model],
                &modulation[5 * self.d_model..],
            );
            let modulate = |row: &[f32], sc: &[f32], sh: &[f32]| -> Vec<f32> {
                let n = layernorm(row, 1e-6);
                n.iter()
                    .zip(sc)
                    .map(|(v, s)| v * (1.0 + *s))
                    .zip(sh)
                    .map(|(v, shv)| v + *shv)
                    .collect()
            };
            let ln: Vec<Vec<f32>> = x.iter().map(|row| modulate(row, scale1, shift1)).collect();
            let qkv = linear_rows(&ln, &b.c_attn, 3 * self.d_model, None);
            let (q, k, v): (Vec<Vec<f32>>, Vec<Vec<f32>>, Vec<Vec<f32>>) =
                qkv.into_iter().fold((vec![], vec![], vec![]), |(mut q, mut k, mut v), row| {
                    q.push(row[..self.d_model].to_vec());
                    k.push(row[self.d_model..2 * self.d_model].to_vec());
                    v.push(row[2 * self.d_model..].to_vec());
                    (q, k, v)
                });
            let attn = attention(&q, &k, &v, &b.q_norm, &b.k_norm, self.n_head);
            if norms.len() == 1 {
                eprintln!("DBG0 attn[0,:3] {:?} norm {:.4}", &attn[0][..3], nrm(&attn[0]));
                eprintln!("DBG0 q[0,:3] {:?} k[0,:3] {:?} v[0,:3] {:?}", &q[0][..3], &k[0][..3], &v[0][..3]);
            }
            let proj = linear_rows(&attn, &b.c_proj, self.d_model, None);
            x = x
                .iter()
                .zip(&proj)
                .map(|(r, p)| {
                    r.iter().zip(p).zip(gate1).map(|((a, c), g)| a + *g * c).collect()
                })
                .collect();
            norms.push(nrm(&x[0]));
            let ln2: Vec<Vec<f32>> = x.iter().map(|row| modulate(row, scale2, shift2)).collect();
            let h = linear_rows(&ln2, &b.mlp_fc, 4 * self.d_model, None);
            let h: Vec<Vec<f32>> = h
                .iter()
                .map(|row| row.iter().map(|&v| gelu(v)).collect())
                .collect();
            let mlp = linear_rows(&h, &b.mlp_proj, self.d_model, None);
            x = x
                .iter()
                .zip(&mlp)
                .map(|(r, p)| {
                    r.iter().zip(p).zip(gate2).map(|((a, c), g)| a + *g * c).collect()
                })
                .collect();
            norms.push(nrm(&x[0]));
        }
        Ok(norms)
    }

    /// Debug: decode and return first-row intermediates at each stage,
    /// for cross-validation against the reference implementation.
    #[doc(hidden)]
    pub fn decode_debug(
        &self,
        latents: &[Vec<f32>],
        positions: &[(u32, u32)],
        description: Option<&[f32]>,
        lape: Option<&[f32]>,
    ) -> Result<DecodeDebug, String> {
        let mut x = linear_rows(latents, &self.dec_input_w, self.d_model, None);
        let input_out = x[0].clone();
        let extra = self.lape_signal(lape, &self.lape_dec_w, &self.lape_dec_b);
        x = self.pos_mix(&x, positions, &extra, &self.dec_mix_w, &self.dec_mix_b);
        let posemb_out = x[0].clone();
        let cond = self.description_condition(description);
        let cond_silu: Vec<f32> = cond.iter().map(|&v| silu(v)).collect();
        let b = &self.dec_blocks[0];
        let modulation = linear_vec(&cond_silu, &b.adaln_w, 6 * self.d_model, Some(&b.adaln_b));
        let shift1_full = &modulation[0..self.d_model];
        let scale1_full = &modulation[self.d_model..2 * self.d_model];
        let gate1_full = &modulation[2 * self.d_model..3 * self.d_model];
        let shift1 = shift1_full[..3].to_vec();
        let scale1 = scale1_full[..3].to_vec();
        let gate1 = gate1_full[..3].to_vec();
        let n0 = layernorm(&x[0], 1e-6);
        let h0: Vec<f32> = n0
            .iter()
            .zip(&scale1)
            .map(|(v, s)| v * (1.0 + *s))
            .zip(&shift1)
            .map(|(v, sh)| v + *sh)
            .take(3)
            .collect();
        // attention on the full h rows (full modulation vectors, broadcast per feature)
        let ln: Vec<Vec<f32>> = x
            .iter()
            .map(|row| {
                let n = layernorm(row, 1e-6);
                n.iter()
                    .zip(scale1_full)
                    .map(|(v, s)| v * (1.0 + *s))
                    .zip(shift1_full)
                    .map(|(v, sh)| v + *sh)
                    .collect()
            })
            .collect();
        let qkv = linear_rows(&ln, &b.c_attn, 3 * self.d_model, None);
        let nrm = |r: &[f32]| (r.iter().map(|x| x * x).sum::<f32>()).sqrt();
        eprintln!(
            "DBG x2n {:.4} lnn {:.4} qkvn {:.4} q0[:3] {:?} c_attn_row0_norm {:.4}",
            nrm(&x[0]),
            nrm(&ln[0]),
            nrm(&qkv[0]),
            &qkv[0][..self.d_model.min(3)],
            nrm(&b.c_attn[..self.d_model])
        );
        let (q, k, v): (Vec<Vec<f32>>, Vec<Vec<f32>>, Vec<Vec<f32>>) =
            qkv.into_iter().fold((vec![], vec![], vec![]), |(mut q, mut k, mut v), row| {
                q.push(row[..self.d_model].to_vec());
                k.push(row[self.d_model..2 * self.d_model].to_vec());
                v.push(row[2 * self.d_model..].to_vec());
                (q, k, v)
            });
        let attn = attention(&q, &k, &v, &b.q_norm, &b.k_norm, self.n_head);
        let attn0: Vec<f32> = attn[0][..3].to_vec();
        let proj_full = linear_vec(&attn[0], &b.c_proj, self.d_model, None);
        let proj0: Vec<f32> = proj_full[..3].to_vec();
        let x3_0: Vec<f32> = x[0]
            .iter()
            .zip(&proj_full)
            .zip(gate1_full)
            .map(|((a, c), g)| a + *g * *c)
            .take(3)
            .collect();
        Ok(DecodeDebug { input_out, posemb_out, cond, shift1, h0, attn0, proj0, x3_0 })
    }

}
/// Stage intermediates for decode debugging.
#[derive(Debug)]
pub struct DecodeDebug {
    pub input_out: Vec<f32>,
    pub posemb_out: Vec<f32>,
    pub cond: Vec<f32>,
    pub shift1: Vec<f32>,
    pub h0: Vec<f32>,
    pub attn0: Vec<f32>,
    pub proj0: Vec<f32>,
    pub x3_0: Vec<f32>,
}

/// Deterministic pseudo-random weights (LCG), shape-agnostic.
fn rnd(n: usize, seed: &mut u64) -> Vec<f32> {
    (0..n)
        .map(|_| {
            *seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
            (((*seed >> 11) % (1u64 << 24)) as f32 / (1u32 << 24) as f32) - 0.5
        })
        .collect()
}


/// Synthetic tiny checkpoint (d_model=64, 2 layers, latent 8) for tests
/// and examples. Mirrors the released tensor naming.
pub fn synthetic_state_dict_for_tests() -> StateDict {
        let mut seed = 42u64;
        let d = 64usize;
        let mut sd: StateDict = Vec::new();
        let mut push = |sd: &mut StateDict, name: &str, shape: Vec<usize>| {
            let n: usize = shape.iter().product();
            sd.push((name.to_string(), crate::safetensors::Tensor { shape, data: rnd(n, &mut seed) }));
        };
        push(&mut sd, "autoencoder.encoder.input_layer.weight", vec![d, TOKEN_SIZE]);
        push(&mut sd, "autoencoder.encoder.position_embedding.mix.weight", vec![d, 2 * d + d]);
        push(&mut sd, "autoencoder.encoder.position_embedding.mix.bias", vec![d]);
        push(&mut sd, "autoencoder.encoder.position_embedding.div_term", vec![d / 2]);
        push(&mut sd, "autoencoder.encoder.output_layer.weight", vec![8, d]);
        push(&mut sd, "autoencoder.encoder.output_layer.bias", vec![8]);
        push(&mut sd, "autoencoder.decoder.input_layer.weight", vec![d, 8]);
        push(&mut sd, "autoencoder.decoder.position_embedding.mix.weight", vec![d, 2 * d + d]);
        push(&mut sd, "autoencoder.decoder.position_embedding.mix.bias", vec![d]);
        push(&mut sd, "autoencoder.decoder.output_layer.weight", vec![TOKEN_SIZE, d]);
        push(&mut sd, "autoencoder.decoder.output_layer.bias", vec![TOKEN_SIZE]);
        push(&mut sd, "autoencoder.sampler.fc_mean.weight", vec![8, 8]);
        push(&mut sd, "autoencoder.sampler.fc_mean.bias", vec![8]);
        push(&mut sd, "autoencoder.signal_modules.encoder.position_encoding_concat.lape.weight", vec![d, 512]);
        push(&mut sd, "autoencoder.signal_modules.encoder.position_encoding_concat.lape.bias", vec![d]);
        push(&mut sd, "autoencoder.signal_modules.decoder.position_encoding_concat.lape.weight", vec![d, 512]);
        push(&mut sd, "autoencoder.signal_modules.decoder.position_encoding_concat.lape.bias", vec![d]);
        push(&mut sd, "autoencoder.signal_modules.decoder.adaln.description.bottleneck.0.weight", vec![8, 512]);
        push(&mut sd, "autoencoder.signal_modules.decoder.adaln.description.bottleneck.0.bias", vec![8]);
        push(&mut sd, "autoencoder.signal_modules.decoder.adaln.description.bottleneck.2.weight", vec![8, 8]);
        push(&mut sd, "autoencoder.signal_modules.decoder.adaln.description.bottleneck.2.bias", vec![8]);
        push(&mut sd, "autoencoder.signal_modules.decoder.adaln.description.bottleneck.3.weight", vec![8]);
        push(&mut sd, "autoencoder.signal_modules.decoder.adaln.description.bottleneck.3.bias", vec![8]);
        push(&mut sd, "autoencoder.conditioning_dropout.nulls.description", vec![512]);
        for i in 0..2 {
            let p = format!("autoencoder.encoder.transformer.transformer.{i}");
            push(&mut sd, &format!("{p}.ln_1.weight"), vec![d]);
            push(&mut sd, &format!("{p}.ln_2.weight"), vec![d]);
            push(&mut sd, &format!("{p}.attn.c_attn.weight"), vec![3 * d, d]);
            push(&mut sd, &format!("{p}.attn.c_proj.weight"), vec![d, d]);
            push(&mut sd, &format!("{p}.attn.q_norm.weight"), vec![d]);
            push(&mut sd, &format!("{p}.attn.k_norm.weight"), vec![d]);
            push(&mut sd, &format!("{p}.mlp.c_fc.weight"), vec![4 * d, d]);
            push(&mut sd, &format!("{p}.mlp.c_proj.weight"), vec![d, 4 * d]);
            let q = format!("autoencoder.decoder.transformer.transformer.{i}");
            push(&mut sd, &format!("{q}.adaln.linear.weight"), vec![6 * d, 8]);
            push(&mut sd, &format!("{q}.adaln.linear.bias"), vec![6 * d]);
            push(&mut sd, &format!("{q}.attn.c_attn.weight"), vec![3 * d, d]);
            push(&mut sd, &format!("{q}.attn.c_proj.weight"), vec![d, d]);
            push(&mut sd, &format!("{q}.attn.q_norm.weight"), vec![d]);
            push(&mut sd, &format!("{q}.attn.k_norm.weight"), vec![d]);
            push(&mut sd, &format!("{q}.mlp.c_fc.weight"), vec![4 * d, d]);
            push(&mut sd, &format!("{q}.mlp.c_proj.weight"), vec![d, 4 * d]);
        }
        let q = "autoencoder.decoder.transformer";
        push(&mut sd, &format!("{q}.final_adaln.linear.weight"), vec![2 * d, 8]);
        push(&mut sd, &format!("{q}.final_adaln.linear.bias"), vec![2 * d]);
        sd
    }



#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn encode_decode_shapes_and_determinism() {
        let sd = synthetic_state_dict_for_tests();
        let net = ThetaNet::from_state_dict(&sd).expect("load");
        assert_eq!(net.d_model, 64);
        assert_eq!(net.latent_dim, 8);

        let tokens = vec![vec![0.1f32; TOKEN_SIZE]; 4];
        let positions = vec![(0u32, 0u32); 4];

        let lat1 = net.encode(&tokens, &positions, None).unwrap();
        let lat2 = net.encode(&tokens, &positions, None).unwrap();
        assert_eq!(lat1.len(), 4);
        assert_eq!(lat1[0].len(), 8);
        assert_eq!(lat1, lat2, "deterministic");
        assert!(lat1.iter().flatten().all(|v| v.is_finite()));

        let out1 = net.decode(&lat1, &positions, None, None).unwrap();
        let out2 = net.decode(&lat1, &positions, None, None).unwrap();
        assert_eq!(out1.len(), 4);
        assert_eq!(out1[0].len(), TOKEN_SIZE);
        assert_eq!(out1, out2, "deterministic");
        assert!(out1.iter().flatten().all(|v| v.is_finite()));

        // With a description and LAPE present.
        let desc = vec![0.01f32; 512];
        let lape = vec![0.02f32; 512];
        let out3 = net.decode(&lat1, &positions, Some(&desc), Some(&lape)).unwrap();
        assert!(out3.iter().flatten().all(|v| v.is_finite()));
        assert_ne!(out1, out3, "conditioning changes output");
    }

    #[test]
    fn load_missing_tensor_errors() {
        let mut sd = synthetic_state_dict_for_tests();
        sd.retain(|(n, _)| n != "autoencoder.sampler.fc_mean.bias");
        assert!(ThetaNet::from_state_dict(&sd).is_err());
    }
}

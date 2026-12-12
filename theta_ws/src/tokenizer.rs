//! Faithful pure-Rust port of Theta's `ThetaTokenizer`
//! (src/theta/tokenizer.py, weightspacelabs/theta).
//!
//! Representation:
//! - Each float tensor in the state dict is flattened to rows
//!   (`reshape(1 if ndim <= 1 else shape[0], -1)`).
//! - Wide tensors (row width > 2) are padded and sliced into 256-float
//!   tokens; each token's structure is `(global_idx, layer_idx, channel, col)`.
//! - Narrow tensors (row width <= 2, e.g. biases/1-D params) are packed
//!   across the whole tensor into 256-float tokens; structure is
//!   `(global_idx + t, layer_idx, t, 0)`.
//! - `mask` marks real (non-padding) elements.
//!
//! Theta's transformer consumes `tokens`, `mask`, and `pos` (structure
//! columns 1..3: layer, row, col) plus LAPE/description signals.

use crate::safetensors::Tensor;
use crate::StateDict;

/// Token size used by the released checkpoints.
pub const TOKEN_SIZE: usize = 256;
/// Rows with width <= this are packed instead of sliced.
pub const PACK_MAX_ROW_WIDTH: usize = 2;

/// Tokenized weight stream: tokens (each TOKEN_SIZE floats), validity mask,
/// and per-token structure `(global_idx, layer_idx, row, col)`.
#[derive(Debug, Clone)]
pub struct Tokenized {
    pub tokens: Vec<Vec<f32>>,
    pub mask: Vec<Vec<bool>>,
    pub structure: Vec<[u32; 4]>,
}

/// Flatten one tensor to rows following Theta's `reshape` rule.
fn flatten_rows(t: &Tensor) -> Vec<Vec<f32>> {
    let ndim = t.shape.len();
    if ndim <= 1 {
        vec![t.data.clone()]
    } else {
        let rows = t.shape[0];
        let width = t.data.len() / rows.max(1);
        t.data
            .chunks(width.max(1))
            .take(rows)
            .map(<[f32]>::to_vec)
            .collect()
    }
}

/// Encode a state dict into Theta's token representation.
pub fn tokenize(sd: &StateDict) -> Tokenized {
    let mut tokens: Vec<Vec<f32>> = Vec::new();
    let mut mask: Vec<Vec<bool>> = Vec::new();
    let mut structure: Vec<[u32; 4]> = Vec::new();
    let mut global_idx: u32 = 0;

    for (layer_idx, (_, t)) in sd.iter().enumerate() {
        if t.data.is_empty() {
            continue;
        }
        let rows = flatten_rows(t);
        let width = rows[0].len();
        if width > PACK_MAX_ROW_WIDTH {
            // Wide: pad columns to a multiple of TOKEN_SIZE, slice per row.
            let _channels = rows.len();
            let per_channel = width.div_ceil(TOKEN_SIZE);
            for (ch, row) in rows.iter().enumerate() {
                for c in 0..per_channel {
                    let start = c * TOKEN_SIZE;
                    let end = (start + TOKEN_SIZE).min(width);
                    let mut tok = vec![0.0f32; TOKEN_SIZE];
                    let mut msk = vec![false; TOKEN_SIZE];
                    for (j, v) in row[start..end].iter().enumerate() {
                        tok[j] = *v;
                        msk[j] = true;
                    }
                    tokens.push(tok);
                    mask.push(msk);
                    structure.push([global_idx, layer_idx as u32, ch as u32, c as u32]);
                    global_idx += 1;
                }
            }
        } else {
            // Packed: flatten whole tensor, pad, slice into tokens.
            let flat: Vec<f32> = rows.concat();
            let n_tokens = flat.len().div_ceil(TOKEN_SIZE);
            for t_idx in 0..n_tokens {
                let start = t_idx * TOKEN_SIZE;
                let mut tok = vec![0.0f32; TOKEN_SIZE];
                let mut msk = vec![false; TOKEN_SIZE];
                for (j, v) in flat[start..].iter().take(TOKEN_SIZE).enumerate() {
                    tok[j] = *v;
                    msk[j] = true;
                }
                tokens.push(tok);
                mask.push(msk);
                structure.push([global_idx + t_idx as u32, layer_idx as u32, t_idx as u32, 0]);
            }
            global_idx += n_tokens as u32;
        }
    }

    Tokenized { tokens, mask, structure }
}

/// Rebuild a state dict from tokens/mask/structure, restoring original
/// shapes (equivalent of Theta's `detokenize`).
pub fn detokenize(tok: &Tokenized, reference: &StateDict) -> StateDict {
    // Group token indices per layer, restore lexicographic structural order
    // (stable sort by structure columns, last key first — as in Theta).
    let mut out: StateDict = Vec::new();
    let max_layer = tok.structure.iter().map(|s| s[1]).max().unwrap_or(0);
    for layer_idx in 0..=max_layer {
        let mut idx: Vec<usize> = (0..tok.structure.len()).collect();
        for col in (0..4).rev() {
            // stable sort by structure[.., col]
            let mut order = idx.clone();
            order.sort_by_key(|&i| tok.structure[i][col]);
            idx = order;
        }
        let mut values: Vec<f32> = Vec::new();
        for &i in &idx {
            if tok.structure[i][1] != layer_idx {
                continue;
            }
            for (j, &m) in tok.mask[i].iter().enumerate() {
                if m {
                    values.push(tok.tokens[i][j]);
                }
            }
        }
        // Match against the reference state dict's layer order.
        let (name, t) = reference
            .iter()
            .filter(|(_, t)| !t.data.is_empty())
            .nth(layer_idx as usize)
            .expect("layer count mismatch between tokens and reference");
        let tensor = Tensor { shape: t.shape.clone(), data: values };
        out.push((name.clone(), tensor));
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    fn t(shape: Vec<usize>, data: Vec<f32>) -> Tensor {
        Tensor { shape, data }
    }

    #[test]
    fn roundtrip_wide_and_packed() {
        let sd: StateDict = vec![
            ("w".into(), t(vec![4, 300], (0..1200).map(|x| x as f32).collect())),
            ("b".into(), t(vec![8], (0..8).map(|x| x as f32).collect())),
        ];
        let tok = tokenize(&sd);
        // 4 rows * ceil(300/256)=2 tokens = 8 wide tokens; biases: ceil(8/256)=1 packed.
        assert_eq!(tok.tokens.len(), 9);
        assert_eq!(tok.tokens[0].len(), TOKEN_SIZE);
        assert_eq!(tok.structure[0], [0, 0, 0, 0]);
        assert_eq!(tok.structure[8], [8, 1, 0, 0]); // packed bias token
        assert!(!tok.mask[1][44]); // padding beyond width 300 (token col 1 starts at 256)
        assert!(tok.mask[1][43]);
        let back = detokenize(&tok, &sd);
        assert_eq!(back.len(), 2);
        assert_eq!(back[0].1.data, sd[0].1.data);
        assert_eq!(back[1].1.data, sd[1].1.data);
    }

    #[test]
    fn detokenize_preserves_shapes() {
        let sd: StateDict = vec![("x".into(), t(vec![3, 5], vec![1.0; 15]))];
        let back = detokenize(&tokenize(&sd), &sd);
        assert_eq!(back[0].1.shape, vec![3, 5]);
        assert!(back[0].1.data.iter().all(|&v| v == 1.0));
    }
}
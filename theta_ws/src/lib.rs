//! # theta_ws — pure-Rust weight-space primitives for Theta
//!
//! Reverse-engineered port and extension of `weightspacelabs/theta-3B`
//! (Weight Space Labs, MIT). Theta is a conditional VAE over *model weights*:
//! it tokenizes a state dict into 256-float tokens, encodes them to a
//! 128-dim latent, and decodes latents back into weights.
//!
//! This crate provides the parts that do **not** require running the 3B
//! transformer:
//!
//! - [`tokenizer`]: faithful port of Theta's `ThetaTokenizer` (token/mask/
//!   structure representation, wide + packed slicing, detokenize).
//! - [`safetensors`]: minimal zero-dep reader (F32/F16/BF16).
//! - [`latent`]: latent/weight-space algebra (slerp, task vectors, norms).
//! - [`distill`]: **training-free teacher distillation** — update student
//!   weights from an existing teacher checkpoint with zero gradient steps,
//!   using only what already exists.
//!
//! Running the encoder/decoder forward pass (the 3B transformer itself) is a
//! separate concern; see `REVERSE_ENGINEERING.md` for the Rust kernel plan.

pub mod distill;
pub mod embeddings;
pub mod kernels;
pub mod refine;
pub mod latent;
pub mod safetensors;
pub mod theta_net;
pub mod tokenizer;

pub use distill::{DistillStrategy, distill};
pub use latent::{cosine, slerp, task_vector, l2_norm};
pub use safetensors::{read_safetensors, write_safetensors, Tensor};
pub use theta_net::{synthetic_state_dict_for_tests, ThetaNet};
pub use tokenizer::{tokenize, detokenize, Tokenized, TOKEN_SIZE};

/// A model state dict: ordered (name, tensor) pairs, float tensors only.
pub type StateDict = Vec<(String, Tensor)>;

/// Convenience: flatten a state dict to one long f32 vector (weight vector).
pub fn flatten_state(sd: &StateDict) -> Vec<f32> {
    sd.iter().flat_map(|(_, t)| t.data.iter().copied()).collect()
}
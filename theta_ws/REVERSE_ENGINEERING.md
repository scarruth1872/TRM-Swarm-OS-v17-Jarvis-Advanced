# Theta-3B Reverse Engineering — Pure Rust Port Plan

Target: `weightspacelabs/theta-3B` (Weight Space Labs, MIT, released 2026-12-08).
Sources: `github.com/weightspacelabs/theta` (src/theta/*), HF model card + configs.

## 1. What Theta actually is

A **conditional VAE over model weights** — not a chat model. It never sees
text/images/code directly; its "corpus" is 50,000 open-weight models curated
from 3.2M+ Hugging Face checkpoints.

Pipeline: `state_dict → tokens → encoder → latent (128-d) → decoder → tokens → state_dict`

## 2. Architecture (from source, exact)

`ThetaConfig.model`:

| Field | Value |
|---|---|
| `input_dim` / `output_dim` | 256 (token size) |
| `latent_dim` | 128 |
| `condition_dim` | 128 |
| `d_model` | **3072** (from `model/config.json`, 3B checkpoint) |
| `num_layers` | **14** (encoder and decoder) |
| `nhead` | `d_model / 128` = **24** (head dim fixed at 128) |
| `adaln_every_n_layers` | 1 (decoder conditions every layer) |
| sampler | `NormalGaussian` (reparameterization) |

Each half is a `ThetaTransformer`:

```
input_layer:   Linear(256 → 3072, no bias)
position:      ProjectedSinusoidalPositionEmbeddings(3072, pos_columns=[1,2])
               + LAPE concat (position_encoding_concat)
core:          GPTTransformer — NON-CAUSAL, with adaLN conditioning
output_layer:  Linear(3072 → out, with bias)   # encoder: 128 latent; decoder: 256
```

Encoder: 256 → 3072 → … → 128 (latent). Decoder: 128 → 3072 → … → 256 (tokens).
Init is GPT-2 style; adaLN heads zero-initialized.

### Conditioning signals (both 512-dim, normalized to first 512)

- **description** → adaLN on the **decoder only** (dropout 0.1). Steers what
  the decoded model is *for*.
- **LAPE** (Layer-Aligned Positional Embeddings) → position-encoding concat on
  **encoder and decoder** (dropout 0). Generated from each state-dict key's
  exact name+shape via Theta's LAPE prompt; checkpoint ships a precomputed
  store (`preprocessing/lape.safetensors`, `lape_index.json`). Resolved by
  exact tensor name+shape, else explicit dict.

## 3. Tokenizer (the reversible part — ported in this crate)

`ThetaTokenizer` (tokensize=256, PACK_MAX_ROW_WIDTH=2):

1. **Flatten**: every float, non-empty tensor → rows via
   `reshape(1 if ndim<=1 else shape[0], -1)`.
2. **Wide** (row width > 2): pad columns to a multiple of 256; each 256-wide
   slice is a token. Structure row = `(global_idx, layer_idx, channel, col)`.
3. **Packed** (row width ≤ 2 — biases, 1-D params): flatten whole tensor,
   pad, slice into 256-wide tokens. Structure = `(global_idx+t, layer_idx, t, 0)`.
4. **Mask**: true on real elements, false on padding.
5. **Detokenize**: stable-sort tokens by structure columns (last key first),
   unmask, flatten per layer, reshape back to reference shapes.

Position columns used by the transformer are `[1, 2]` = (layer, row).
Windows (`windowing.py`) chunk the token stream for bounded memory and
stitch back; padding positions advance in layer/row steps only.

**Window semantics (validated 2026-12-14, metal + cloud)** — the encoder and
decoder attend *across the tokens/latents within one window*; a window is ONE
item, not N single-token items:

- **Encode**: all T tokens go in as ONE `(T,256)` window item. Encoding T
  single-token windows instead gives different latents (measured: max diff
  2.91, cosine 0.714 vs the window form) — the cross-token attention is the
  difference. `ThetaNet::encode` implements the window semantics.
- **Decode**: the T latents go in as ONE `(1,T,128)` item so decoder attention
  runs across them. `wsl-theta`'s `batch_decode` has a broadcasting quirk: with
  B>1 latents and T=1 positions, `x (B,d) + pos_emb (B,1,·)` broadcasts to
  `(B,B,·)` — a wrong-shaped output that looks plausible. Per-latent B=1 calls
  dodge the quirk but skip cross-latent attention. The `(1,T,128)` form is the
  verified-correct expression (output `(1,T,256)`).
- **Fixture contract**: `tools/make_ref_out.py` generates the 3-key
  `ref_out.json` (`tokens_in`, `latents`, `decoded`) that `validate_200m` needs,
  using exactly these semantics. Sand-box and metal validation agree:
  ENCODE max err 4e-6, DECODE 8e-6, cosine 1.000000.

**This crate ports all of it**: `theta_ws::tokenizer::{tokenize, detokenize}`
with round-trip tests.

## 4. What "improve in pure Rust" means here

Done in `theta_ws` (zero deps):

- `tokenizer` — faithful port + round-trip tests.
- `safetensors` — minimal reader **and writer** (F32/F16/BF16, hand-rolled header parser).
- `latent` — slerp, task vector, cosine, norms (weight-space algebra).
- `distill` — training-free teacher distillation (§5).
- `kernels` — **DONE**: erf/GELU/SiLU, LayerNorm (plain + affine), RMSNorm,
  softmax, multi-head non-causal SDPA with per-head RMS-normalized q/k.
- `theta_net` — **DONE**: full encoder + decoder + sampler forward pass
  (`ThetaNet::from_state_dict` / `encode` / `decode`), faithful to the
  checkpoint tensor names verified against the released safetensors header:
  per-token VAE (256 → 128 latent, no pooling), encoder blocks unconditioned
  (affine LN, eps 1e-5), decoder blocks adaLN-Zero (plain LN eps 1e-6,
  gated attn/mlp, final adaLN), LAPE via positional-concat on both halves,
  description via ConditionEmbedder bottleneck on the decoder only, learned
  null description when absent, `fc_mean` sampler. Integration-tested
  end-to-end: tokenize → encode → decode → detokenize.

Still needed for production use on real checkpoints:

- Faster matmul kernels (current ones are O(n²) scalar loops; fine for
  tests, slow for 3B). On-metal or `room-cli gpu` required: 12 GB f32 /
  6 GB f16 weights.
- Latent refinement (Theta's 10-step recovery) is **gradient-based**; pure-Rust
  options: (a) port autograd for the decoder only, (b) derivative-free
  latent search (CMA-ES / coordinate search) against a cheap proxy metric,
  or (c) keep refinement in Python via `wsl-theta` and call it as a subprocess.
  Recommendation: (c) first, (b) for the sovereign/offline path.

## 5. Teacher distillation — "training isn't needed, only updated weights"

`theta_ws::distill` updates a student checkpoint from a teacher checkpoint
with **zero gradient steps, zero training data**. We use what exists:

| Strategy | Operator | Use case |
|---|---|---|
| `Copy` | teacher weights into same-shape student layers | head/layer swap between compatible models |
| `ScaleAlign` | student layer mean/std → teacher's | adopt teacher activation statistics, keep student shape |
| `TaskVector` | `W' = W_s + λ(W_t − W_s)` | task arithmetic; blend behaviors |
| `Slerp` | spherical interp per layer | interpolation along weight-space directions |

Layers match by exact name, then fuzzy token overlap (>0.5); unmatched layers
untouched. Every update is reported with teacher-alignment (cosine) for the
council to audit.

Connection to Theta's own findings: Theta showed latents can be **refined in
10 steps** to recover most accuracy (ResNet-50 ImageNet 60.4% → 67.4%). The
same logic applies at weight level: a teacher's weight-space direction is a
free "gradient-free improvement signal". The swarm can propose λ / strategy /
layer subsets, decode, and score — no training loop anywhere.

## 6. TRM Swarm OS integration hooks

- **Council (K3)**: distill variants are cheap to produce; council votes which
  `(student, teacher, strategy, λ)` combo to keep, using existing eval hooks.
- **Weight-space evolution**: mutate latents/weights, distill back, measure —
  replaces "train a new model" with "update weights we already have".
- **Model inventory**: embed every on-disk model (50k precomputed embeddings
  dataset exists: `weightspacelabs/theta-embeddings`) to cluster ancestors and
  find candidate teachers.
- **Honesty guard**: reconstruction is lossy for some families (ViT on
  ImageNet: 0.8% raw → 30.6% refined). Always evaluate before promoting.

## 6.5 Stage 3 — real-checkpoint validation (theta-200M, PASSED)

The Rust port was cross-validated end-to-end against the reference
`wsl-theta` pipeline on the real `weightspacelabs/theta-200M` checkpoint
(d_model=1024, 8 layers, latent 128):

- **Method**: reference latents + decoded tokens generated with PyTorch on an
  RTX 4090 (`ThetaModel.from_pretrained`, seeded inputs); an independent
  numpy re-implementation from raw safetensors weights confirmed the torch
  reference (5e-6 agreement); Rust output compared against both.
- **Result**: ENCODE max_abs_err=7e-6, DECODE max_abs_err=6e-6, cosine=1.000000.
  Per-block activation norms match the reference exactly (17/17 checkpoints).
  Reproduce: `cargo run --release --example validate_200m` (needs
  `/tmp/theta200m/{model.safetensors,ref_out.json}`).
- **Bug found and fixed (adaLN gate broadcast)**: the decoder's gated residual
  updates (`x + gate_i * branch`) originally zipped the gate vector against
  *rows*, so row `i` received scalar `gate_i[i]` instead of the full
  per-feature gate shared by every row. Encoders are unconditioned (no gates),
  which is why encode matched while decode diverged (cosine 0.40 → 1.00 after
  fix). Lesson: adaLN modulation vectors broadcast across the sequence axis,
  they are not per-token.
- Debug hooks retained: `ThetaNet::decode_debug` / `decode_block_norms`
  (`#[doc(hidden)]`) expose per-stage intermediates for future cross-validation.

### Real-weight distillation demo (theta-200M teacher → perturbed student)

`examples/make_student.rs` builds a drifted "student" from a real teacher by
adding deterministic noise (scale relative to tensor RMS). The council hook then
runs end-to-end on real weights:

```bash
cargo run --release --example make_student -- teacher.safetensors student.safetensors 0.01
# from swarm_v2_rust_kernel/:
cargo run --release -- distill -m manifest.txt --top 2 -o out/
```

Result on theta-200M: 8 combos enumerated, top 2 (task-vector λ=0.25, slerp
λ=0.25, proxy=1.000) voted 14/0 ENACTED, approved weights written as valid
safetensors (157 tensors each).

**Memory fix (streaming proposal):** `propose_variants` originally materialized
every variant at once — 8×864 MB OOM-killed the 7.8 GB sandbox. It now scores
all combos in pass 1 without retaining weights (peak = one variant), then
re-materializes only the top `keep` in pass 2.

### Derivative-free refinement validated on real weights

`examples/refine_200m.rs`: perturbs the reference latents of theta-200M, then
runs cycle-consistency refinement (finite-difference descent, `refine.rs`).
Measured (deterministic, 8 steps × 32 probes, lr=1.0; original reference run):

- cycle loss at the reference latent (`z_ref`): 0.4962
- perturbed latent cycle loss: 0.5197 (excess 0.0235)
- refined: 0.4980 — **92% of the excess eliminated**, monotone descent, no
  oscillation.

**Head-to-head vs gradient descent (2026-12-12, same starting point, same
objective, regenerated reference):** `tools/grad_refine_headtohead.py` runs the
torch side (Adam, lr=0.05, 10 steps) from the identical LCG perturbation.

- **Cross-validation: the two implementations agree to 1e-6 on the objective**
  (Rust floor-at-z_ref 0.587717 vs torch 0.587716) — an independent check of
  the Rust port against the `wsl-theta` package, on top of the earlier
  numpy/torch agreement.
- Rust derivative-free: 0.618791 → 0.582857 in 8 steps (256 encode/decode
  pairs), cosine 0.9696 with the original latent preserved.
- Torch gradient: 0.618790 → **0.235019** in 10 Adam steps (~60
  forward-equivalents).
- Efficiency: gradient removes ~10.7× more loss per forward-equivalent than
  the derivative-free search at this scale (earlier estimate ~129×; same
direction, newly measured).

**Correction to the earlier framing:** the loss at `z_ref` is *not* an
"intrinsic floor" — it is just the objective's value at one particular latent.
The gradient run proves latents with far better round-trip consistency exist
(0.235 « 0.588). The two optimizers characterize differently:

- derivative-free = **conservative**: small movement, token fidelity preserved
  (cosine 0.9696; decoded token stats stay near the original)
- gradient = **aggressive**: far lower cycle loss, but the decoded token
  statistics drift (mean −0.73 vs −0.14 original) — it trades token fidelity
  for round-trip consistency

Both are legitimate points on the manifold (the refined latent is not a
degenerate fixed point: std 1.20, range ±3.2, loss independently re-measured).
Use the derivative-free path when fidelity matters and no autograd is available;
the gradient path when cycle consistency is the goal and torch is present.

### Model-inventory clustering (theta-embeddings)

`theta_ws::embeddings` loads the 50k-model population embeddings
(`weightspacelabs/theta-embeddings`, via `tools/parquet_to_lines.py`) and
classifies them with deterministic k-means (k-means++ init). Verified on the
theta-200M population: clusters align with real model families (BERT family,
Qwen family, ViT cluster, T5/ResNet, a 98.5%-vision cluster) in 0.8 s for
50k×128. Latent norms have a heavy tail (median 0.57, max >2000) — unit-
normalize before clustering, and never use farthest-point init on this space.

```bash
python3 tools/parquet_to_lines.py population.parquet population.txt
cargo run --release --example cluster_population -- population.txt 8
```

**Cross-scale validation (2026-12-12):** the same pipeline clustered the theta-1B and theta-3B populations
(50k×128 each, 0.8 s / 0.7 s) and recovers the same family structure — BERT/Qwen/distilbert, Qwen2/LLaMA,
ViT/T5/ResNet, Florence2/Whisper clusters appear at all three scales. The 128-d latent carries family identity
scale-invariantly. Hypothesis, not yet tested: centroids transfer across populations as seeds/initializers.

### Performance baseline (this 4-core sandbox, release, scalar f32)

| path | GFLOP/s | notes |
|---|---|---|
| per-row scalar dots | ~2.6 | fallback for ragged/odd shapes |
| serial blocked (`linear_blocked`) | ~3.9 | 1.5× scalar; PyTorch-layout weights, no transpose |
| parallel `linear_rows` | up to ~14.9 | **5.7× scalar**; 2.4× at 4-token decode sizes |

`linear_rows` dispatches: blocked+row-parallel (std::thread::scope, zero-dep)
when `rows×out_dim ≥ 8192` and ≥2 cores; results bit-identical to serial.
Reproduce: `cargo run --release --example bench_kernels`.

## 7. Quick reference

```bash
pip install wsl-theta          # Python side (Theta itself)
pip install safetensors        # export/import

# This crate
cd theta_ws && cargo test
```

```rust
use theta_ws::{distill, DistillStrategy, read_safetensors};
let student = read_safetensors("student.safetensors")?; // BTreeMap
let teacher = read_safetensors("teacher.safetensors")?;
let (updated, report) = distill(&student.into(), &teacher.into(),
    DistillStrategy::TaskVector { lambda: 0.3 });
```

Upstream papers: SANE (2406.09997), HuggingSANE (2510.02096), GeoSANE
(2603.23408), WeightCLIP (2607.03551), NiNo (2409.04434), GHN-3 (2303.04143).
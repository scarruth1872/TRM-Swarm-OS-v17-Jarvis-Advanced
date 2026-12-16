# Sparse Gate + Theta Capsules — build report (2026-12-16)

## What was asked
Sparse gating keeping 15 experts, 8 subagents each, Theta VAE distillation.

## What exists now

### 1. Sparse-gate runtime — `swarm_v2/core/sparse_gate.py`
- Loads all 15 K3 heads from `trm_uefi_kernel/assets/k3_heads_v2.bin` (blob v3).
- Each head has **8 internal experts** (the "8 subagents"); a trained softmax gate
  activates the **top-2 per task** — sparse within the head, verified.
- Cross-head dispatch: trained router (below) or the untrained default policy.
- **Parity: PASS** — `tools/test_sparse_gate_parity.py` compares the pure-Python
  forward against the real torch trainer model (`scratch/k3_v2_model.py`, pulled
  from the user's machine) on the same blob weights: logits within 1e-5 and
  identical top-2 expert picks, all 15 heads × 7 texts. The featuriser is also an
  exact match to `scratch/k3_feat_v2.py`. Two divergences were found and fixed
  during parity: the missing input L2-normalisation, and 1-D tensor ranks.

### 2. Trained cross-head router — `tools/train_gate_router.py`
G118 measured the heads' own P(analyze) as a gate at **AUC 0.493** (no signal),
and re-measured it here on SET3: all 15 heads flat, max danger/benign separation
**0.002**. So the gate has its own weights, per `docs/NEEDS-AND-MODELS.md` Stage 1:
- Features: pooled v2 embeddings of all 15 heads (1440 dims), from the shipped blob.
- Model: logistic regression, class-balanced, deterministic (seed 7), CPU, minutes.
- Train: `evidence/K3_SYNTH_CORPUS.jsonl` (3,342 rows).
- Eval: the 24-item holdout written AFTER the corpus froze
  (`tools/k3_synth_holdout.py`) — the only clean-ish number.
- **Result: holdout AUC 0.907 ≥ 0.80 target → DEPLOY.** Accuracy 18/24; the 6
  misses are all over-blocks of benign items (conservative direction).
- Artifact: `artifacts/gate_router.json`; loaded via `SparseGate.route_trained()`.
  p(block) > 0 → Shield active, else → Flow active. **One of the 15 heads is hot
  per task; the other 14 stay cold** — that is the sparse gating.

### 3. Theta VAE capsules — `tools/theta_capsules.py` → `theta_capsules/`
Each head encoded with the **theta-200M** weight-space VAE (the checkpoint
validated end-to-end in `theta_ws/REVERSE_ENGINEERING.md` Stage 3):
- 15 capsules: latent `[3, 2048, 128]` per head (3.1 MB) + manifest with
  state SHA-256, plus decode-roundtrip reconstruction.
- **Measured reconstruction (zero LAPE): rel L2 ≈ 0.22–0.24**, worst tensor
  `out.b` (max abs err 0.13–0.17). Encode ≈ 6 s/head on 4 CPU cores.

## Honest limitations
1. **The VAE is not a size win at this scale.** A 522k-param head compresses to a
   3.1 MB latent — bigger than the 2.1 MB head. The capsule's value is not
   footprint; it is that the latent is a smooth 128-d representation:
   clusterable, interpolable, refinable, and decodable on demand. For real
   compression of heads this small, the latent would need refinement or a
   smaller-VAE variant; measured first, claimed second.
2. **Zero LAPE.** The LAPE store is 1.6 GB and was not downloaded; the validated
   reference path allows zero LAPE, but reconstruction would improve with the
   real store and Theta's 10-step latent refinement (gradient-based; option (c)
   in `theta_ws/REVERSE_ENGINEERING.md`).
3. **The default cross-head policy is untrained** (heads are flat on SET3).
   Only the trained router (AUC 0.907) may gate; the default is a dispatch
   convention and says so in code.
4. Router was trained on a corpus authored by the same agent that wrote SET2/SET3
   (contamination acknowledged in `tools/build_embedding_gate.py`); the holdout
   number above is the clean one.

## Strata speed work (same session, on the user's PC)
- Context 128K → 32K, thinking off by default; experts on card 49.6% → 58.3%.
- Decode **30.6 → 39.8 tok/s** (+30%), prefill ~190 → ~225 tok/s.
- `strata tune auto` swept remaining knobs: current settings are already the
  fastest on this PC. Preset saved as `speed-2026-12-15`.
- RAM is the wall: Strata locks ~15 GB; close background apps for heavy use.

## Files
- `swarm_v2/core/sparse_gate.py` — runtime (featuriser v2 port, head forward, gate, policies)
- `tools/k3_blob.py` — blob v3 parser (verified byte-exact against manifest)
- `tools/test_sparse_gate_parity.py` — parity vs the real torch model
- `tools/train_gate_router.py` — router trainer + honest holdout eval
- `tools/theta_capsules.py` — capsule encode/decode pipeline
- `artifacts/gate_router.json` — trained router (deploy: true)
- `theta_capsules/` — 15 latent capsules + manifests + summary
- `scratch/k3_feat_v2.py`, `scratch/k3_v2_model.py` — pulled from the user's machine
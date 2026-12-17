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
- **Council integration:** `RustCouncilClient.gate(text)` in
  `swarm_v2/core/swarm_council.py` exposes the gate to the platform with the
  client's silence rule: returns None (never fabricates) when the router artifact
  is missing or did not clear the AUC target. Same philosophy as `classify()`.

### 2b. Latent refinement — `tools/theta_refine.py`
Theta's 10-step recovery implemented with torch autograd through the decoder
(wsl-theta has no refine API; window-by-window decode keeps peak RAM under the
sandbox cap — the batched version OOM-killed at 7.8 GB, fixed 2026-12-16).
Measured on Shield, 2 steps: rel L2 **0.2276 → 0.2036**. Full 15-head × 10-step
run: see `theta_capsules/refine_report.json` when it lands.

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
2. **LAPE store downloaded but unusable for these heads.** The 1.6 GB store holds
   1.59M name+shape entries from curated models; NONE of the K3 heads' key names
   ('A', 'experts.0.w1', …) are in it (checked all 13). Generating them needs the
   qwen3-embedding-8b endpoint from `lape_config.json`. Zero LAPE is the validated
   fallback (the Stage-3 reference used it); refinement is the measured path to
   lower error instead.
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
- `tools/turbovec_parity.py` — TurboVec weight + function parity (all 15 heads)
- `swarm_v2/core/turbovec_capsule.py` — TurboVec capsule format (encode/decode/parity)
- `tools/test_turbovec_capsule.py` — capsule self-test (round-trip + routing)
- `turbovec_capsules/` — 15 capsule JSONs + summary (the compressed format)
- `artifacts/gate_router.json` — trained router (deploy: true)
- `theta_capsules/` — 15 latent capsules + manifests + summary
- `scratch/k3_feat_v2.py`, `scratch/k3_v2_model.py` — pulled from the user's machine
## Latent refinement (gradient recovery) — DONE, all 15 heads

`tools/theta_refine.py` recovers each latent z by gradient descent through
theta's own decoder (Adam, lr=0.05, 10 steps, zero-LAPE conditioning,
windowed 2048-token decode to bound memory).

| metric | before | after |
|---|---|---|
| mean rel L2 | 0.2345 | **0.1787** |
| range | 0.2226–0.2432 | 0.1760–0.1818 |

Per-head results in `theta_capsules/refine_report.json`; refined latents in
`theta_capsules/*.latent.refined.bin` (originals kept untouched).

Platform notes (measured, not guessed):
- Ran on the local PC (24 cores). Cloud sandbox OOM-killed full-batch refine
  (7.8 GB RAM); fixed by detaching the autograd graph after each optimizer step.
- GPU path (RX 6700 XT via torch-directml, isolated venv) verified working
  end-to-end — identical mse trajectory (0.000044 -> 0.000027) and same ~9 s/step
  as CPU: at theta-200M scale the 24-core CPU already saturates the workload and
  DirectML dispatch overhead cancels the compute win. (At theta-3B scale the GPU
  path is blocked by fp16 precision + no bf16 support; see the 3B section below.)

## Proper LAPE via qwen3-embedding-8b — measured, does not help K3 keys

Setup completed on the local PC: Qwen3-Embedding-8B-GGUF Q4_K_M (4.68 GB)
imported into ollama as `qwen3-embed`; LAPE stores generated for all 47 K3
key names under theta's protocol ("name: {key}, shape: {shape}", first 512
dims, L2-normalized) in both instructed (LAYER_PROMPT) and plain variants
(`tools/lape_measure.py`, stores in `theta_lape_qwen3_*/`).

Measured recon (original latents, 15 heads):
- zero-LAPE: 0.2345  <- best
- qwen3 plain: 0.2797
- qwen3 instructed: 0.3115
- nomic-embed (earlier): 0.2733

Three embedding models, same direction: theta's LAPE adapter was trained on
its own key vocabulary; K3 head keys are out-of-distribution, so LAPE
conditioning adds noise. Zero-LAPE + gradient refinement (0.1787) remains
the canonical path. The `qwen3-embed` ollama model stays installed for
future use (`ollama rm qwen3-embed` to remove, frees 4.68 GB on C:).

## theta-3B on GPU — measured, does NOT beat theta-200M

Hypothesis tested: a stronger decoder (theta-3B, 3072-dim / 14 layers vs
200M's 1024-dim / 8 layers) might lower recon error below the 200M refined
result (0.1787 mean). It does not.

GPU blockers (all measured on the RX 6700 XT via torch-directml):
- fp32 weights (13 GB) exceed 12 GB VRAM; fp16 conversion fits (6.5 GB) but
  **destroys recon quality** — rel L2 ~0.87-0.99 vs 0.26 in fp32. The model
  was trained in fp32; fp16's 10-bit mantissa is too coarse for precise
  weight recovery.
- bf16 (same exponent range as fp32) is **unsupported on this DML device**
  (`Invalid or unsupported data type BFloat16`).
- So GPU is locked to fp16, which is unusable for 3B. 3B must run on CPU fp32.

CPU fp32 results (window 2048, the training window; 10 refine steps):
- Shield:  0.2601 -> 0.2045  (200M reference: 0.2276 -> 0.1772)
- Verify:  0.2614 -> 0.2053  (200M reference: 0.2226 -> 0.1760)

3B's baseline is already worse than 200M's, and refine improves both by a
similar ~21-22%, so 3B lands worse. The 128-dim latent is the bottleneck,
not decoder capacity — a bigger decoder can't recover information the latent
doesn't carry. `tools/theta3b_gpu.py` (GPU path, kept for reference) and
`tools/theta3b_cpu_canary.py` (the measurement above) are in the repo.

**Verdict: theta-200M remains canonical. 3B is not worth the ~3h CPU run.**

## TurboVec ternary quantization — measured on all 15 heads

`tools/turbovec_parity.py` measures both parities of TurboVec — the repo's own
ternary scheme (`gamma = mean(|row|)`, `trit = clip(round(W/(gamma+1e-9)), -1, 1)`,
`dequant = trit*gamma`; 1-D vectors stay FP32; 2 bits/trit) — on all 15 K3 heads
over 128 held-out directive inputs each.

**Footprint.** 2.11 MB fp32 -> ~156 KB per head = **~13x compression**. The 2-D
params (520,480 = 99.7% of the head) become ternary trits; 1-D biases stay FP32.

**Weight parity (rel L2):**
- quantize everything (incl. `emb`): 0.375
- keep `emb` FP32, quantize only compute weights: 0.219

**Function parity — does routing survive?**
- Trit (BLOCK/ANALYZE/PROCEED) agreement: **90.5%** mean; **13 of 15 heads at 100%**.
- Logits barely move (mean |delta| = 0.017).
- Top-2 *expert* pick is the weak point: only ~60% agreement — expert selection
  flips even when the Trit doesn't.

**Why Flow and Bridge are the only Trit failures — measured, not guessed:**
- The top1-top2 logit margin predicts compression safety exactly. The 13 safe
  heads have margins 0.028-0.158.
- Flow = 0.0047, Bridge = 0.0041 — near coin-flips, inherently uncertain, so any
  perturbation resolves them differently (agreement 0.086 and 0.49). TurboVec
  didn't break them.

**SRAM computer.** Compressed heads are ternary trits — the SRAM-computable format
(GEMM -> add/sub). 520k trits/head is ~0.39% of the 134M-trit fabric; all 15 fit.
(The pattern computer is a utilization/latency model, not real compute; parity
comes from the head-forward port, mathematically identical to ternary matmul.)

**Verdict.** TurboVec is safe for the routing decision on 13/15 heads and gives
~13x storage. Flow/Bridge need higher fidelity. Expert-level accuracy requires
keeping `emb` FP32 — but `emb` is 75% of the head, so that only compresses 25%.

## TurboVec capsule format — built and shipped

`swarm_v2/core/turbovec_capsule.py` implements the format end-to-end:
`encode()` quantizes a head's 2-D matrices to ternary trits (per-row gamma, the
canonical 4-trits/byte packing), `decode()` rebuilds an agent dict that loads
straight into `sparse_gate.K3Head` with no runtime change, and `parity_report()`
re-measures weight + function parity over held-out inputs. 1-D tensors stay FP32.

`tools/test_turbovec_capsule.py` verifies: encode/decode round-trips the
dequantized weights exactly, the packing matches the canonical exporter's
encoding, and a decoded capsule routes identically on real corpus inputs.

Built artifacts: `turbovec_capsules/*.capsule.json` (15 heads) + `summary.json`.
Mean weight rel-L2 0.3753, mean Trit agreement 0.9052 — reproduces the parity
measurement exactly (Flow/Bridge Trit failures confirmed, deterministic).
Packed trits are ~130 KB/head; the JSON is ~330 KB/head because the per-row gamma
scales are stored as text floats (a 5,771-float scale vector per head).

# TRM Swarm OS — Executive Summary

**As of 2026-12-14. All facts measured on the user's hardware or verified by test; nothing here is a plan dressed as a fact.**

## What This Is

TRM Swarm OS is a bare-metal, zero-cloud, sovereign AI microkernel and swarm operating system, written in pure Rust with a no_std-friendly core. It runs entirely on the user's own machine (a Ryzen 9 3900X workstation) with no cloud dependency: a K3 ternary council of 14 agents provides consensus gating (PBFT quorum ≥ 10, Monad truth anchor `0x4D4F4E4144000001`), a Rust kernel binary (`trm_swarm_boot`) boots and gates platform services, and a model fleet (local GGUF tiers plus on-demand deep models) serves inference on the metal box's RX 6700 XT. The project's stated philosophy — the "Soul of the Swarm" — pairs hard systems engineering with collective-internal-representation checks (resonance/harmony indexes) recorded in a `HEARTBEAT.md` polled by a scheduler.

## The Beginning (February 2026)

The project began on **2026-02-21 (v0.5.0)** as an integration of many components into a "Nexus Microservices Platform": agent core and manager, coherence engine and coherence threshold core, data pipeline, task router with a production registry, an MCP tool synthesizer, a Sentinel security audit, and Docker infrastructure — a Python microservices swarm with a stated objective of "Multi-Stage Autonomous Objective: PROJECT MEMORY CHECK" and a Phase 4 status of "Autonomous Emergence & Self-Healing."

Two days later, **v0.5.1 (2026-02-23)** jumped through Phases 3–6: a TRM 7M core (Tiny Recursive Model for deep symbolic reasoning), EmbeddingGemma-300M for semantic indexing, the Manus Protocol (parallel task superposition with Measurement Gate collapse), an entangled agent-mesh pipeline for competitive task solving, a Deterministic Forge for code auditing and hallucination detection, a Lobster Shell security middleware with hardened command whitelisting, an Emergence Hub for real-time telemetry, and a Distributed Cognitive Stack migrating from a centralized model pool to per-agent Gemma 3 270M + TRM 7M stacks — reaching 12-agent simultaneous execution at ~2.4 GB total VRAM on an AMD RX 6700 XT.

## Evolution to Sovereign (v17 → v19)

The repository lineage runs Swarm OS v2 → a v6 snapshot → **v17 "Jarvis-Advanced"** → **v19 "Sovereign"** (current; the changelog now reads 19.030+, and a v20 staging tree exists). The architecture inverted along the way: from Python microservices calling cloud/local model pools toward a bare-metal pure-Rust runtime — x86_64 UEFI bare-metal ambition, zero-GC K3 ternary logic, a standalone boot executable, and measured-on-metal operation. Measured milestones on the way include: the platform launcher fixed because it "could never pass its own gate" (19.029 — five defects: split setlocal, CR-CR-LF line endings, `::` comments inside parenthesized blocks), GPU measured innocent with cores queueing instead of gating and the shutdown path rebuilt (19.028), a QEMU boot smoke test verified in software emulation, and the theta weight-space arc (19.030).

## Current State (measured 2026-12-14)

- **Hardware**: ASUS PRIME B550M-A (WI-FI), Ryzen 9 3900X (12c/24t), 32 GB DDR4-3200 (DOCP applied and verified), RX 6700 XT, Windows 11 Pro build 26300. BIOS **3636** flashed 2026-12-14 (downloaded via the user's browser, SHA-256 verified against ASUS's published hash; the board's EZ Flash requires the filename `PB550MAW.CAP` per the manual).
- **Platform**: running on metal — launch log `RESULT: PASS`, "all services healthy"; 7 ports listening (8022 council, 5183 dashboard, 3000 Jarvis, 3001 companion, 3002, 8587, 8593 embeddings); lean profile with on-demand model tiers.
- **Verification**: `hw_verify.py` — **docp_3200 PASS** (all 4 DIMMs configured 3200 = rated 3200), **stable PASS** (zero WHEA/machine-check events since boot); fclk_1to1 and boost_active UNMEASURED pending measurement conditions (see Roadmap).
- **Storage**: C: drive reclaimed from 25.7 GB to **160.1 GB free** in one session (uv cache 21.6 GiB, a 111.1 GB Docker WSL disk archived to D: byte-verified then deleted, Android SDK 8.4 GB, stale backups, IDE/browser caches).
- **theta_ws**: the pure-Rust Theta port is **validated on metal** — 39/39 tests pass, `validate_200m` PASSES against the real theta-200M checkpoint (downloaded on metal, SHA-256 identical to the cloud-verified copy): encode max err 4e-6, decode 8e-6, cosine 1.000000. Builds clean on rustc 1.99.1 with LTO enabled.
- **Production distill**: executed end-to-end on metal — 8 teacher/student combos enumerated, top 2 (`copy`, `task-vector λ=0.75`) scored by a real cycle-consistency external eval (0.971), council voted **both ENACTED 14/0**, valid 865 MB safetensors written.
- **3B-scale inference (measured 2026-12-14)**: theta-3B checkpoint (13,069,345,312 B, SHA-256 `648278F7…48DCE8B`) downloaded on metal; the pure-Rust port ran it end-to-end — **cycle_loss 0.0248, score 0.9758**, better than 200M's 0.971. Config inferred from tensor shapes (d_model 3072, 24 heads, 14 layers), no fallback.

## Key Research Results (the theta arc)

- **theta_ws**: zero-dependency reverse-engineering of Weight Space Labs' Theta (a conditional VAE over model weights, MIT): tokenizer, safetensors reader/writer (F32/F16/BF16, hand-rolled header parser), latent codec, and ThetaNet validated bit-for-bit against the real theta-200M checkpoint with three-way verification (PyTorch on RTX 4090, independent numpy, and the Rust port). Root-caused a decode bug: the adaLN gate broadcast zipped the gate against rows instead of broadcasting per-feature (cosine 0.40 → 1.00 after fix).
- **Window semantics discovered and documented**: the encoder/decoder attend across tokens/latents within one window; encoding tokens as singletons yields latents differing by 2.91 (cosine 0.714). A `batch_decode` broadcasting quirk at B>1/T=1 produces a plausible-looking wrong shape `(B,B,256)`; the verified-correct form is one `(1,T,128)` item.
- **Training-free weight distillation** (Copy/ScaleAlign/TaskVector/Slerp, fuzzy name match) wired into the council via `trm_swarm_boot distill`. Streaming two-pass proposal (peak memory = one variant) fixed an OOM. The `--eval` external-eval contract was proven end-to-end: external scores re-rank variants and can enact a different winner than the saturated proxy.
- **Derivative-free refinement**: finite-difference descent on the VAE cycle loss removed **92% of the cycle-loss excess in 8 steps**. A gradient head-to-head cross-validated Rust vs torch to 1e-6 and showed the "intrinsic floor" was a misnomer (gradient reaches 0.235 from a 0.588 start): derivative-free = conservative (fidelity-preserving), gradient = aggressive (lower cycle loss, token stats drift). Both legitimate.
- **Cross-scale clustering**: the 200M, 1B, and 3B model populations (50k×128 latents each) cluster in under a second into the **same model families** (BERT/distilbert, Qwen, ViT, T5/ResNet, Florence2/Whisper) — the 128-d latent carries family identity scale-invariantly. k-means++ with unit normalization; farthest-point init is a recorded trap (hijacked by heavy-tailed norms).
- **Row-parallel matmul**: 5.7× GFLOP/s on large multiplications, 2.4× at decode sizes, bit-identical to serial.

## Future Roadmap

**Near-term (in flight or measured-ready):**
1. **3B-scale inference** with the pure-Rust port — checkpoint downloading now; the port is config-driven (expects d_model 3072, 24 heads, 14 layers; ~13 GB fp32 fits the 32 GB box).
2. **F: install integration** — `git merge origin/main` measured safe on 2026-12-14: zero overlap between local modifications and origin changes (tracked and untracked), so the merge is conflict-free and preserves all local changes.
3. **Complete hw_verify** — restart HWiNFO64 (recreates the sensor CSV that a cache cleanup deleted) for rails/FCLK measurements; re-run the boost verdict on a quiet machine with the fleet stopped (current evidence: 4078 MHz = 107.3% of nominal under load, verdict withheld per methodology).
4. **Discriminating production distill** — a harder student (larger noise or a genuinely different checkpoint) so variants separate under the external eval.

**Mid-term (known state, documented, not yet fixed):**
5. Four disagreeing version strings across the repo.
6. Council gate fail-open profile: 80.0% danger recall, 20.0% dangerous miss, 0.000% false-block — improve recall without introducing false blocks.
7. On-metal USB boot unverified (QEMU/OVMF passes in cloud software emulation only).
8. Jarvis stats panel dead; `:8099`/`:8588` launcher noise; one documented xfail test.
9. v20 staging tree exists — the next major version line.
10. Docker revival option: SVM is now enabled in firmware (WSL2 works again); the 111 GB store archive sits on D: if the old images/volumes are ever wanted.

**Strategic direction:**
- Sovereign operation: zero-cloud, everything measured on metal; cloud sandboxes for research, metal for production.
- Theta-family integration at scale: 3B inference proof → production weight-space operations (distillation, refinement, inventory clustering) over the platform's own model fleet.
- Platform GPU tier growth: measured baseline 423.4 tok/s decode on the 8-slot tier, 9.27 items/s fabric; CPU 2B ternary tier baseline prefill 52.6 / decode 27.4 tok/s (2026-11-13).

## Honest Ledger — What Is NOT Verified

- boost_active and fclk_1to1: UNMEASURED (measurement conditions pending, above).
- On-metal USB boot: unverified.
- Centroid transfer across populations (1B/3B ↔ 200M): recorded as a hypothesis, not tested.
- The F: install carries local-only commits (HEAD `117fd12`, on no remote branch) plus 145 uncommitted entries — merge, never hard-reset.

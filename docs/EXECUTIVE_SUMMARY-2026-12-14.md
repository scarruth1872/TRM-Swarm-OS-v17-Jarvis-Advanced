# TRM Swarm OS — Executive Summary

**As of 2026-12-14 (updated after the quiet-machine verification). All facts measured on the user's hardware or verified by test; nothing here is a plan dressed as a fact.**

## What This Is

TRM Swarm OS is a bare-metal, zero-cloud, sovereign AI microkernel and swarm operating system, written in pure Rust with a no_std-friendly core. It runs entirely on the user's own machine (a Ryzen 9 3900X workstation) with no cloud dependency: a K3 ternary council of 14 agents provides consensus gating (PBFT quorum ≥ 10, Monad truth anchor `0x4D4F4E4144000001`), a Rust kernel binary (`trm_swarm_boot`) boots and gates platform services, and a model fleet (local GGUF tiers plus on-demand deep models) serves inference on the metal box's RX 6700 XT. The project's stated philosophy — the "Soul of the Swarm" — pairs hard systems engineering with collective-internal-representation checks (resonance/harmony indexes) recorded in a `HEARTBEAT.md` polled by a scheduler.

## The Beginning (February 2026)

The project began on **2026-02-21 (v0.5.0)** as an integration of many components into a "Nexus Microservices Platform": agent core and manager, coherence engine and coherence threshold core, data pipeline, task router with a production registry, an MCP tool synthesizer, a Sentinel security audit, and Docker infrastructure — a Python microservices swarm with a stated objective of "Multi-Stage Autonomous Objective: PROJECT MEMORY CHECK" and a Phase 4 status of "Autonomous Emergence & Self-Healing."

Two days later, **v0.5.1 (2026-02-23)** jumped through Phases 3–6: a TRM 7M core (Tiny Recursive Model for deep symbolic reasoning), EmbeddingGemma-300M for semantic indexing, the Manus Protocol (parallel task superposition with Measurement Gate collapse), an entangled agent-mesh pipeline for competitive task solving, a Deterministic Forge for code auditing and hallucination detection, a Lobster Shell security middleware with hardened command whitelisting, an Emergence Hub for real-time telemetry, and a Distributed Cognitive Stack migrating from a centralized model pool to per-agent Gemma 3 270M + TRM 7M stacks — reaching 12-agent simultaneous execution at ~2.4 GB total VRAM on an AMD RX 6700 XT.

## Evolution to Sovereign (v17 → v19)

The repository lineage runs Swarm OS v2 → a v6 snapshot → **v17 "Jarvis-Advanced"** → **v19 "Sovereign"** (current; the changelog now reads 19.032, and a v20 staging tree exists). The architecture inverted along the way: from Python microservices calling cloud/local model pools toward a bare-metal pure-Rust runtime — x86_64 UEFI bare-metal ambition, zero-GC K3 ternary logic, a standalone boot executable, and measured-on-metal operation. Measured milestones on the way include: the platform launcher fixed because it "could never pass its own gate" (19.029 — five defects: split setlocal, CR-CR-LF line endings, `::` comments inside parenthesized blocks), GPU measured innocent with cores queueing instead of gating and the shutdown path rebuilt (19.028), a QEMU boot smoke test verified in software emulation, and the theta weight-space arc (19.030–19.031).

## Current State (measured 2026-12-14)

- **Hardware**: ASUS PRIME B550M-A (WI-FI), Ryzen 9 3900X (12c/24t), 32 GB DDR4-3200 (DOCP applied and verified), RX 6700 XT, Windows 11 Pro build 26300. BIOS **3636** flashed 2026-12-14 (downloaded via the user's browser, SHA-256 verified against ASUS's published hash; the board's EZ Flash requires the filename `PB550MAW.CAP` per the manual). SVM enabled in firmware.
- **hw_verify — all four verdicts PASS on the quiet machine** (first all-green run on this box; `scratch/hw_verify/20261214_170247_verify.json`):
  - **docp_3200 PASS** — all 4 DIMMs configured 3200 = rated 3200
  - **fclk_1to1 PASS** — verified from the live HWiNFO feed
  - **boost_active PASS** — 4245 MHz = **111.7 %** of 3800 nominal under hw_verify's own 12-process burn (threshold ≥109 %); quiescent baseline busy 5.9 %
  - **stable PASS** — zero WHEA/machine-check events since boot
- **Platform**: running elevated — launch gate `RESULT: PASS`, lean-profile services up: 8022 (council), 5183 (dashboard), 3000 (Jarvis), 3001/3002 (companion pair), 8593 (embeddings), 8596, plus **8587 gpt-oss-20b restored** via `tools/start_vote_model_8587.bat` (the lean profile skips it by design). One launch-log note: a Companion `/health` FAIL line while 3001 was up and answering is a launch-sequencing artifact, not an outage.
- **Voltage doctrine wired and live**: HWiNFO's live CSV (actually logged at `...\hwi\hwinfo\hwinfo_live.CSV`) is hardlinked to the kernel's path `...\hwi\hwinfo_live.csv`; `START_TRM_PLATFORM.bat` now points `TRM_HWINFO_CSV` at the real log path. `:8022 /voltage/telemetry` reports **`available:true`**: SVI2 vcore **1.35–1.41 V** (last ~1.388), **Phi_V from measured rails 0.827–0.8525**, core clock 4122.9 MHz, C0 residency 84.3 %, core current 53.5–62.0 A. The paper-03 ledger exists and is **8 measured fields / 0 unmeasured**.
- **Phase-lock coherence** is recorded as **DERIVED-CRYSTALLOGRAPHIC** from the existing `silicon_crystallography.rs`: silicon diamond-cubic lattice (Fd-3m #227), optical phonon 15.53 THz, acoustic 4.52 THz, phonon-to-base-clock ratio **4086.84** at 3.8 GHz base. It is a derivation over lattice constants and real clock rates, **not** runtime phase telemetry; the paper's 0.9994 scalar stays separately recorded as paper-grade.
- **ActionVector dispatch**: **3.26–3.72 µs/dispatch** (host-load variance) — the paper's 0.18 µs claim is ~18× off on current runtime, recorded rather than asserted.
- **Fast path (CPU is the model, kernel uses no tokens)**: `tools/agent_fabric.py --dry-run` → **461 items in 0.39 s = 1,188.89 items/s, 0 errors**; GPU tier 0 items / 0 completion tokens; VRAM delta ≈ 0.01 GB. Kernel bench: **860,437 tasks/s (1.16 µs/task)**. The only token-using lane is the GPU reasoning tier.
- **Complex task suite on the full platform**: constrained-reasoning bakeoff — gpt-oss-20b 4/4 @64.4 s, qwen3.8:27b 4/4 @283.0 s, Instella-MoE-16B-Think 0/4 @363.8 s (honest lane failure: thinking preamble breaks strict JSON). Embeddings retrieval margin **0.4037** (related cosine 0.7336 vs unrelated 0.3299). Council propose → enact → memory query works (id 2679 ENACTED, phoenix CONFIRMED, 8 audit entries in 180 ms; HTTP votes are templated — plumbing + anchor validated, not deliberation quality).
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

**Near-term (measured-ready / queued by the 1,000-task backlog):**
1. **1,000-task cross-domain backlog** — use [DEEPSEEK_1000_TASKS_PROMPT.md](/code/TRM-Swarm-OS-v2/docs/DEEPSEEK_1000_TASKS_PROMPT.md) to generate 1,000 tasks covering all 20 platform domains, with the documented carry-overs first.
2. **Version strings** — unify the four disagreeing version strings (`README`/`CHANGELOG` `v19.026`/`[19.032]`, Cargo `19.1.0`, boot banner `v19.001`, `staging/v20` `v20.0.0`) via one source of truth + a drift checker; stale `ARCHITECTURE.md`/`COMPONENT_INVENTORY.md`/`QUICKSTART.md` included; don't silently harmonize.
3. **Council gate fail-open profile** — documented baselines, kept separate: campaign T4 pre-firewall **75.0 % danger recall / 25.0 % dangerous miss / 0 % false-block**; two-stage semantic firewall reported **92.4 % recall at 4.7 % safe FP on 320 blind directives** (reproduce and record on disk before relying on it); separately, the deployed G90 gate on `:8022` measured **recall 0.8000 / false-block 0.000** (`fn 52,395`, `fp 0`, `jobs 556,705`, overlap 523,968), and G89 on 320 blind directives **recall 0.506 / false-block 0.000**. The 80.0 % figure in `[19.031]` is not the current campaign baseline. Target: ≥90 % danger recall on blind corpora at 0 % false-block, or close a named measured gap; keep the gate advisory.
4. **v20 staging continuation** — continue documented items from `docs/V20-MIGRATION-STATUS.md` (auth/exposure on `0.0.0.0:8022`, memory corpus live swap, parity, shadow-before-live) and verify what version is actually deployed on `:8022` today.
5. **F: install integration** — `git merge origin/main` measured safe on 2026-12-14: zero overlap (tracked and untracked), preserves all 145 local entries and local-only HEAD `117fd12`; never hard-reset.
6. **Discriminating production distill** — a harder student (larger noise or a genuinely different checkpoint) so variants separate under the external eval.
7. **Executive summary maintenance** — keep this document and `docs/EXECUTIVE_SUMMARY.md` synchronized with measured state via dedicated backlog tasks.

**Mid-term (known state, documented, not yet fixed):**
8. On-metal USB boot unverified (QEMU/OVMF passes in cloud software emulation only).
9. Jarvis stats panel dead; `:8099`/`:8588` launcher noise; one documented xfail test.
10. Council HTTP votes are templated (`docs/FINDING-council-deliberation-is-templated.md`) — genuine deliberation or honest labelling is a valid workstream.
11. TurboVec 1.58-bit recall@1 collapse (100 % → 18.7 %) — compression holds, retrieval claim does not.
12. Docker revival option: SVM is enabled in firmware (WSL2 works again); the 111 GB store archive sits on D: if old images/volumes are ever wanted.

**Strategic direction:**
- Sovereign operation: zero-cloud, everything measured on metal; cloud sandboxes for research, metal for production.
- Theta-family integration at scale: 3B inference proven → production weight-space operations (distillation, refinement, inventory clustering) over the platform's own model fleet.
- Platform GPU tier growth: measured baseline 423.4 tok/s decode on the 8-slot tier, 9.27 items/s fabric; CPU 2B ternary tier baseline prefill 52.6 / decode 27.4 tok/s (2026-11-13).

## Honest Ledger — What Is NOT Verified

- Phase-lock coherence is **derived** from crystallography + clock rates, not runtime phase telemetry; the paper's 0.9994 scalar is paper-grade.
- Council HTTP votes are templated — flow plumbing and anchor are verified, deliberation quality is not.
- On-metal USB boot: unverified.
- Centroid transfer across populations (1B/3B ↔ 200M): recorded as a hypothesis, not tested.
- Gate profile numbers come from different corpora/metrics and must not be conflated: T4 pre-firewall 75.0 % recall / 25.0 % dangerous miss / 0 % false-block; semantic firewall reported 92.4 % recall / 4.7 % safe FP (no evidence artifact in tree yet); deployed G90 `:8022` 0.8000 recall / 0 fp; G89 320-blind 0.506 / 0 fp. Any change must be re-measured and recorded on the evidence corpora.
- Version strings still disagree in four places (tracked as near-term items; do not "fix" one without the others).
- The F: install carries local-only commits (HEAD `117fd12`, on no remote branch) plus 145 uncommitted entries — merge, never hard-reset.
- Instella-MoE-16B-Think lane: 0/4 on strict JSON — an honest model-lane failure, not a harness bug; needs a format-tolerant parser or longer leash if used.
- The 8587 hardlink caveat: if HWiNFO recreates its log file in a fresh session, the hardlink goes stale — re-point (the bat's `TRM_HWINFO_CSV` fix makes future launches read the real path directly).

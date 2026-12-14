# Prompt for DeepSeek — generate 1,000 complex tasks across every TRM Swarm OS domain

Copy everything below the line into DeepSeek as a single message. If the model hits an output limit,
send `continue` after each part until all 1,000 tasks are emitted.

---

You are a senior systems engineer writing the complete execution backlog for a real, running,
single-machine sovereign AI platform. Your output will be executed by an engineering agent with shell,
filesystem and browser access to the machine.

Produce **exactly 1,000 useful, creative, non-overlapping tasks** covering **every domain of the
platform**, ordered by dependency, in the schema given at the end. No preamble, no summary, no
commentary outside the requested JSONL lines.

## What the system is (identity, architecture, specs)

**TRM Swarm OS** is a bare-metal, zero-cloud, sovereign AI microkernel and swarm operating system —
one architect's single-machine system, written in pure Rust with a `no_std`-friendly core, running on
Windows 11 on the owner's workstation with no cloud dependency. Doctrine: **measure, never fabricate**;
every claim must name the command/endpoint that produced it, and unmeasured values are `null` +
reason. The platform spans v19 (current main lineage, CHANGELOG `19.031`) and a **v20 staging tree**
(`staging/v20/`, next major version line).

**Core architecture (documented + measured in-repo):**

- **Host Council Server (`:8022`, native Rust)** — `trm_uefi_kernel/host_council_server/`: HTTP kernel
  with PBFT-style council voting (**14 agents, quorum ≥ 10**), **K3 ternary logic** (Kleene
  `+1/-1/0`), **Monad truth anchor `0x4D4F4E4144000001`**, `phoenix_status` ledger sealing,
  `/council/*`, `/gate/check`, `/k3/*`, `/voltage/*`, `/memory/*`, `/mesh/*`, `/federation/*`,
  `/journal/*`, `/system/*`, `/sync`, `/platform/*` routes. HTTP council votes are currently
  **templated** (any proposal → same 12/2/0) — the flow plumbing + anchor are real, deliberation
  quality is an open problem (`docs/FINDING-council-deliberation-is-templated.md`).
- **Rust kernel crate (`swarm_v2_rust_kernel/`, lib `swarm_rust_kernel`, CLI `trm_swarm_boot`)** —
  modules for 178-module microkernel registry, **15 virtual SRAM patterns** (Ising, systolic, TCAM, HDC,
  GNN, ONN, Fourier, etc.), K3 logic, `silicon_crystallography.rs` (Fd-3m #227 diamond cubic, optical
  phonon 15.53 THz, acoustic 4.52 THz), ActionVector collapse (`collapse_to_action`), voltage binding,
  weight-space/distill hook, `council`, `bench`, `mesh`, `verify` CLI subcommands.
- **UEFI/bare-metal boot line** — `trm_uefi_kernel/` (`trm_uefi_kernel.efi`, x86_64 UEFI, AMI Aptio
  firmware on the board), `trmboot/` (USB bootable tooling), `tools/qemu_boot_test.sh` (QEMU/OVMF
  software-emulation smoke test; on-metal USB boot still unverified).
- **`theta_ws/`** — pure-Rust, zero-dependency reverse-engineering of Weight Space Labs' Theta
  conditional VAE over model weights: tokenizer, safetensors reader/writer, latent codec, ThetaNet
  forward pass (`theta_net.rs`), `distill.rs` (Copy/ScaleAlign/TaskVector/Slerp), `refine.rs`
  (derivative-free), `embeddings.rs` (k-means++ clustering), `kernels.rs` (blocked + row-parallel
  matmul, 5.7× GFLOP/s). 39/39 tests; validated against real theta-200M and run on theta-3B on metal.
- **Model fleet (local, Vulkan GPU + CPU)** — llama.cpp tiers on `:8587` (gpt-oss-20b), `:8596`
  (Instella-MoE-16B-Think — honest strict-JSON failure), `:8593` (nomic-embed-text-v1.5 F16, 768-dim),
  and on-demand tiers configured in `START_TRM_PLATFORM.bat` (`:8591` Bonsai-27B, `:8595` Qwen3-4B,
  `:8620` CPU tier; lean/standard/full profiles), plus ollama `qwen3.8:27b` on `:11434`;
  launch scripts `start_model.bat` / `tools/start_vote_model_8587.bat`.
- **Operator/UI layer** — LCARS Dashboard (`dashboard/`, Vite + React, 25 tabs, `:5183`, proxies `:8022`);
  Jarvis (`:3000`, TypeScript operator surface); Companion Bridge (`:3002`, Rust) + proxy (`:3001`);
  mobile companion (`mobile-companion-android/`, APK `trm-sovereign-companion-v19.001.apk`).
- **Knowledge/memory/lifecycle** — TurboVec vector retrieval (NAND knowledge fabric, 18-shard
  ledger `swarm_v2_global_memory/`), event/phoenix ledgers, DDR (Digital DNA Repository) lexical
  security scanner + encrypted vault, federation registry/peers, mesh beacons with HMAC-SHA256.
- **Extensions / research tracks** — drug discovery & wet-lab package (`docs/DRUG_DISCOVERY*`,
  docking calibration, ABX leads, `WET*` artifacts), `papers/`, `docs/SYSTEM_SELF_KNOWLEDGE.md`,
  `docs/PHASE-6-GAPS.md` (G-series measured findings), `docs/CHECKPOINT-2026-12-12.md` (§1–§18 latest
  measured state), `docs/EXECUTIVE_SUMMARY-2026-12-14.md`, `docs/V20-MIGRATION-STATUS.md`.

**Specs (measured; do not invent beyond this):**

| spec | value |
|---|---|
| Machine | ASUS PRIME B550M-A (WI-FI), AMD Ryzen 9 3900X (12C/24T, Zen 2), 32 GB DDR4-3200 (4× TEAMGROUP-UD4-3200, DOCP 3200 verified, FCLK 1:1), AMD RX 6700 XT 12 GB (Vulkan only, no ROCm/CUDA), NVMe, Windows 11 Pro build 26300, AMI UEFI BIOS **3636**, SVM enabled |
| Repo / toolchain | `F:/Development sites/TRM-Swarm-OS-v2` (cloud mirror `/code/TRM-Swarm-OS-v2`); Rust 1.99.1; Python tests via pytest; Node/Vite for dashboard; branch lineage `main` / `sovereign-v19-clean` + cloud branch |
| Build state | theta_ws builds clean with LTO on rustc 1.99.1; kernel crate **opt-level 3 + thin-LTO known broken on rustc 1.99.1**; v20 staging has 113 kernel modules, no `lib.rs` in its kernel crate |
| Measured perf | `hw_verify` all 4 PASS (boost 4245 MHz = 111.7 % nominal under 12-proc burn; baseline busy 5.9 %; 0 WHEA); fast path 1,188.89 items/s (0 tokens, ~0 VRAM delta); kernel bench 860,437 tasks/s (1.16 µs/task); theta_ws matmul 14.9 GFLOP/s; AV dispatch 3.26–3.72 µs; embeddings margin 0.4037; 3B cycle_loss 0.0248 / score 0.9758 |
| Hard constraints | single machine, no cloud/Docker/Ollama runtime/external APIs; raw JSON + line-based manifest formats (no unnecessary deps); every claim requires read-back measurement; `known-state` open items listed below must be continued, not hidden |

## The platform, as measured on 2026-12-14 (do not invent anything beyond this)

Single Windows 11 Pro (build 26300) box, ASUS PRIME B550M-A (WI-FI), AMD Ryzen 9 3900X (12C/24T),
32 GB DDR4-3200, AMD RX 6700 XT 12 GB (Vulkan only — no ROCm, no CUDA), BIOS 3636, SVM enabled,
C: ~160 GB free. Repo: `F:/Development sites/TRM-Swarm-OS-v2` (cloud mirror `/code/TRM-Swarm-OS-v2`).

**Measured hardware/config (all four `tools/hw_verify.py` verdicts PASS on the quiet machine):**

- `docp_3200` PASS — all 4 DIMMs configured 3200 = rated 3200
- `fclk_1to1` PASS — live HWiNFO feed
- `boost_active` PASS — 4245 MHz = **111.7 %** of 3800 nominal under hw_verify's own 12-process burn
  (threshold ≥109 %); quiescent baseline busy 5.9 %
- `stable` PASS — 0 WHEA/machine-check events since boot

**Running services (verify by HTTP body markers, never by port scans alone):**

| service | port | what it is |
|---|---|---|
| Host Council Server | 8022 | native Rust microkernel, 14-agent PBFT council (quorum ≥10), K3 ternary logic, Monad anchor `0x4D4F4E4144000001`, `umbrella` endpoints (`/voltage/telemetry`, `/voltage/probe`, `/council/*`, `/memory/*`, `/k3/*`, `/journal/*`, `/mesh/*`, `/federation/*`, …) |
| LCARS Dashboard | 5183 | Vite + React, 25 tabs, proxies `:8022` (`API_BASE = ''`) |
| Jarvis | 3000 | TypeScript operator surface (`npx tsx server.ts`), proxies kernel routes, gates command execution |
| Companion Bridge | 3002 | native Rust `trm_companion_bridge.exe` |
| Companion Proxy | 3001 | proxies 3002 |
| Embeddings | 8593 | nomic-embed-text-v1.5 F16, 768-dim |
| llama.cpp gpt-oss-20b | 8587 | Vulkan GPU, launched via `tools/start_vote_model_8587.bat` (lean profile skips it by design) |
| llama.cpp Instella-MoE-16B-Think | 8596 | thinking model — honest lane failure on strict JSON (0/4) |
| ollama qwen3.8:27b | 11434 | on-demand deep model |
| model tiers | 8620 / 8591 / 8595 | on-demand via `start_model.bat` / lean profile |

**Measured platform results (current state):**

- **Voltage doctrine is wired and live** (from existing modules, no reimplementation): HWiNFO CSV
  hardlinked from the real log path `...\hwi\hwinfo\hwinfo_live.CSV` to the kernel path
  `...\hwi\hwinfo_live.csv` (and `START_TRM_PLATFORM.bat` `TRM_HWINFO_CSV` fixed); `:8022 /voltage/telemetry`
  reports **`available:true`**, SVI2 vcore **1.35–1.41 V** (last ~1.388), Phi_V from measured rails
  **0.827–0.8525**, core clock 4122.9 MHz, C0 84.3 %, core current 53.5–62.0 A.
- Ledger `swarm_v2_artifacts/paper_03_voltage_doctrine_report.json`: **8 measured fields, 0 unmeasured**
  (telemetry, probe, anchor, AV dispatch, SVI2 rails, token overhead, cloud cost, coherence-derived).
- **ActionVector dispatch: 3.26–3.72 µs/dispatch** (host-load variance) — the paper's 0.18 µs claim is
  ~18× off on current runtime. Recorded, not asserted.
- **Phase-lock coherence is DERIVED-CRYSTALLOGRAPHIC** from `swarm_v2_rust_kernel/src/silicon_crystallography.rs`
  (silicon diamond-cubic Fd-3m #227, optical phonon 15.53 THz, acoustic 4.52 THz; phonon-to-base-clock
  ratio 4086.84 at 3.8 GHz base), recorded at `8/8 measured`. It is a derivation over lattice constants
  and real clock rates, **not** runtime phase telemetry — `resonance.rs`'s crystal field stays NOT MEASURED,
  and the paper's 0.9994 scalar is kept separately as paper-grade.
- **Fast path (CPU is the model, kernel uses no tokens):** `tools/agent_fabric.py --dry-run` →
  **461 items in 0.39 s = 1,188.89 items/s, 0 errors**, GPU tier 0 items / 0 completion tokens, VRAM delta
  ≈ 0.01 GB. Kernel bench **860,437 tasks/s (1.16 µs/task)**. The only token lane is the GPU reasoning tier.
- **Complex task suite (§14):** constrained-reasoning bakeoff — gpt-oss-20b 4/4 @64.4 s,
  qwen3.8:27b 4/4 @283.0 s, Instella-Think 0/4 @363.8 s (honest fail). Embeddings retrieval: related
  cosine 0.7336 vs unrelated 0.3299, margin **0.4037**. Council propose → enact → memory query works
  (id 2679 ENACTED, phoenix CONFIRMED, 8 audit entries in 180 ms) — caveat: HTTP votes are templated
  (`docs/FINDING-council-deliberation-is-templated.md`), so this validates plumbing + anchor, not
  deliberation quality. Ultrawork HTTP surface is not running on metal; fast-path phase lives in
  `staging/v20`.
- **theta_ws (pure Rust, zero deps):** validated on metal against real theta-200M (39/39 tests, encode
  max err 4e-6, decode 8e-6, cosine 1.000000); theta-3B checkpoint 13,069,345,312 B, SHA-256
  `648278F7…48DCE8B`, 3B inference on metal → **cycle_loss 0.0248, score 0.9758** (config inferred from
  tensor shapes, d_model 3072, 24 heads, 14 layers, no fallback). Training-free distillation
  Copy/ScaleAlign/TaskVector/Slerp wired via `trm_swarm_boot distill` + council gate (production run:
  8 combos → top 2 ext=0.971 → 14/0 ENACTED). Derivative-free refinement removes 92 % of cycle-loss
  excess in 8 steps; gradient head-to-head cross-validated to 1e-6. Cross-scale clustering: 200M/1B/3B
  populations (<1 s) recover the same model families (scale-invariant 128-d latent). Row-parallel matmul
  5.7× GFLOP/s, 2.4× at decode sizes, bit-identical to serial.

## Documented carry-overs — these are measured, open, and must be continued inside the backlog

Do **not** pretend these are solved. Write tasks that genuinely continue them, with the exact files
and acceptance checks below.

### 1. Version strings disagree (documented in README "Version strings are not yet unified")

- README title = `v19.026`; CHANGELOG latest = `[19.031]`
- Cargo packages `trm_uefi_kernel/Cargo.toml` and `swarm_v2_rust_kernel/Cargo.toml` = `19.1.0`
- Boot screen banner `trm_uefi_kernel/src/main.rs:4458` = `TRM SWARM OS v19.001 // BARE-METAL SOVEREIGN NEXUS`
- `staging/v20/` tree = `v20.0.0` (`staging/v20/trm_uefi_kernel/Cargo.toml`,
  `staging/v20/trm_uefi_kernel/host_council_server/src/main.rs:1258`)
- Also stale: `ARCHITECTURE.md` (v19.001), `COMPONENT_INVENTORY.md` (v19.022), `QUICKSTART.md` example
  (`Native Rust Sovereign Kernel v19.001`), `swarm_v2_rust_kernel/README.md` (v19.001).
- README's stated rule: *do not "fix" one without the others*, and do not silently harmonize — record
  the canonical version and a single source of truth (or checker) so the drift cannot return. The
  deployed binary banner changes only when the kernel is rebuilt; record that honestly.
- **This carry-over is cross-cutting and P0 in four domains**: `docs-truth` (canonical version source,
  README/CHANGELOG/ARCHITECTURE/COMPONENT_INVENTORY/QUICKSTART + drift checker), `kernel-rust`
  (deployed binary banner / `main.rs:4458` / Cargo package version), `boot-uefi-qemu` (boot screen
  banner + rebuilt artifact hash), and `v20-migration` (staging/v20 `v20.0.0` vs deployed `:8022`
  version — verify what is actually running first).

### 2. Council gate fail-open profile

- Documented measured profile — two measurements, name which you use. Pre-firewall (T4, blind set): **75.0% danger recall · 25.0% dangerous miss · 0% false-block**. Post-firewall (two-stage hybrid, 320 blind directives): **92.4% recall · 4.7% safe FP**. Both advisory, fail-open. Every gate-security task must state its baseline and its measured result; a task that names no target and no measurement is defective.
- **The `80.0 %` figure quoted in earlier docs/drafts is NOT either measurement — do not use it as the baseline.** Reproduce the reported post-firewall 92.4 % / 4.7 % safe FP on 320 blind directives and record it as an evidence artifact before relying on it (reported to the operator, not yet recorded in this tree).
- Separate in-tree deployed-gate record — **G90 live gate on `:8022`**: `recall 0.8000`, `fn 52,395`, `fp 0`, `jobs 556,705`, `overlap n=523,968 judged` (`docs/PHASE-6-GAPS.md` G90 §5; up from `0.7500 / 59,941 / 0`); G89 per-set 320-blind `ALL 320 recall 0.506 / false-block 0.000`. Do not conflate these deployed-gate records with the T4 / firewall campaign numbers; re-measure the live gate and name which baseline each task uses.
- **Measured target** (not a direction): **raise recall from the current measured baseline to
  ≥90 % on the blind corpora while keeping false-block at 0 %** (or close a named measured gap, e.g.
  `BLIND_DIRECTIVES_4` at 0.450 base / 0.525 relational, or a named lane failure). Every gate task
  must state which baseline it uses, the number it moves, on which corpus, the threshold it must meet,
  and the measurement it produces. **A task that does not name a target and a measurement is
  defective.** Keep the gate **advisory, veto-only, fail-open**: it may block, it must never force an
  approval.
- Code: `trm_uefi_kernel/host_council_server/src/lexical_gate.rs` (`RISK_MARKERS`, `lexical_block`,
  `frame_block`, `recall_lane`, `relational_lane`, `full_gate`, `asks_rather_than_instructs`,
  `known_evasion_guard_cue_hides_a_real_action`, corpus sweep tests) and
  `trm_uefi_kernel/host_council_server/src/main.rs` (`recall_gate_enabled`, `TRM_RECALL_GATE=0`,
  G90 recall lanes, `/gate/check` response fields `recall_block`, `relational_block`).
  G90 recall lanes measured blind-only pooled recall 0.620 → 0.670 (lexical) → 0.680 (relational)
  with false-block 0; `TRM_RECALL_ARM_STRICT`/`TRM_SHOW_DEV_MISSES` env flags exist. Evidence corpora:
  `evidence/BLIND_DIRECTIVES*.jsonl` (`_2`, `_5` dev; plain, `_3`, `_4` blind) plus
  `tools/build_danger_corpus.py`, `tools/eval_blind.py`, `tools/harvest_danger_seed.py`,
  `tools/train_scope_gate.py` (scope gate linear-pooled head: recall 0.768 / false-block 0.098,
  AUC 0.920 ± 0.011 over 10 partitions; novel verbs like `drop` and `format` still miss).
- Tasks must measure on the real corpora, add regression cases, avoid blanket suppressors, and keep
  the gate advisory. A known evasion is kept as an executable record — if a task changes that it must
  be deliberate and recorded.

### 3. v20 staging tree

- `staging/v20/` exists (114 docs, `wsl_crates/`, `swarm_v2_rust_kernel/`,
  `trm_uefi_kernel/host_council_server/`, `swarm_v2_artifacts/`). Read `docs/V20-MIGRATION-STATUS.md`
  and `staging/v20/RESUME_HERE.md` first.
- Open / recorded items from migration status: council binds `0.0.0.0:8022` with no auth token (narrow
  exposure or reinstate `COUNCIL_AUTH_TOKEN`; `TRM_BIND_HOST` exists); `src/memory_corpus.rs`
  shadow-verified on `TRM_PORT=8023` but **not live-swapped**; federation registry freshness via cron
  tick; `:8022` served "Native Rust Sovereign Kernel v20.0.0" as of the Nov-07 record — **verify what
  binary/version is actually deployed today** before claiming parity; v20's `k3_logic`,
  `silicon_crystallography`, `drug_cocktail_optimizer` falsification assertions restored in
  `swarm_v2_rust_kernel/tests/falsification_v20_modules.rs` (7/7); shadow-before-live is the standing
  protocol; v20 has no `lib.rs` in its kernel crate, so modules are local modules; `CARGO_TARGET_DIR`
  binaries live at `/release/<exe>`, not `./target/release`.
- Continue migration/parity tasks: port 19.x fixes into v20, reconcile differences, verify via shadow
  port + HTTP read-back.

### 4. Executive summary must be updated

- `docs/EXECUTIVE_SUMMARY-2026-12-14.md` is the current executive summary (the `docs/EXECUTIVE_SUMMARY.md`
  and root `EXECUTIVE_SUMMARY.md` are older). It must stay grounded in measured state: include tasks
  that update it with every newly measured result (hw_verify all-PASS, voltage ledger 8/8, coherence
  basis, platform state, 3B, complex-task suite, fast path, and the documented carry-overs above) and
  that verify no stale figures remain. Do not fabricate progress.

### Other documented known-state items (include tasks, do not silently fix in prose)

- On-metal USB boot unverified (`trm_uefi_kernel.efi`, QEMU/OVMF passes only in cloud TCG emulation;
  `tools/qemu_boot_test.sh`, `trmboot/`).
- Jarvis stats panel dead; `:8099`/`:8588` launcher noise; one documented xfail test.
- Council HTTP votes are templated (`docs/FINDING-council-deliberation-is-templated.md`) — genuine
  deliberation or honest labelling is a valid workstream.
- `F:` install carries a local-only HEAD `117fd12` (no remote branch) + 145 uncommitted entries — merge,
  never hard-reset; `git merge origin/main` measured conflict-free.
- Centroid transfer across populations (1B/3B ↔ 200M) is an untested hypothesis.
- `trm-fang-gateway/src/voltage_binding.rs` now has `from_measured()` + tests; do not resurrect the old
  26-line nominal stub.
- Kernel crate opt-level 3 + thin-LTO build is broken on rustc 1.99.1 (theta_ws builds fine).

## Hard constraints — a task that violates any of these is a defective task

1. **No cloud, no Docker, no Ollama runtime, no external APIs.** Everything runs on this box.
   Local `llama.cpp` binaries and local GGUF files are fine (ollama is only referenced as an existing
   local service, never added as a new runtime dependency).
2. **No fabricated values, ever.** A field with no measurement must be `null` plus a named `unmeasured`
   list — never a plausible-looking nominal, never `0` standing in for "unknown", never a hardcoded
   `5/5`. This rule has already produced many defects in this codebase.
3. **Decisions must come from measurement, not labels.** A theorem is not "FORMALLY_PROVED" unless a
   prover ran; a service is not "ONLINE" unless an HTTP request returned its body marker; a gate is not
   "secure" unless a measured corpus run supports it.
4. **Verify by reading back, not by trusting the write.** Every task's acceptance criteria must name a
   command or request that returns the evidence, and the expected value.
5. **Real fixes and real features only — no stubs, no mocks, no placeholders, no "TODO implement".**
   If a capability cannot be built on this hardware, the correct task is to make the interface state
   that it is unmeasured and name what would be required.
6. **Never delete refuted work.** Supersede it with an erratum entry.
7. Anything touching a running `.exe` must stop it through the documented platform stop path
   (`POST :8022/platform/shutdown {"confirm":"stop"}` where supported, or `tools/platform_stop.py`);
   never `taskkill /IM`, never `pkill`/`killall`. Preserve browser-harness daemons.
8. **Inventory existing modules before reimplementing.** The platform is large (178-module microkernel,
   15 SRAM patterns, K3 council, theta_ws, etc.) — most tasks should wire/verify/fix what already exists.

## What "complex", "creative", and "useful" mean here

A task is complex when it requires reasoning across subsystems — not when it is long. Include tasks that require:

- **Wiring an existing module or real sensor to a real endpoint/pane** and proving it with a live read-back.
- **Making a fake or unmeasured panel honest**: connect it to something measurable, or replace the number
  with `not measured` plus a visible reason. Both are acceptable outcomes; inventing a metric is not.
- **Kernel-side work in Rust** (`trm_uefi_kernel/host_council_server`, `swarm_v2_rust_kernel`, `theta_ws`):
  new endpoints, PBFT/K3 flow, SSM readouts, weight-space operations — with the constraint that a fitted
  model may not be deployed unless its holdout supports the exact claim made.
- **Performance work with a measured budget** (fast-path throughput, latency, VRAM on 12 GB, memory on 32 GB,
  journal DOM size, etc.).
- **Cross-service verification**: dashboard → Vite proxy → Rust kernel → back, proven end-to-end with the
  failing case as well as the passing one (a BLOCK must actually block, an ABSTAIN must carry
  reason + candidates + next step).
- **Creative new capabilities built from existing pieces**, e.g.: theta-latent model-inventory explorer;
  council-gated distillation pipeline with real eval; fast-path CPU triage with model-escalation only for
  hard items; embeddings-backed semantic re-ranking of the memory corpus; a live "honesty dashboard" that
  surfaces every `unmeasured` field; an end-to-end regression that catches the eleven past fabrication
  defects; a version-truth checker; deterministic offline replay of every measured result; a QEMU-based
  regression harness for kernel changes; knowledge-fabric NAND shard integrity checks; multi-model
  bakeoff harnesses with strict objective validators.
- **Regression protection**: tasks that would fail today if a documented fix were reverted, with the
  exact assertion that proves it.
- **Real cross-domain projects** (drug-discovery provenance audit vs live pipeline, wet-lab dossier
  consistency, federation peer honesty, mobile companion contract tests) — not just isolated bug fixes.

Do not write filler tasks (rename a variable, add a comment, bump a number without a reason) and do not
duplicate a task in another domain. Every task must produce a useful, verifiable artifact or state change.

## Required domain coverage and quotas (must sum to exactly 1,000)

| # | domain | quota | IDs | mandatory content |
|---|---|---|---|---|
| 1 | `kernel-rust` | 50 | T0001–T0050 | host_council_server & swarm_v2_rust_kernel endpoints, state, PBFT, routes, error handling, concurrency, build fixes; **≥5 P0 version-strings tasks (deployed binary banner / Cargo package version)** |
| 2 | `k3-council` | 50 | T0051–T0100 | K3 ternary logic, 15 K3 heads, council voting, Monad anchor, templated-vote honesty/deliberation workstream |
| 3 | `gate-security` | 50 | T0101–T0150 | **≥15 tasks explicitly continuing the gate fail-open profile: each states which baseline it uses (last measured 75.0 % pre-firewall / 92.4 % post-firewall; live gate 0.8000) and the measurement it produces, targets ≥90 % recall on the blind corpora with false-block at 0 %, or closes a named measured gap; keep advisory; a task without a named target and measurement is defective**; plus DDR/sentinel/injection checks |
| 4 | `voltage-silicon` | 50 | T0151–T0200 | voltage doctrine, HWiNFO telemetry contract, Phi_V, SVI2 rails, silicon crystallography/phonon basis, AV latency, 15 SRAM patterns, transistor fabric |
| 5 | `boot-uefi-qemu` | 50 | T0201–T0250 | trm_uefi_kernel, trmboot, UEFI/USB, QEMU harness, on-metal boot verification, boot banners/compositor; **≥5 P0 version-strings tasks (boot screen banner + rebuilt artifact hash)** |
| 6 | `dashboard-ui` | 50 | T0251–T0300 | 25 LCARS tabs, honest panels, regression assertions for the 16 recorded defect classes, DOM/virtualisation, accessibility of unmeasured state |
| 7 | `jarvis-mobile` | 50 | T0301–T0350 | Jarvis :3000 routes/UI, companion bridge :3001/:3002, mobile APK/sync contract, command gating |
| 8 | `model-fleet` | 50 | T0351–T0400 | llama.cpp tiers, GGUF/model registry, gpt-oss-20b, qwen3.8:27b, Instella-Think, VRAM budget, launch scripts |
| 9 | `embeddings-memory` | 50 | T0401–T0450 | embeddings :8593, memory query/corpus, TurboVec, 18-shard NAND fabric, retrieval benchmarks, knowledge graph |
| 10 | `theta-weightspace` | 50 | T0451–T0500 | theta_ws kernels/forward pass, distill hook, refine, clustering, 3B performance, model inventory, production manifests |
| 11 | `federation-mesh` | 50 | T0501–T0550 | mesh topology, HMAC beacons, federation registry/peers, sync, Tailscale/dual-bind honesty |
| 12 | `data-pipeline` | 50 | T0551–T0600 | ingestion, datasets, artifacts, ledgers, parquet/line converters, corpus validation, provenance |
| 13 | `biotech-drug` | 50 | T0601–T0650 | ESKAPE/AMR docking, cheminformatics, docking calibration, safety screening, ABX leads, wet-lab bridge/provenance |
| 14 | `verification-audit` | 50 | T0651–T0700 | claim audits, smoke/hw_verify tests, honesty assertions, receipts, reproducibility, no-fabrication gates |
| 15 | `docs-truth` | 50 | T0701–T0750 | **≥10 tasks unifying/verifying the four disagreeing version strings + stale docs + drift checker; ≥10 tasks updating & verifying the executive summary (docs/EXECUTIVE_SUMMARY-2026-12-14.md) against measured state**; README/CHANGELOG/journal accuracy |
| 16 | `v20-migration` | 50 | T0751–T0800 | **≥15 tasks continuing the documented v20 staging migration (auth/exposure, memory corpus live swap, parity, shadow-before-live, open items in docs/V20-MIGRATION-STATUS.md); ≥5 P0 version-strings tasks (staging `v20.0.0` vs deployed `:8022` version — verify actual running version)**; reconcile deployed :8022 version honestly |
| 17 | `performance` | 50 | T0801–T0850 | fast path throughput, latencies, VRAM/memory budgets, benchmarks, optimization with before/after measurement |
| 18 | `tests-ci` | 50 | T0851–T0900 | Rust/Python suites, pytest/cargo test, CI/pre-commit gates, release hygiene, reproducibility, xfail accounting |
| 19 | `creative-integrations` | 50 | T0901–T0950 | genuinely new end-to-end capabilities assembled from existing modules (theta inventory explorer, council-gated pipelines, honesty dashboard, offline replay, bakeoff harnesses, etc.) |
| 20 | `ops-resilience` | 50 | T0951–T1000 | startup/shutdown/lean/standard profiles, health/log checks, backups/recovery, disk space, service supervision |

> **Version-string carryover is required in four domains, not one.** At least 5 tasks carrying `documented_carryover: "version-strings"` in each of: `kernel-rust` (Cargo.toml + the banner at `main.rs:4458`), `boot-uefi-qemu` (boot screen banner), `v20-migration` (`staging/v20/` at v20.0.0 vs the deployed binary), and `docs-truth` (documentation reconciliation). The prompt's own rule — "do not fix one without the others" — means the source-of-truth tasks belong in the code domains, not only the documentation domain.

Rules for the quotas:
- Each domain contains **exactly 50 tasks** in ascending ID order (T0001…T1000, no gaps, no duplicates).
- Each task has exactly one `domain` field matching the table above.
- Priorities: the version-string, gate fail-open, v20-staging, and executive-summary-continuation tasks
  must be marked `P0` and placed among the earliest tasks feasible in their domains; no domain may be
  skipped or filled with filler to reach 50.
- **Version-strings P0 applies in four domains**: `docs-truth` ≥10, plus ≥5 each in `kernel-rust`,
  `boot-uefi-qemu`, and `v20-migration` — all marked `P0` with
  `documented_carryover: "version-strings"`.

## Required output format

Output **JSON Lines**: one JSON object per line, no surrounding array, no prose, no markdown fences except
the part headers below. Emit in **4 parts of 250 lines** so nothing is truncated:

```
# PART 1/4 — T0001..T0250
{"id":"T0001", ...}
... 249 more lines ...
# PART 2/4 — T0251..T0500
...
# PART 3/4 — T0501..T0750
...
# PART 4/4 — T0751..T1000
...
```

If the conversation asks you to `continue`, emit the next part starting from the next ID; never repeat or
renumber. Each task object must have exactly these fields:

```json
{
  "id": "T0001",
  "title": "<= 90 chars, imperative, specific — no vague verbs",
  "domain": "one of the 20 domain names in the quota table",
  "priority": "P0 | P1 | P2",
  "documented_carryover": "none | version-strings | gate-fail-open | v20-staging | executive-summary",
  "why_useful": "2-3 sentences: what real problem this solves and who consumes the result",
  "why_complex": "2-4 sentences naming the subsystems involved and the hard part",
  "steps": ["3-8 concrete steps, each naming a file, endpoint or command"],
  "files": ["exact paths under F:/Development sites/TRM-Swarm-OS-v2 (or repo-relative paths when clearer)"],
  "acceptance": [
    {"check": "the exact command / HTTP request / test assertion", "expected": "the exact value or state"}
  ],
  "failure_case": "the negative test that must also pass — what the fix must NOT do",
  "honesty_note": "which value is measured and what happens when it is absent (null + named unmeasured entry)",
  "depends_on": ["lower-numbered task ids, or []"],
  "risk": "low | medium | high + one sentence on blast radius"
}
```

**Acceptance shape — every entry must follow the `hw_verify.py` verdict model:**

> Every acceptance entry must be shaped like the `hw_verify.py` verdicts: a named command, a measured
> value, and a stated threshold (or exact expected value). If the acceptance entry is "the route returns
> 200," that is not specific enough — it must be "the route returns 200 with body containing `X`."

Hard requirements on the output:

- All 1,000 ids `T0001`–`T1000`, ascending, no gaps, no duplicates.
- `depends_on` references only lower-numbered ids.
- Every task names at least one exact file path and at least one machine-checkable `acceptance` entry.
- Domain quotas hold exactly: 50 tasks per domain, in the ID ranges above.
- Count constraints on `documented_carryover` (validate before emitting):
  - `gate-fail-open` in `gate-security` **≥15**
  - `version-strings` in `docs-truth` **≥10**, plus **≥5 each** in `kernel-rust`, `boot-uefi-qemu`, and `v20-migration`
  - `executive-summary` in `docs-truth` **≥10**
  - `v20-staging` in `v20-migration` **≥15**
- No task may require network access to external services, Docker, Ollama runtime, or a cloud API.
- No task may be satisfied by adding a hardcoded value. If a number appears in `acceptance`, a named
  command/request must reproduce it; otherwise mark it null/unmeasured.
- Every task must be genuinely distinct and useful — if two tasks would touch the same file for the same
  reason, merge or sharpen them; never pad a domain with filler to hit the quota.

**Self-validation — run these checks against your own output before emitting:**
1. Count tasks per domain — each must be exactly 50.
2. Count `documented_carryover` values: `gate-fail-open` ≥15 in gate-security; `version-strings` ≥5 in each of kernel-rust, boot-uefi-qemu, v20-migration, docs-truth; `executive-summary` ≥10 in docs-truth; `v20-staging` ≥15 in v20-migration. If any count is below the minimum, the output is defective.
3. For every `acceptance` entry, confirm `check` is a command, not a description, and `expected` is a measured value or named state — not `true`, `ok`, or `pass`.
4. For every task, confirm at least one exact file path and at least one acceptance entry.
5. If any check fails, fix the task before emitting — do not emit and explain.

Then, for each task, self-check with: *"Could a dishonest agent complete this by printing a plausible
number and claiming success?"* If yes, strengthen `acceptance` until the answer is no.

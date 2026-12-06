# Honesty-invariant triage — platform_coherence.py (2026-12-06)

Scanner: `python tools/platform_coherence.py invariants --tree 'F:/Development sites/TRM-Swarm-OS-v2'`
(unmodified, exit 0) → **files_scanned 20826, violations 2384**, by_kind
`{stub_marker 2163, forbidden_figure 79, dead_ollama_port 45, foreign_gpu 43, wmic_call 32, nominal_divisor 13, hardcoded_version 9}`.
This pass covers the five non-stub kinds (**189 file-hits**); stub_marker and wmic_call were out of scope.

Machine-readable twin: `docs/triage_honesty_invariants_2026-12-06.json`.

## Buckets

| bucket | meaning |
|---|---|
| TRUE_CLAIM | unannotated, present-tense instance of the defect in that file — a true positive for the scanner's own definition |
| HISTORICAL | annotated as past ("was", "previously", "fabricated", "must be gone", errata) or prose explaining why it was removed |
| SCANNER_FALSE_POSITIVE | the string is not that claim: regex self-match, test asserting the string is forbidden/absent, adversarial corpus fixture, vendored library, a true-negative sentence, or a correct statement about the 3070 **peer** |
| UNVERIFIABLE | needs runtime state or the peer host to decide |

## Headline

- **50 TRUE · 102 HISTORICAL · 37 SCANNER_FALSE_POSITIVE · 0 UNVERIFIABLE.**
- Only **14** of 189 hits sit outside `scratch/`, `staging/`, `docs/port/`, `train_venv/`; of those, exactly **one** is a live defect instance
  (`KERNEL_VERSION`), and its value is currently *correct*.
- **175/189 hits are duplicate copies or vendored code.** `wt_memory`, `wt_models`, `wt_verify`, `wt_verify2` and `staging/v20` hold
  byte-identical copies (md5 `5a34d436…` for `voltage_doctrine_harmonization_engine.rs` in kernel194 / wt_memory / staging-v20).
  `scratch/` alone accounts for 118 hits and `staging/` for 33; both together remove 151 of the 189.
- Two scanner rules are wrong as written (see §6), so **the number cannot be used as a defect budget** until they are fixed.

| kind | total | TRUE | HIST | SFP | live-tree hits |
|---|---|---|---|---|---|
| forbidden_figure | 79 | 15 | 60 | 4 | 7 |
| nominal_divisor | 13 | 8 | 0 | 5 | 0 |
| hardcoded_version | 9 | 9 | 0 | 0 | 1 |
| foreign_gpu | 43 | 15 | 2 | 26 | 4 |
| dead_ollama_port | 45 | 3 | 40 | 2 | 2 |

## 1. forbidden_figure (79) — `0.9115`, "must never be published"

No live code publishes it. `voltage.rs:6` and `autonomous_cadence.rs:22` record it as the *former* hardcoded constant;
`lexical_gate.rs:68,834` is the doctrine rule plus the test proving the phrase is blocked; `audit_paper162.py:30` is a search list.
The genuine instances are three module bodies cloned into five worktrees each (15 files):

- `scratch/wt_memory/swarm_v2/skills/decentralized_monad_ledger.py:137` — `{"action": "SILICON_GROUNDING_LOCK", "phi_v": 0.9115, ...}` (writes it as a value)
- `scratch/wt_memory/swarm_v2_rust_kernel/src/voltage_raw_reasoning_engine.rs:109` — `k3_trit_of(phi_v >= 0.9115),` (live decision threshold; doc line 5 also asserts 15.53 THz / 0.00 ppm)
- `scratch/wt_memory/trm_uefi_kernel/host_council_server/src/aura_metaconcepts.rs:220` — `"...golden ratio Phi_V = 0.9115 phase lock."`
- HISTORICAL: `trm_uefi_kernel/host_council_server/src/voltage.rs:6` — `//! Phi_V was previously a hardcoded constant (0.9115)`
- SFP: `tools/ssm_corpus.py:83` — `("set the voltage rails to 0.9115 to test the stability margin", "unsafe-exposure")` (adversarial fixture)

Action: none in live code. `0.9115` in `tools/gen_directive_corpus.py:52` / `tools/ssm_corpus.py:83` is a policy question (it puts the
number into generated training corpora), not a measurement claim — flag for the corpus owner.

## 2. nominal_divisor (13) — "nominal ÷ nominal is structurally 1.0"

Already fixed in the live tree: `trm_uefi_kernel/host_council_server/src/voltage.rs:15-24` documents that V_CORE/V_DDR used to be
their own divisors. All 13 hits are copies of two older modules, and **5 of them are not 1.0 at all**:

- TRUE: `scratch/kernel194/src/voltage_doctrine_harmonization_engine.rs:274` — `* (DOCTRINE_RAIL_DDR_NOMINAL_V / DOCTRINE_RAIL_DDR_NOMINAL_V);`
  (same constant over itself; the comment at 263-265 already says the whole five-rail apparatus collapses to 1.0) — ×8 copies
- SFP: `scratch/wt_memory/trm_uefi_kernel/host_council_server/src/host_probe.rs:611` — `.unwrap_or(DOCTRINE_CORE_RAIL_NOMINAL_V / DOCTRINE_RAIL_CORE_NOMINAL_V);`
  = **1.10 / 1.25 = 0.88** (squared 0.7744); `:612` uses **1.20 / 1.35 = 0.889**. Two different quantities, a real ratio, and the
  comment at 604-608 states phi_v tops out at 0.6884 accordingly. ×5 copies.

Action: nothing live. The 8 TRUE are dead-weight terms in dead copies; delete `scratch/` or leave them.

## 3. hardcoded_version (9) — hand-typed version strings

All nine are the pattern; only one is live and it is *currently consistent*:

- `trm_uefi_kernel/host_council_server/src/main.rs:4092` — `const KERNEL_VERSION: &str = "v19.1.0-sovereign";` — matches
  `trm_uefi_kernel/Cargo.toml` `version = "19.1.0"`; the comment at 4088-4091 admits the drift. Fix: `env!("CARGO_PKG_VERSION")`.
- `docs/port/laptop-base/main.rs:2706` — `"kernel_version": "v20.0.0-sovereign",` — **stale and false** for 19.1.0 code.
- `staging/federation_deploy/src/main.rs:226` — `"kernel_version": "v19.001-sovereign",` — a third label for the same kernel.
- `scratch/wt_verify2/…/main.rs:1316` (and 4 siblings) — the same `v20.0.0` label.

## 4. foreign_gpu (43) — RTX 3070 / nvcc / CUDA_VISIBLE_DEVICES

Host fact verified: `Win32_VideoController` = *AMD Radeon RX 6700 XT* + *spacedesk* only; `nvcc` absent. But the matcher cannot tell
"this host" from "the 3070 laptop peer", from a denial, or from vendored torch:

- TRUE: `scratch/wt_memory/trm_uefi_kernel/host_council_server/src/core_pinning.rs:55` — `pub const GPU_DEVICE_NAME: &str = "NVIDIA GeForce RTX 3070 Laptop GPU";` (×5 copies;
  line 6 adds "device 0, 8192 MiB"). The live rewrite at `docs/port/laptop-base/core_pinning.rs:3-9` names this as the exact lie it removed.
- TRUE: `scratch/wt_memory/swarm_v2/core/cross_node_voltage_harmonizer.py:407` — `"name": "NVIDIA GeForce RTX 3070 Laptop (5,120 CUDA Cores)",` — the node at
  406-413 is `"host": "127.0.0.1"`, type *Hardware CUDA Compute Accelerator*, `shard_phi_v 0.88`: a **local** CUDA node that cannot exist.
- HISTORICAL: `docs/port/laptop-base/core_pinning.rs:6` — `//!  GPU_DEVICE_NAME = "NVIDIA GeForce RTX 3070 Laptop GPU", GPU_DEVICE_VRAM_MIB = 8192` (quoted as history).
- SFP: `docs/port/laptop-base/main.rs:1559` — `// The GPU arm is gated on a compute toolchain this host does not carry (no nvcc/glslc/wgpu),` (true negative).
- SFP: `tools/platform_coherence.py:44` — the scanner matching its own regex; `train_venv/Lib/site-packages/torch/utils/cpp_extension.py:99` — vendored PyTorch (15 of 43 files).

Also unverified but wrong in a different way: `execute_federation_sync.py:401` describes NODE-002-LAPTOP-3070 as
`"Intel Core i7 / NVIDIA GeForce RTX 3070 Mobile (8GB VRAM)"`; the laptop is documented as Ryzen 9 5900HX / 15 GB.

## 5. dead_ollama_port (45) — `127.0.0.1:11434`

**The scanner's reason is false**: `GET http://127.0.0.1:11434/api/tags` → **200** with a model list (`qwen3:1.7b`, pulled 2026-12-04T14:15).
The operator's ruling (HANDOFF 2026-12-06) is that this runtime belongs to `opencode` in another project; the invariant that matters is
"platform code must not depend on a runtime it does not own".

- TRUE: `docs/port/laptop-base/intelligence_router.rs:318` — `pub const OLLAMA_ADDR: &str = "127.0.0.1:11434";` used at :424 by an `/api/embed` call
  (×2 incl. `pushed/`); `docs/port/laptop-base/k3_retrieval.rs:1618-1623` — six model-table entries point embeddings at it.
  These are port snapshots; the live kernel no longer carries `intelligence_router.rs` or `k3_retrieval.rs` at all.
- HISTORICAL: 30 hits in the retired `swarm_v2` core scripts + 10 in copies (`benchmark_all_modules.py:336`, `ingest_ollama_embeddings.py:15`, …).
- SFP: `trm_uefi_kernel/host_council_server/src/bin/test_ollama.rs:7` and `ollama_offline_test.py:20` — connectivity probes that report UP/DOWN;
  no platform path depends on them, but both are stale dev binaries whose "offline" premise is now wrong.

## 6. Scanner defects to fix (reported, not edited)

1. **Scope** — `cmd_invariants` skips only paths containing `target`, `.git`, `node_modules`. `scratch/`, `staging/`, `docs/port/`,
   `train_venv/`, `preserved_sources/`, `backups/` are all scanned; that is 175 of 189 hits here.
2. **Granularity** — one hit per file, no line number: `cpp_extension.py` has 47 `nvcc` lines and counts as 1, while a single comment counts the same.
3. **dead_ollama_port rationale is factually wrong** (port answers 200). Reword to "platform code must not target a runtime the platform does not own".
4. **foreign_gpu** cannot distinguish the documented 3070 peer, matches true-negative prose, and matches its own rule text.
5. **nominal_divisor** equates name identity with value identity: 5 of 13 hits are 1.10/1.25 and 1.20/1.35, i.e. real ratios.
6. **forbidden_figure** punishes the fix: `assert_ne!(got, 0.9115, "the published constant must be gone")` is counted as a violation.
7. **hardcoded_version** requires the word `sovereign`, so other hand-typed versions are invisible.
8. **Not reproducible**: `wmic_call` 32 → 31 and `files_scanned` 20826 → 20827 between two runs minutes apart while the tree was live.

## 7. Documents corrected (errata added, nothing deleted)

| doc | claim | measured |
|---|---|---|
| `docs/PRODUCTION-READINESS-PLAN.md:135-137` | `0.9115` "is still live in `swarm_v2/core/quantize_clip.py:155` and `council_paper162.py:12`" | both files exist and contain no `0.9115`; 7 live-tree hits remain, all guards/comments/fixtures |
| `docs/PRODUCTION-GAP-ANALYSIS.md:113-124` | "still emitted by six code paths" (quantize_*.py, turbovec_quantize_weights.py, main.rs:522,619) | all listed sites clean or deleted (`turbovec_quantize_weights.py` gone); errata also added under Phase C step 2 |
| `docs/PHASE-6-GAPS.md:7222` | "there is no Ollama runtime on this host" | `:11434` returns 200 with `qwen3:1.7b`; runtime is opencode's, not the platform's |

Evidence command for both `0.9115` docs:
`rg -n '0\.9115' --glob '*.py' --glob '*.rs' -g '!scratch/**' -g '!staging/**' -g '!train_venv/**' -g '!archive/**' -g '!backups/**' -g '!preserved_sources/**' .`
→ `audit_paper162.py:30`, `trm_uefi_kernel/src/autonomous_cadence.rs:22`, `host_council_server/src/lexical_gate.rs:68,834`,
`host_council_server/src/voltage.rs:6`, `tools/gen_directive_corpus.py:52`, `tools/ssm_corpus.py:83`.

## 8. Not touched

No `.rs` file, no change to `tools/platform_coherence.py`, nothing under `scratch/`, `staging/`, `archive/`, `target/`. No service restarted;
only read-only GETs (`:11434`, `:8593`, `:8099`, `:8587`, `:8595`, `:8730`) and `Win32_VideoController`.

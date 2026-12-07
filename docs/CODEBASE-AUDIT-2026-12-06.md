# TRM Swarm OS — Codebase Audit, 2026-12-06

Measured on the working tree at `b37be2e`+ (post-G335). Every number below came from counting
files, not from a document. Method and exclusions are in the last section; read them before
quoting a figure.

---

## 1. How much code exists

Tracked by git, excluding `target/`, `.git`, `node_modules`, `train_venv`, `__pycache__`:

| kind | files | lines |
|---|---:|---:|
| Rust | 1,463 | 538,609 |
| Python | 2,355 | 539,654 |
| Markdown | 6,052 | 254,777 |
| Web (html/css/js/ts) | 255 | 311,047 |
| Shell/batch | 36 | 2,910 |
| **Total tracked** | **10,161** | **1,646,997** |

A further ~2.3M lines sit in gitignored local scaffolds (3,464 `.rs`, 2,017 `.py`, 973 web).
Those are not in the repository and cannot ship; they are excluded everywhere below.

### The number that matters: what is actually the platform

The total above over-counts the platform badly, because four directories are **snapshots and
copies**, not source of record:

| area | Rust | Python | Markdown | Web | files |
|---|---:|---:|---:|---:|---:|
| `preserved_sources/` (archived trees) | 198,752 | 1,204 | 23,064 | 21,237 | 402 |
| `staging/` (v20 snapshots) | 194,457 | 101,260 | 36,233 | 135,361 | 1,491 |
| `archive/` | 3,419 | 125,993 | 60,890 | 2,737 | 2,643 |
| `swarm_v2_artifacts/` | 3,351 | 119,389 | 80,747 | 2,737 | 3,477 |
| **snapshots subtotal** | **399,979** | **347,846** | **200,934** | **162,072** | **8,013** |

Subtract those and the live platform is:

| area | Rust | Python | Markdown | Web | files |
|---|---:|---:|---:|---:|---:|
| `trm_uefi_kernel/src` — kernel library, compiled into the UEFI binary | 46,293 | — | — | — | 226 |
| `host_council_server` — the served service (`:8022`) | 29,751 | — | — | — | 52 |
| other `host_*` crates (`host_tranche`, `host_test`, `host_batchB`, `host_batchA`) | 13,603 | 679 | — | — | 51 |
| `kernel_tests` | 2,947 | — | — | — | 1 |
| kernel `tools/` (+ `docs/port/*.rs`) | 33,428 | 797 | — | — | 31 |
| **Rust that is the engine** | **~126,000** | | | | |
| `swarm_v2/` — the Python platform | — | 63,830 | — | — | 334 |
| `tools/` — 322 Python harnesses and build scripts | — | 44,235 | — | — | 322 |
| `dashboard/` — LCARS UI | — | 260 | 16 | 87,080 | 22 |
| `docs/` (excluding `docs/port/*.rs` counted above) | — | — | 32,213 | 575 | 220 |
| `research/`, `papers/`, `evidence/` | — | — | 8,008 | — | 49 |

**Headline: ~126k lines of Rust engine, 108k lines of Python platform + tooling, 87k lines of
UI, 32k lines of docs — about 353,000 lines of live platform.** The remaining ~1.29M lines in the
repository are snapshots, archived trees and generated artifacts, and should never be quoted as
"the platform".

---

## 2. What the engine actually uses

`data/module_decisions.json` — 465 modules, 112,506 LOC, derived from source at request time,
entry-point aware (reads `Cargo.toml` targets, `src/bin`, `tests/`, not just `mod` lines):

| disposition | modules | LOC | meaning |
|---|---:|---:|---|
| SERVICE | 121 | 40,126 | reachable from a route in the served binary |
| ENTRYPOINT | 59 | 27,591 | crate root, bin, test or bench target |
| UNEXPOSED | 266 | 37,802 | compiled into the tree, no call site from the live service |
| TOOL_SIDE | 19 | 6,987 | only reachable from tools |
| **total** | **465** | **112,506** | |

`UNEXPOSED` is the important column: **37,802 lines are compiled but no served route reaches
them.** That is an exposure decision, not dead code — an earlier audit called these "orphans" and
was wrong; the module scanner proved 0 of 465 are unreferenced.

Largest modules:

| LOC | disposition | file |
|---:|---|---|
| 9,048 | ENTRYPOINT | `host_council_server/src/main.rs` (route table + handlers) |
| 4,978 | ENTRYPOINT | `trm_uefi_kernel/src/main.rs` (UEFI boot + LCARS compositor) |
| 2,874 | ENTRYPOINT | `kernel_tests/src/lib.rs` |
| 1,640 | TOOL_SIDE | `host_test/src/trm7m.rs` |
| 1,436 | SERVICE | `src/global_memory.rs` |
| 1,251 | SERVICE | `host_council_server/src/gpu_compute.rs` |
| 1,204 | SERVICE | `host_council_server/src/lexical_gate.rs` |
| 1,179 | SERVICE | `host_council_server/src/sovereign_axioms.rs` |

Registry (`src/module_registry_generated.rs`, regenerated): **231 modules across 2 trees —
REAL 117, PORTED 59, SKELETON 46, EXCLUDED 9**, with 5 name collisions.

---

## 3. Surface area

- **Routes:** 220 `url.starts_with("/…")` arms in the served matcher (the `build.rs`
  `TRM_ROUTE_COUNT` of 188 is stale and undercounts).
- **Tests:** 193 in `kernel_tests`, 172 in the `host_council_server` bin target, 185 `#[test]`
  total in that crate; 49 Python test functions in `swarm_v2`, 69 in `tests/`.
  The 2,375 `#[test]` under `preserved_sources/` and 6,597 Python test functions under
  `archive/` are snapshot content and are excluded.
- **Credentials/ports in service:** `:8022` council (token-gated writes), `:8023` tailnet bridge,
  `:3000/:3001/:3002` UI, `:5183` LCARS, `:8587` llama.cpp Vulkan.

---

## 4. What remains unfinished, and what each item needs

### 4a. Stub bodies — 17 occurrences in 13 files

Down from 60, then 33 after G336 (the classifier stopped counting comments that quote a marker),
then 20 after G337 ported `gpu_infinity_computer`, then 18 after G338 wired the persona matrix, then 17
after G339 gave the remaining eight a verdict each (`docs/STUB-DECISIONS-2026-12-06.md`). The kernel ones, with the facts that decide priority:

| module | LOC | external callers | Python original | what it needs |
|---|---:|---:|---|---|
| ~~`gpu_infinity_computer`~~ | 100 → 137 | was 3 (LCARS panel, `main.rs:3495-97`) | `swarm_v2/core/gpu_infinity_computer.py`, 218 lines, 5 fns | **DONE — G337.** Geometry ported and asserted (197 kernel tests). Read `docs/INFINITY-CACHE-CLAIM-AUDIT.md` first, which changed what "port" could mean: the die geometry is real (805,306,368 cells, 4,831,838,208 transistors, 402,653,184 trits) but the mechanism is not — RDNA 2's Infinity Cache is **not software-addressable**, and `S_BITCMP_B32` exists in this repo only as a comment. So the port returns cell counts and deliberately does **not** port the Python's `throughput_tps` (trits × 2.1e12), which is a bandwidth figure multiplied by a trit count and called ops/s. |
| `neuro_continuum` | 30 | 0 | `swarm_v2/core/neuro_continuum.py` | **LABELLED (G339).** Oracle state is three literals (`201`, `1_414_035`, `0.000581`); `evolve()` does not perturb weights; the "blockchain-style" ledger has no hash link; `PHASE-6-GAPS.md:6344` already stamps its dashboard SIMULATED. See `docs/STUB-DECISIONS-2026-12-06.md`. |
| `hf_brain` | 25 | 0 | `swarm_v2/core/hf_brain.py` | **LABELLED (G339).** Docstring says gemma-3-270m, code pins `microsoft/phi-4`; transformers is not installed and a no_std kernel cannot host torch. Only two status booleans are portable. |
| ~~`persona_matrix`~~ | 83 → 153 | 0 → **3 routes** | `swarm_v2/core/persona_matrix.py`, 106 lines | **DONE — G338.** Researched first, per `docs/PERSONA-HARNESS-AUDIT-2026-11-30.md` and the module's own activation path: it is the 14 agents' identity kernels (axioms + forbidden lexicon), and `council_personas.rs` existed only in `staging/v20`. Ported the typed implementation, brought `council_personas` into the served crate, wired 3 routes. It is a **text guard, not a vote path** — the persona audit forbids the latter. All 14 prompts byte-identical to the oracle by sha3. |
| `cognitive_stack` | 23 | 0 | `swarm_v2/core/cognitive_stack.py` | **HELD (G339).** The bounded `h_cycles` tuning is real, but its harmony input defaults to 1.0 and `tune_recursion_depth` has no caller; its "TRM reasoning" is `ord(c) % 12`. Wire when a real harmony score exists. |
| `lobster_shell` | 58 | 0 | `swarm_v2/core/lobster_shell.py` | **LABELLED (G339).** The approval gate is `return True  # Default: auto-approve`, so it is an audit log; `subprocess.run(shell=True)` has no UEFI equivalent; PORT-STATUS already says HOST-ONLY. |
| `meta_orchestrator` | 15 | 0 | `swarm_v2/core/meta_orchestrator.py` | **LABELLED (G339).** The task-execution branch is a bare `break` (`:57-61`) and nothing calls `.start()`. Only host asyncio, nothing to port. |
| `microkernel_chat_bridge` | 52 | 0 | `swarm_v2/core/microkernel_chat_bridge.py` | **LABELLED (G339).** THz/radix/engine_team are never imported; the pipeline is asserted in the reply text; its figures are canned strings, and `AGENT-CHAT-INTELLIGENCE.md:53` shows them to be boilerplate. |
| `reconnaissance_daemon` | 109 | 0 → `POST /native/reconnaissance/score` | `swarm_v2/core/reconnaissance_daemon.py` | **WIRED (G339).** `fnv1a_fold` / `word_hashes` / `topic_relevance` are the only real maths of the eight; they were reachable only via `/parity/probe`. The daemon around them stays host-only. |
| `resource_arbiter` | 19 → 46 | 0 → 3 routes | `swarm_v2/core/resource_arbiter.py` | **WIRED + MEASUREMENT REFUSED (G339).** The nine-entry size table was `MODEL_SIZES: u64 = 0`; restored with `estimate_size_gb`/`fits_budget`. `vram_used_gb: 1.12` on `/system/resources`, `/mesh` and the arbiter block was a literal — now `null` with the reason. `acquire_slot`'s unconditional grant not ported. |
| `persona_matrix` (host_tranche copy) | 83 | 0 | — | Converged to the ported canonical in G338. |
| `gpu_infinity_computer` (host_tranche copy) | 100 | 0 | — | Converged to the ported canonical in G337. |

Non-kernel: 2 markers in `openfang/crates/openfang-cli/src/main.rs`, 2 in its TUI `hands.rs`,
1 in `openfang-kernel/src/config.rs`, 1 in `pretrain.py`, 1 in a vendored `INSTALL.py`,
1 in `swarm_v2/core/porting_engine.py`, 1 in `tools/agent_fabric.py`. None is on the served path.

### 4b. Module divergence — gate is green

`module_drift_check.py` exits **0**: 45 duplicate names, IDENTICAL 38, COSMETIC 3, SUBSET 0,
DIVERGENT 4 — every remaining divergence accepted in `data/module_drift_baseline.json` with a
reason:

| module | why the copies legitimately differ |
|---|---|
| `cosmos_bridge` | served copy needs `serde_json` + `std::Mutex`; kernel copy is a no_std stub. Two programs, one name. |
| `time` | `std::Instant` vs `rdtsc` + calibration. Environmental split, both required. |
| `council` | kernel copy adds `StallCensus`/`tally_from_votes`; host copies are older revisions. |
| `sram_fourier` | deliberate std → libm port; parity proven to 1e-12 by `kernel_tests::sram_fourier_libm_parity`. |
| `semantic_knowledge_graph` | `host_batchB`'s variant cannot be converged: see 4c. |

### 4c. Known-broken at HEAD

- **`host_batchB` does not compile.** `src/main.rs:955` calls `CollapseCounts::default()` and
  `:605` calls `energy_discharge()`; neither symbol exists in any module that crate declares.
  Verified by restoring the HEAD file and re-running `cargo check` (exit 101). Needs those two
  modules located (they exist elsewhere in the tree) and declared — this blocks converging that
  crate's `semantic_knowledge_graph` copy.
- **`swarm_rust_kernel.dll` missing** (765,952 B) — 6 checks report `CHECK_DOWN`.
- **35 findings remain UNVERIFIABLE** from the earlier audit (need sensors or peers that are not
  up), and **6 CHECK_DOWN** endpoints (`:8025/8027/8028/8030`).

### 4d. Two reference figures corrected during the G337 port

Both were in `swarm_v2/core/gpu_infinity_computer.py` and neither survives its own arithmetic:

- `gpu_pattern_cellular(96)` returns **100,663,296** — which is exactly the **byte count** of the 96 MiB
  cache, not the cell count of the 8192×8192 grid it names. The grid holds **67,108,864**. This is the
  same reuse `docs/INFINITY-CACHE-CLAIM-AUDIT.md` §1 flagged in the paper; it was still in the code.
- `compare_fabrics()` reported the CPU row as **"32MB L3"**; this host measures **64 MiB**
  (`Win32_Processor` L3CacheSize = 65,536 KB). The 32 is per-CCD, so the combined total is
  1,342,177,280 cells, not the "1.07B" the Python prints.
- `gpu_pattern_fpga`'s docstring says "8MB = 131K LUTs" while its own arithmetic yields **65,536**.

---

## 5. Method, and what these numbers exclude

- Files: `os.walk` with `target/ .git node_modules train_venv __pycache__` pruned; each file's
  line count summed individually. **No `xargs wc -l | tail -1`** — that reports the last batch
  (it once published 49,981 against a true 532,859).
- "Tracked" = present in `git ls-files`. Gitignored trees (3,464 `.rs`, 2,017 `.py`) are local
  scaffolds and are excluded from every live figure.
- Snapshots (`staging/`, `archive/`, `preserved_sources/`, `swarm_v2_artifacts/`) are counted
  separately and never included in "the platform".
- Module dispositions come from `data/module_decisions.json`, built entry-point-aware: a file is
  live if a crate root, `Cargo.toml` target, `src/bin`, `tests/`, `[[bench]]` or `[[example]]`
  reaches it. Ignoring those made an earlier audit report 180 unreferenced modules and 39
  orphans; the truth is 0 orphans of 465 files.
- Stub counts are **occurrences** (file:line), not files, and exclude comments that quote an old
  marker or `assert_ne!` guards that prove a defect absent.
- `preserved_sources/` and `archive/` contain **2,375 Rust tests and 6,597 Python test
  functions** that are not part of the live suite. Do not add them to a test total.

Regenerate the machine-readable inventory: `data/codebase_inventory_2026-12-06.json`.

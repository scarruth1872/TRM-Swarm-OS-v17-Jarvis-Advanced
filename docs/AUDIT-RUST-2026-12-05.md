# Rust kernel inventory — 2026-12-05

**Scope.** `trm_uefi_kernel/` at HEAD `9d71afa`, plus the two binaries that tree actually serves:
`host_council_server` (live on `127.0.0.1:8022`, pid 921328) and `host_test` / `kernel_tests`.
Machine-readable evidence: `data/audit_rust_2026-12-05.json`.

**Method.** Everything below is measured on this checkout and, where possible, against the running
process. Nothing is recalled. Where a number could not be reproduced it is labelled
**NOT REPRODUCED** rather than quietly adjusted.

---

## 0. Ground-truth reconciliation

| Claim | Measured | Verdict |
|---|---|---|
| 1,464 tracked `.rs` files | 1,464 tracked (`git ls-files '*.rs'`); 1,462 present on disk, 2 tracked-but-deleted; 349 of them under `trm_uefi_kernel/` | **holds** |
| 49,981 LOC | 92,702 lines tracked under `trm_uefi_kernel/`; 532,895 lines tracked repo-wide (1,462 files) | **NOT REPRODUCED** |
| 190 kernel tests passing | `cargo test --release --offline` in `kernel_tests` → `190 passed; 0 failed` in 0.30 s | **holds** |
| `/system` reports 44 of 44 modules | live `/system` reports `real_modules_count: 45`, `module_files_on_disk: 45`, `module_files_orphaned: 0` | **superseded — see §2** |

The LOC claim is the one that does not survive. No scope I tried yields 49,981: not the kernel
crate (`src/` 45,566 + `kernel_tests` 2,874 = 48,440), not the 52 directories minus `target/`,
not the tracked tree. Anyone re-asserting 49,981 is quoting a number the repository no longer
contains. The file count and the test count both reproduce exactly.

Also worth stating plainly: the running binary reports `build_commit: 60132f5`, while HEAD is
`9d71afa`. The numbers in `/system` describe a binary built from an older commit than the tree
being audited. Static counts below are from the tree; live probes are from that older binary.

---

## 1. Crate map — 52 directories, 44 crates, 2 launched

`trm_uefi_kernel/` holds **52 directories**. Of those, **44 are Cargo packages** (43 sub-crates
plus the root `trm_uefi_kernel` kernel crate whose manifest is `trm_uefi_kernel/Cargo.toml` and
whose sources live in `src/`). Eight directories are not crates: `target/`, `archive/`,
`__pycache__/`, `assets/`, `ec_smbus_driver/` (a C file), `host_test_batch1/` (one JSON),
`src/` (root crate sources), and `tools/` — which is itself a container for 5 more crates
(`gpu_probe`, `gpu_ssm_parity`, `littlebit_decompose`, `littlebit_parity`, `substrate_bench`),
bringing the tree to **49 Cargo manifests**.

One manifest is invalid: `host_batchA/Cargo.toml` is a virtual manifest that also declares a
`[bin]` section, so `cargo metadata` refuses it outright (`rc=101`). It has no `.rs` files — three
Python reference scripts and two JSON fixtures only. It is a directory that looks like a crate to
`ls` and is not one to `cargo`.

**Launched: 2.** `START_TRM_PLATFORM.bat` is the authoritative launcher (`:start_council` starts
`host_council_server\target\release\host_council_server.exe`; step [2/9] starts
`trm_companion_bridge\target\release\trm_companion_bridge.exe`). Nothing else in
`START_TRM_PLATFORM.bat`, `START_TRM_PLATFORM.new.bat`, `start_platform.bat`, `startup.bat`,
`run_backend.bat`, `CHECK_TRM_STATUS.bat`, `usb_resident.bat` or `tools/*.bat` starts a Rust
binary from this tree. Task Scheduler: `TRM-Swarm-OS-Microkernel` runs `START_TRM_PLATFORM.bat`
(and is **Disabled**); `TRM-VoteModel-8587` and `TRM-Embedder-8593` run `llama-server`.
`start_platform.bat` and `usb_resident.bat` reference `swarm_v2_rust_kernel\target\release\trm_swarm_boot.exe`
— a different tree, out of scope here, and not started by the platform launcher.

> **Ratio: 44 crates, 2 launched — 4.5%.** Of 52 directories, 2 launched.

Per-crate detail (targets from `cargo metadata --no-deps`, LOC = lines of `.rs` on disk excluding
`target/`, orphans from §3):

| Dir | Package | Cargo | Targets | LOC | Tests | Orphans | Launched |
|---|---|---|---|---|---|---|---|
| `host_council_server` | host_council_server | yes | bin ×2, test ×4, custom-build | 29,397 | 183 | 0 | **YES :8022** |
| `trm_companion_bridge` | trm_companion_bridge | yes | bin | 743 | 0 | 0 | **YES :3002** |
| `src` (root crate) | trm_uefi_kernel | yes (root manifest) | lib, bin | 45,566 | 3 | 0 | no |
| `kernel_tests` | trm_kernel_tests | yes | lib | 2,874 | **190** | 0 | no (test-only) |
| `host_test` | trm7m_host_test | yes | bin ×5 | 3,935 | 0 | 0 | no |
| `host_batchB` | host_batchB | yes | bin | 3,536 | 0 | 0 | no |
| `host_small3` | host_small3 | yes | bin | 2,652 | 0 | 0 | no |
| `host_small2` | host_small2 | yes | bin | 2,366 | 0 | 0 | no |
| `host_fanout` | host_fanout | yes | bin | 2,442 | 0 | **10** | no |
| `host_gaps` | host_gaps | yes | bin | 1,876 | 0 | 0 | no |
| `host_small1` | host_small1 | yes | bin | 1,294 | 0 | 0 | no |
| `host_probe` | host_probe | yes | bin | 998 | 0 | 0 | no |
| `host_tranche` | host_tranche | yes | bin | 893 | 0 | **24** | no |
| `host_pipeline1` | host_pipeline1 | yes | bin | 813 | 0 | 0 | no |
| `host_answer` | host_answer | yes | bin | 788 | 0 | **1** | no |
| `host_defense` | host_defense | yes | bin | 786 | 0 | 0 | no |
| `host_batch3` | host_batch3 | yes | bin | 633 | 0 | 0 | no |
| `host_pipeline23` | host_pipeline23 | yes | bin | 606 | 0 | 0 | no |
| `host_intel` | host_intel | yes | bin | 582 | 0 | 0 | no |
| `host_test_batch0` | host_test_batch0 | yes | bin | 547 | 0 | **1** | no |
| `host_jarvis` | host_jarvis | yes | bin | 533 | 0 | **3** | no |
| `host_batch2` | host_batch2 | yes | bin | 421 | 0 | 0 | no |
| `host_mcts` | host_mcts | yes | bin | 355 | 0 | 0 | no |
| `host_sramsim` | host_sramsim | yes | bin | 334 | 0 | 0 | no |
| `moe_router` | moe_router | yes | bin | 326 | 0 | 0 | no |
| `sovereign_fusion_scanner` | sovereign_fusion_scanner | yes | bin | 309 | 0 | 0 | no |
| `sovereign_installer` | sovereign_installer | yes | bin | 245 | 0 | 0 | no |
| `host_ddr` | host_ddr | yes | bin | 225 | 0 | 0 | no |
| `host_catalyst` | host_catalyst | yes | bin | 220 | 0 | 0 | no |
| `host_holo` | host_holo | yes | bin | 206 | 0 | 0 | no |
| `host_vep` | host_vep | yes | bin | 200 | 0 | 0 | no |
| `host_global_ops` | host_global_ops | yes | bin | 190 | 0 | 0 | no |
| `host_council_deliberation` | host_council_deliberation | yes | bin | 179 | 0 | 0 | no |
| `host_drugscreen` | host_drugscreen | yes | bin | 161 | 0 | 0 | no |
| `host_monad` | host_monad | yes | bin | 152 | 0 | 0 | no |
| `host_fractal` | host_fractal | yes | bin | 140 | 0 | 0 | no |
| `host_continuous_ops` | host_continuous_ops | yes | bin | 137 | 0 | 0 | no |
| `host_totality` | host_totality | yes | bin | 134 | 0 | 0 | no |
| `host_epi` | host_epi | yes | bin | 131 | 0 | 0 | no |
| `host_invariant_stress` | host_invariant_stress | yes | bin | 124 | 0 | 0 | no |
| `host_registry` | host_registry | yes | bin | 101 | 0 | 0 | no |
| `host_direct_memory_runner` | host_direct_memory_runner | yes | bin | 89 | 0 | 0 | no |
| `host_operate` | host_operate | yes | bin | 720 | 0 | 0 | no |
| `host_manus_runner` | host_manus_runner | yes | bin | 52 | 0 | 0 | no |
| `host_batchA` | — | **invalid** | — | 0 | 0 | 0 | no |
| `tools/*` (5 crates) | gpu_probe, gpu_ssm_parity, littlebit_decompose, littlebit_parity, substrate_bench | yes | bin each | 3,126 | 0 | not in scope (see §3) | no |

Two crates have non-`bin` targets: `host_council_server` (a second `[[bin]] test_ollama`, four
`tests/*.rs` integration targets, and `build.rs`) and `kernel_tests` (a `lib`). Every other crate is
a single `src/main.rs` binary.

**Targets are the second compilation-unit class that a mod-graph misses.** The four
`host_council_server/tests/*.rs` files (`aura_spectrum`, `coherence`, `ddr_gate`, `k3_input_parity`)
are compiled by `cargo test` and by nothing else; `src/bin/test_ollama.rs` compiles as a separate
binary. All five are reachable only through a target-name invocation, never through the served
binary's mod graph.

---

## 2. Wiring — what a live route actually reaches

### Routes

The dispatcher's own convention is `url.starts_with("/…")`. Measured: **235 occurrences on 198
lines, 218 unique prefix routes**. A further **37** routes are exact-match only (`url == "/…"`,
e.g. `/system`, `/arc`, `/journal`), which are not prefix branches and are invisible to that scan:
**255 unique route strings** total, under **52 unique prefixes** — a coincidence with the 52
directories, not a relationship.

One measurement caveat worth recording: `build.rs` derives `TRM_ROUTE_COUNT` from this same scan but
takes only the **first** literal on each line (`line.find`), so it would report **188**, not 218 —
30 routes live on lines that carry more than one branch. The 218 above counts every occurrence.

Prefix distribution: `domain1` 19, `council` 13, `k3` 11, `sci` 10, `ie` 10, `kv` 10, `reading` 10,
`reason` 9, `ddr` 8, `swarm` 7, `gpu` 7, `federation` 7, `secrets` 7, `platform` 6, `infra` 5,
`kanban` 5, `system` 4, `artifacts` 4, `memory` 4, `continuum` 4, `aura` 3, `journal` 3, `agents` 3,
`turbovec` 3, `learning` 3, `security` 3, `mailbox` 3, `testing` 3, `evolution` 3, `research` 3,
`verification` 3, `voltage` 2, `cosmos` 2, `mesh` 2, `ultrawork` 2, and 17 single-route prefixes
(`cadence`, `geometry`, `resonance`, `ledger`, `gate`, `monad`, `arc`, `kernel`, `experts`,
`spectral`, `orchestrator`, `skills`, `amr`, `comms`, `infrastructure`, `generative-architect`,
`brain`).

### The 45 modules `/system` counts

`real_modules_count` is not a literal — `build.rs` counts `mod X;` lines in `src/main.rs` and
reports `45` beside `module_files_on_disk: 45`, `module_files_orphaned: 0`. That is true and it is
also not the question. A `mod` line is a declaration. Measured wiring:

| Class | Count | Modules |
|---|---|---|
| Reached **directly** by ≥1 route branch | **39** | voltage, domain1_routes, bench, time, sci_routes, ie_routes, kv_routes, reading_routes, reason_routes, gpu_compute, k3_logic, sovereign_axioms, agent_bitboard, evidence_index, federation_probe, council_ssm_pipeline, continuum, ddr_mitigation, topic_norm, cosmos_bridge, ofp_wire, k3_ternary_sram, cadence, platonic_wavelengths, resonance, lexical_gate, arc_routes, parity_probe, orphan_probe, adopt_probe, local_inference, spectral_acousto_k3, shield_rules, k3_ternary, amr_surveillance, platform_facts, skills, hands, kanban_verifier |
| Reached **only indirectly** (called by a module that a route reaches) | **5** | `served` (via kv/reading/reason routes), `semantic_signal` (via agent_bitboard), `turbovec` (via bench, k3_ternary), `ledger_journal` (via main helpers + kanban_verifier), `sram_pattern_computer` (via k3_ternary_sram) |
| Reached by **nothing** | **1** | `sram_fourier` — 279 LOC, 0 external call sites, not even a test references it |

> **Wired: 44 of 45.** The "44 of 44" claim holds only in the sense that the 44 modules that
> existed when the claim was written are wired; a 45th module (`sram_fourier`) was added, counted
> by `/system` as healthy because it is *declared*, and is reached by nothing. `/system`'s
> "0 orphaned" is a mod-line count, not a call-graph fact.

Call sites were counted **outside** each module's own file, requiring `name::` not to be preceded
by another identifier or `::` (so `something::turbovec::` does not count as a call to the `turbovec`
module — the loose version of this grep read turbovec as 10 call sites from `main.rs` when the true
count is 6, all from `bench.rs`/`k3_ternary.rs`).

### Kernel crate modules (the `trm_uefi_kernel` lib linked into the served binary)

`host_council_server` takes `trm_uefi_kernel = { path = ".." }`, so the kernel library compiles
into the live binary. 223 module files, of which:

- **38** are referenced by name from council sources (`trm_uefi_kernel::<mod>`),
- **43** are reachable transitively,
- **180 are compiled and never referenced** — 24,695 LOC.

Top unreached kernel modules by LOC: `trm7m` 1,635 · `turbovec_memory` 1,100 · `agent_mesh` 805 ·
`self_healing` 656 · `artifact_pipeline` 606 · `self_fuzzing_engine` 560 · `radix_trie_matcher` 486 ·
`kernel_instructions` 450 · `zero_human_test_gen` 448 · `continuum_pbft` 427.

Caveat that cuts both ways: textual absence is not proof of unreachability when a
`module_registry_generated` table could dispatch by name. `module_registry_generated` *is* reached,
so name-based dispatch could reach further than the grep shows — but nothing in the council source
calls these by name, so any such path is unexercised.

### A route string is not a working handler

Sampled live (GET, 17 paths): `/system` 200, `/council/sram` 200, `/k3/bench` 200, `/ddr/scan` 200,
`/journal/status` 200, `/arc/status` 200, `/voltage/telemetry` 200, `/federation/` 200,
`/secrets/` 200. `/kv/report` and its nine siblings returned **404 on GET** — they are POST-only
(`method == Method::Post`), and `POST /kv/report` answers 200 with a real review aggregate. The
404s are correct routing, not a defect; this is exactly the trap where a GET-only probe reads as
"route missing". `/domain1/`, `/ie/`, `/sci/`, `/reading/`, `/reason/` 404 at the bare prefix
because every branch appends a sub-path.

---

## 3. Compilation units and orphans

**Method.** Not a mod-line count. For each of the 44 crates, every `cargo metadata` target
(`bin`/`lib`/`test`/`bench`/`example`/`custom-build`) is a root; the mod graph is followed
**transitively**, honouring `#[path = "…"]` and both `foo.rs`+`foo/` and `foo/mod.rs` layouts;
the reachable set is diffed against the `.rs` files on disk in that crate.

**This matters because the shallow view is wrong in both directions.** Ten crates pull kernel
sources in by `#[path]` — e.g. `host_continuous_ops/src/main.rs` is one file that compiles three
`../../src/*.rs` modules; `host_catalyst`, `host_global_ops`, `host_direct_memory_runner`,
`host_invariant_stress`, `host_sramsim`, `host_manus_runner`, `host_small1`, `host_pipeline23` and
`host_test` all do the same. A depth-1 reader sees `host_sramsim` as a one-file 334-LOC crate; it
compiles four files, three of them `../src/*.rs`. Conversely `host_tranche` reads as a 26-file,
893-LOC crate and compiles **two** files.

**Orphans: 39 `.rs` files, five crates.** Scope: the 44 Cargo crates above, excluding `target/`
and excluding the five `tools/*` crates (not in the 52-directory scope):

| Crate | Orphans | Files |
|---|---|---|
| `host_tranche` | 24 | chaos_engine, chaos_simulator, cognitive_load_balancer, coherence_thresholds, comm_protocol, coordination_protocol, daily_evolution_engine, ddr_antibody, expert_registry, feedback_loops, gpu_infinity_computer, heuristic_consensus, persona_matrix, predictive_watchdog, resonance_engine, security_scanner, self_fuzzing_engine, semantic_knowledge_graph, skill_matrix_sync, sram_pattern_computer, star_matrix_lattice, sub_atomic_kernel, thz_wave_gateway, turbovec_memory |
| `host_fanout` | 10 | attempt_sampler, dram_pattern_computer, gpu_infinity_computer, llm_brain, persona_matrix, self_healing_infra, sub_atomic_kernel, symbology_etymology_monad, trm_brain, worktree_manager |
| `host_jarvis` | 3 | jarvis_quantum, jarvis_substrate, jarvis_vibe |
| `host_answer` | 1 | `src/time.rs` (superseded by an inline `mod time { … }` in main.rs) |
| `host_test_batch0` | 1 | `src/digital_twin.rs` |

`host_tranche` (24 of 26 files) and `host_fanout` (10 of 15) are staging areas: files copied in
from other crates that their `main.rs` never declares. They compile into nothing and are not
launched even if they did. The `host_council_server` crate itself is clean — 45 mods, 45 files,
0 orphans — and so is the root kernel crate (225 files, 225 compiled).

---

## 4. Stubs and dead code

| Pattern | Hits | Where it lands |
|---|---|---|
| `todo!()` | **0** | — |
| `unimplemented!()` | **0** | — |
| `panic!("not implemented")` / `panic!("unimplemented")` | **0** | — |
| `TODO` (all forms) | **75 lines / 24 files** | mostly not stubs (see below) |
| `0 // TODO: complete 1:1 math` — a function returning a constant where a computation is claimed | **50 sites / 18 files** | the real census |

The 75 `TODO` hits decompose exactly: 50 math placeholders (below) + 25 non-stubs —
13 in `host_council_server/src/main.rs` (kanban column strings `"TODO"`/`IN_PROGRESS` and the
comments around them), 8 in `src/kanban_board.rs` (the same column names plus the state machine
that uses them), 2 in `kernel_tests/src/lib.rs` where a `TODO` in prose is the *input* to a
placeholder detector, 1 doc-comment in `src/knowledge_verification.rs`, 1 LCARS UI line in the
kernel's `src/main.rs`. `host_council_server`'s own source contains **zero** stub markers.

**The 50 placeholders, by linkage:**

| File | Sites | Linked into the served binary? | Reached? |
|---|---|---|---|
| `src/dram_pattern_computer.rs` | 7 | yes (kernel lib, path dep) | no |
| `src/gpu_infinity_computer.rs` | 5 | yes | no |
| `src/neuro_continuum.rs` | 3 | yes | no |
| `src/hf_brain.rs` | 2 | yes | no |
| `src/cognitive_stack.rs`, `src/lobster_shell.rs`, `src/meta_orchestrator.rs`, `src/microkernel_chat_bridge.rs`, `src/persona_matrix.rs`, `src/resource_arbiter.rs` | 1 each (6) | yes | no |
| **`src/reconnaissance_daemon.rs`** | **1** | **yes — and the module IS reached (GET `/parity/probe` calls `fnv1a_fold`/`topic_relevance`)** | **no — the stubbed function is `start_reconnaissance`, which has 0 call sites anywhere in the tree** |
| `host_fanout/src/{dram_pattern_computer,gpu_infinity_computer,persona_matrix}.rs` | 13 (3 files) | **no** — `host_fanout` is never launched, and all 3 of these files are orphans | no |
| `host_tranche/src/{gpu_infinity_computer,sram_pattern_computer,persona_matrix,expert_registry,chaos_engine}.rs` | 13 (5 files) | no — never launched, all 5 orphaned | no |

Linkage decides whether a stub can affect behaviour. Of the fifty: **24** sit in kernel-library
modules the served binary links but never calls, **25** sit in `host_fanout`/`host_tranche` files
that are neither launched nor even declared by their crate, and 1 (`reconnaissance_daemon`) sits in
a module the served binary *does* reach.

That last one is the trap worth naming, because module-level reach is not function-level reach. The
module is live — `GET /parity/probe` calls `reconnaissance_daemon::fnv1a_fold`, `word_hashes` and
`topic_relevance`. But the stubbed function is `start_reconnaissance`, which has **zero call sites
in the entire tree** (defined at `src/reconnaissance_daemon.rs:30`, referenced by nothing but its
own comment). So no stub is on the served behaviour path at function granularity — *for this one
function, verified*. The other 49 were classified at module level only, and a module being reached
does not mean the stubbed function inside it is; anyone acting on this table should run the same
function-level check before claiming the served kernel computes what it says.

---

## 5. Tests

| Scope | `#[test]` | Verified |
|---|---|---|
| `kernel_tests` | **190** | `cargo test --release --offline` → 190 passed, 0 failed, 0.30 s |
| `host_council_server` | 183 | counted only (not built) |
| root kernel crate `src/` | 3 | counted only |
| everything else (41 crates) | 0 | — |
| **tree total** | **376** | |

Only `kernel_tests` was built, as instructed. The 183 council tests are inline `#[cfg(test)]`
modules plus the four `tests/*.rs` integration targets; they are not run by the platform launcher
and their pass state on this checkout is unmeasured.

---

## 6. The honest gap — work queue

Modules that exist, compile, and are reached by nothing, largest first. Every one is in the kernel
library the served binary links; none is in `host_council_server`'s own source except `sram_fourier`.

| # | Module | LOC | What it would take to wire |
|---|---|---|---|
| 1 | `src/trm7m.rs` | 1,635 | Expose the 7M recursive forward pass behind a route. Weights (`assets/trm7m_weights.bin`) are already on disk; needs a council-side caller and a JSON envelope like `bench.rs` uses. |
| 2 | `src/turbovec_memory.rs` | 1,100 | TurboVec compression is only touched through `k3_ternary`/`bench`. A `/turbovec/memory` route needs get-or-compute plus a report of compression ratio and drift. |
| 3 | `src/agent_mesh.rs` | 805 | Mesh registration assumes a process supervisor the council does not run. Either wire it as an in-process registry (cheapest, honest) or delete it. |
| 4 | `src/self_healing.rs` | 656 | Needs a health-probe loop. The cadence supervisor (8 workers, already running) is the natural host — attach as a cadence job and report through `/platform/cadence`. |
| 5 | `src/artifact_pipeline.rs` | 606 | Artifact promotion needs `/artifacts/*` handlers. `evidence_index.rs` already stores 3,477 chunks and knows the corpus; reuse it as the store. |
| — | `host_council_server/src/sram_fourier.rs` | 279 | Circular/Fourier holographic bind-unbind plus DFT/IDFT, fully implemented, zero callers. Cheapest win in this report: one route calling `fourier_bind`/`cosine`, or use it inside `platonic_wavelengths`/`holo`, which already do vector binding. |

Beyond these five, 175 more kernel modules (19,893 LOC) compile into the served binary and are
referenced by nothing — the `trm7m` / `agent_mesh` / `zero_human_test_gen` family. They are
candidates for the same treatment, but the honest reading is that most belong to the bare-metal
UEFI target and were never meant to be host-callable. The gap is not that they are unreached; it is
that nothing in the tree says which of the 180 are *intended* to be reachable, so the count cannot
be reduced by design, only by deletion.

---

## What this changes

- `/system`'s "44 of 44 modules" is a declaration count. Wiring is **44 of 45** in the council
  crate and **43 of 223** across the kernel library.
- 2 of 44 crates are launched. The other 42 — including every `host_tranche`/`host_fanout` file —
  influence no running behaviour.
- 39 files (2,971 LOC) sit in crates that never declare them.
- No constant-return stub is on the served behaviour path at function granularity: 24 are in
  unreached kernel modules, 25 are in crates that never compile, and the one module on the served
  path (`reconnaissance_daemon`) stubs a function nothing calls.
- The 49,981 LOC figure is not reproducible from this checkout at any scope; the 1,464-file and
  190-test figures are.

---

## Errata (2026-12-06): `sram_fourier` is no longer unreached

This audit's work queue listed `sram_fourier` (279 LOC) as compiled-by-nothing. That was correct and is now fixed,
because reading its header showed the 279 lines were not a spare part:

- The **served** `pattern_holographic_interference` in `sram_pattern_computer.rs:179` is `a[i]/2 + b[i]/2` — a midpoint.
  It is not invertible, has no unbind, and cannot superpose. It was named as though it were a holographic bind.
- The real Plate-HRR circular convolution was in `sram_fourier`, tested, and called by nothing.

**Changed:** the midpoint is renamed `pattern_midpoint_mix` with a doc comment saying what it is not; `sram_fourier`
is now reachable at **`POST /sram/bind`**, which returns the round-trip it claims.

**Measured on the live route** (`n=256`, Gaussian seeds 11/22):

| unbind | cosine |
|---|---|
| `fourier_unbind_exact` (spectrum division) | **1.0000000000000007** |
| `circular_unbind` (correlation) | **0.7443** |
| midpoint mix | cannot unbind |

**A defect the new test caught:** `circular_unbind` was documented as "the exact inverse of `circular_bind`". It is
not — correlation recovers `b` scaled by the key's autocorrelation, which noise pollutes (0.744 here, 0.668 on an
earlier vector pair). The doc is corrected, and `only_the_exact_inverse_round_trips` now asserts all three claims on
the same data, so the approximation cannot silently be sold as exact again.

Test counts after the change: **172** in `host_council_server`, **190** in `kernel_tests`, E2E 17/17.

---

## Errata (2026-12-06, second pass): `/council/cadence` reported fiction over a running engine

Same shape as the `sram_fourier` finding, one layer up. `GET /council/cadence` answered `status: ACTIVE_RUNNING`,
`consensus: UNANIMOUS_GOLD_STANDARD (+1.0000)`, `muon_timing_fs: 15.92`, `ddr_active_antibodies: 1801`, and listed
every task as `SCHEDULED` — while `cadence.rs` (940 LOC, 8 worker threads doing `ddr_scan`, `gate_replay`,
`aura_identify`, `featurize` over real repository state) was not mentioned once. `schtasks` matches **0** of those
task names. Nothing schedules them; the list is a plan.

**Now:** the route leads with the measured engine and labels the rest for what it is.

| field | before | after |
|---|---|---|
| status | `ACTIVE_RUNNING` (constant) | `RUNNING_MEASURED` (from `cadence().snapshot()`) |
| jobs | absent | **146,733**, errors **0**, busy **58.9** core-s |
| evidence | absent | ddr_scans, gate_judged, agreement **0.8875** — the engine's own aggregates |
| hardware | absent | clock **3800 MHz**, φ **0.7223**, `measured: true` |
| physics constants | presented as invariants | `specification_not_telemetry`, `status: DERIVED_NOMINAL` |
| 21 scheduled tasks | `"SCHEDULED"` | `"SPEC_ONLY"` + `scheduler_present: false`, `windows_tasks_matching: 0` |
| `POST /council/cadence/trigger` | "dispatched across 14 Council agent cores", `latency_us 142.5` | `NOT_IMPLEMENTED`, `dispatched: false`, engine state |

## New: `GET /kernel/modules` — the module map, measured

The audit's "180 unreferenced modules" reads as dead code and is not. It means **not reachable from `:8022`**. The
endpoint scans source at request time (60 s cache) and reports, per module: its own `//!` header (the author's stated
intent), LOC, `#[test]` count, call-site count, and the files that call it.

Measured now: **465 `.rs` files scanned, 406 have callers, 121 reachable from the service, 285 not.**
`trm7m` (Mamba-3 SSM, 1,640 LOC) is called from `host_test`; `turbovec_memory` from `host_batch3`; `agent_mesh` from
`host_small2`. So the decision for each is **expose / wire / leave alone**, not delete — and the endpoint hands you the
evidence to make it per module instead of in bulk.

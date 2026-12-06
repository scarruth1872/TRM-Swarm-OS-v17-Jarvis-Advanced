# Module decisions (2026-12-06)

Measured from `GET /kernel/modules`, which scans source at request time and reports each module's own `//!` header,
LOC, `#[test]` count, call-site count and calling files. Nothing here is remembered or estimated.

## The claim this refutes

The 2026-12-05 audit reported **180 of 223 kernel modules unreferenced (24,695 LOC)** and 39 orphans / 2,971 LOC in five
crates. Both numbers came from a `mod`-graph walk that counted only *module declarations* — it could not see a file a
`Cargo.toml` names as a target, so every `[[bin]]`, `[[test]]` and `src/bin/` entry point looked dead.

With entry points recognised, on **465 `.rs` files**:

| decision | modules | LOC | meaning |
|---|---|---|---|
| `SERVICE` | **121** | 40,126 | reachable from the served council server (`:8022`) |
| `ENTRYPOINT` | **59** | 27,570 | crate roots, `tests/`, `src/bin/`, or a `Cargo.toml` target — nothing calls these by definition |
| `UNEXPOSED` | **266** | 37,802 | called by another binary in the tree, not by the service |
| `TOOL_SIDE` | **19** | 6,987 | only benches / tests pull these in |
| `ORPHAN` | **0** | **0** | nothing references it anywhere |
| `WIRE_CANDIDATE` | **0** | **0** | unexposed *and* carrying its own tests |

**There is no dead code in the kernel tree.** Every file is an entry point or reached from one.

## What this changes

1. **Do not retire the "180 unreferenced modules".** They are 266 `UNEXPOSED` ports reached from `host_test`,
   `host_small2`, `host_small3`, `host_defense`, `host_continuous_ops` and the root kernel lib. Deleting them would
   break builds that compile today.
2. **The real question is surface, not salvage:** which of the 266 should the service expose? A route is a promise and
   an attack surface, so the default answer is "no" — a module earns a route when a client needs it, as
   `sram_fourier` did (`POST /sram/bind`, round-trip cosine 1.0000) and as `cadence.rs` already had
   (`GET /council/cadence` now reports it instead of fiction).
3. **`WIRE_CANDIDATE` is empty for a reason worth knowing:** none of the 266 carries its own tests. Their correctness
   coverage lives in the owning binary or nowhere. That is the honest risk in this class — not that they are unused,
   but that nothing here proves they are right.

## Duplication (drift risk, not dead code)

`main`/`lib` repeat across crates by design — 92 names appear at more than one path, but most are those. Restricting to
substantive modules (≥150 LOC in at least one copy) leaves **50**:

- `trm7m`: 1640 LOC `host_test/src/trm7m.rs` | 1635 LOC `src/trm7m.rs`
- `self_healing`: 656 LOC `src/self_healing.rs` | 589 LOC `host_defense/src/self_healing.rs` | 588 LOC `host_small2/src/self_healing.rs`
- `agent_mesh`: 805 LOC `src/agent_mesh.rs` | 719 LOC `host_small2/src/agent_mesh.rs`
- `k3_logic`: 427 LOC `host_council_server/src/k3_logic.rs` | 339 LOC `host_gaps/src/k3_logic.rs` | 339 LOC `host_test/src/k3_logic.rs` | 339 LOC `src/k3_logic.rs`
- `microkernel_spawner`: 468 LOC `host_gaps/src/microkernel_spawner.rs` | 468 LOC `host_small2/src/microkernel_spawner.rs` | 468 LOC `src/microkernel_spawner.rs`
- `artifact_pipeline`: 606 LOC `host_small3/src/artifact_pipeline.rs` | 606 LOC `src/artifact_pipeline.rs`
- `trm_orchestrator`: 603 LOC `host_small3/src/trm_orchestrator.rs` | 603 LOC `src/trm_orchestrator.rs`
- `turbovec_memory`: 1100 LOC `src/turbovec_memory.rs` | 76 LOC `host_batch3/src/turbovec_memory.rs` | 20 LOC `host_tranche/src/turbovec_memory.rs`
- `self_fuzzing_engine`: 560 LOC `host_small2/src/self_fuzzing_engine.rs` | 560 LOC `src/self_fuzzing_engine.rs` | 40 LOC `host_tranche/src/self_fuzzing_engine.rs`
- `k3_ternary_sram`: 641 LOC `host_council_server/src/k3_ternary_sram.rs` | 269 LOC `src/k3_ternary_sram.rs` | 163 LOC `host_gaps/src/k3_ternary_sram.rs`
- `self_healing_infra`: 348 LOC `host_batchB/src/self_healing_infra.rs` | 348 LOC `host_fanout/src/self_healing_infra.rs` | 348 LOC `src/self_healing_infra.rs`
- `aura_spectrum`: 669 LOC `src/aura_spectrum.rs` | 291 LOC `host_council_server/tests/aura_spectrum.rs`
- `radix_trie_matcher`: 486 LOC `src/radix_trie_matcher.rs` | 429 LOC `host_small1/src/radix_trie_matcher.rs` | 19 LOC `host_tranche/src/radix_trie_matcher.rs`
- `coordination_protocol`: 301 LOC `host_pipeline23/src/coordination_protocol.rs` | 301 LOC `host_probe/src/coordination_protocol.rs` | 301 LOC `src/coordination_protocol.rs` | 16 LOC `host_tranche/src/coordination_protocol.rs`
- `zero_human_test_gen`: 448 LOC `host_small3/src/zero_human_test_gen.rs` | 448 LOC `src/zero_human_test_gen.rs`
- `semantic_knowledge_graph`: 294 LOC `src/semantic_knowledge_graph.rs` | 259 LOC `host_batchB/src/semantic_knowledge_graph.rs` | 259 LOC `host_fanout/src/semantic_knowledge_graph.rs` | 66 LOC `host_tranche/src/semantic_knowledge_graph.rs`
- `sub_atomic_kernel`: 196 LOC `host_batchB/src/sub_atomic_kernel.rs` | 196 LOC `host_fanout/src/sub_atomic_kernel.rs` | 196 LOC `host_intel/src/sub_atomic_kernel.rs` | 196 LOC `src/sub_atomic_kernel.rs` | 37 LOC `host_tranche/src/sub_atomic_kernel.rs`
- `digital_twin`: 345 LOC `src/digital_twin.rs` | 238 LOC `host_answer/src/digital_twin.rs` | 237 LOC `host_test_batch0/src/digital_twin.rs`
- `kernel_instructions`: 450 LOC `src/kernel_instructions.rs` | 351 LOC `host_small1/src/kernel_instructions.rs`
- `sram_pattern_computer`: 241 LOC `host_council_server/src/sram_pattern_computer.rs` | 198 LOC `src/sram_pattern_computer.rs` | 195 LOC `host_gaps/src/sram_pattern_computer.rs` | 90 LOC `host_tranche/src/sram_pattern_computer.rs` | 65 LOC `host_batch3/src/sram_pattern_computer.rs`
- `council`: 319 LOC `src/council.rs` | 232 LOC `host_answer/src/council.rs` | 231 LOC `host_pipeline1/src/council.rs`
- `autonomous_cadence`: 370 LOC `host_operate/src/autonomous_cadence.rs` | 370 LOC `src/autonomous_cadence.rs`
- `turbovec`: 245 LOC `host_council_server/src/turbovec.rs` | 242 LOC `host_test/src/turbovec.rs` | 241 LOC `src/turbovec.rs`
- `symbology_etymology_monad`: 236 LOC `host_batchB/src/symbology_etymology_monad.rs` | 236 LOC `host_fanout/src/symbology_etymology_monad.rs` | 236 LOC `src/symbology_etymology_monad.rs`
- `trm_integration`: 393 LOC `src/trm_integration.rs` | 314 LOC `host_small3/src/trm_integration.rs`
- `mcts_plan`: 340 LOC `host_mcts/src/mcts_plan.rs` | 340 LOC `src/mcts_plan.rs`
- `agent_runtime`: 160 LOC `host_answer/src/agent_runtime.rs` | 160 LOC `host_operate/src/agent_runtime.rs` | 160 LOC `host_pipeline1/src/agent_runtime.rs` | 160 LOC `src/agent_runtime.rs`
- `ddr_antibody`: 197 LOC `host_pipeline1/src/ddr_antibody.rs` | 197 LOC `src/ddr_antibody.rs` | 196 LOC `host_ddr/src/ddr_antibody.rs` | 19 LOC `host_tranche/src/ddr_antibody.rs`
- `skill_loader`: 303 LOC `src/skill_loader.rs` | 279 LOC `host_probe/src/skill_loader.rs`
- `skill_matrix_sync`: 282 LOC `host_batchB/src/skill_matrix_sync.rs` | 282 LOC `src/skill_matrix_sync.rs` | 16 LOC `host_tranche/src/skill_matrix_sync.rs`
- `task_arbiter`: 393 LOC `src/task_arbiter.rs` | 92 LOC `host_batch3/src/task_arbiter.rs` | 92 LOC `host_pipeline23/src/task_arbiter.rs`
- `star_matrix`: 283 LOC `host_test_batch0/src/star_matrix.rs` | 283 LOC `src/star_matrix.rs`
- `skill_validator`: 183 LOC `host_batchB/src/skill_validator.rs` | 183 LOC `host_fanout/src/skill_validator.rs` | 183 LOC `src/skill_validator.rs`
- `memory_mapped_ipc`: 274 LOC `host_gaps/src/memory_mapped_ipc.rs` | 274 LOC `src/memory_mapped_ipc.rs`
- `cognitive_load_balancer`: 262 LOC `host_probe/src/cognitive_load_balancer.rs` | 262 LOC `src/cognitive_load_balancer.rs` | 16 LOC `host_tranche/src/cognitive_load_balancer.rs`
- `small_diffusion_engine`: 263 LOC `host_batchB/src/small_diffusion_engine.rs` | 263 LOC `src/small_diffusion_engine.rs`
- `trm_brain`: 174 LOC `host_fanout/src/trm_brain.rs` | 174 LOC `host_intel/src/trm_brain.rs` | 174 LOC `src/trm_brain.rs`
- `voltage_node_engine`: 238 LOC `host_fanout/src/voltage_node_engine.rs` | 238 LOC `src/voltage_node_engine.rs`
- `thz_bonsai_gateway`: 222 LOC `host_batchB/src/thz_bonsai_gateway.rs` | 222 LOC `src/thz_bonsai_gateway.rs`
- `trm_7m_optimized`: 218 LOC `host_batchB/src/trm_7m_optimized.rs` | 218 LOC `src/trm_7m_optimized.rs`
- `agent_mailbox`: 205 LOC `host_fanout/src/agent_mailbox.rs` | 205 LOC `src/agent_mailbox.rs`
- `tool_forge`: 190 LOC `host_batchB/src/tool_forge.rs` | 190 LOC `src/tool_forge.rs`
- `epistemology_core`: 187 LOC `host_vep/src/epistemology_core.rs` | 187 LOC `src/epistemology_core.rs`
- `holographic_fabric`: 180 LOC `host_holo/src/holographic_fabric.rs` | 180 LOC `src/holographic_fabric.rs`
- `module_registry`: 275 LOC `src/module_registry.rs` | 80 LOC `host_registry/src/module_registry.rs`
- `expert_registry`: 182 LOC `src/expert_registry.rs` | 134 LOC `host_small1/src/expert_registry.rs` | 29 LOC `host_tranche/src/expert_registry.rs`
- `telemetry_fabric`: 172 LOC `host_batchB/src/telemetry_fabric.rs` | 172 LOC `src/telemetry_fabric.rs`
- `star_matrix_lattice`: 196 LOC `src/star_matrix_lattice.rs` | 48 LOC `host_tranche/src/star_matrix_lattice.rs`
- `cosmos_bridge`: 207 LOC `host_council_server/src/cosmos_bridge.rs` | 23 LOC `src/cosmos_bridge.rs`
- `float_math`: 158 LOC `src/float_math.rs` | 14 LOC `host_test/src/float_math.rs`

`trm7m` verified in full: the two copies differ in **36 lines** — comment encoding (em-dash, `≈`) plus each crate's own
`include_bytes!` path to `assets/trm7m_weights.bin`. Same behaviour, same commit `04f74f4`. Do not "fix" this by
deleting a copy, because each crate compiles its own; the cheap guard is a CI comparison of same-named modules, which
turns silent drift into a failed check.

## Per-class recommendation

| class | action | why |
|---|---|---|
| `SERVICE` | leave | already reachable; the routes exist and are tested |
| `ENTRYPOINT` | leave | deleting a `[[bin]]` target breaks `cargo build` |
| `UNEXPOSED` | leave by default; expose on demand | surface is a liability; wire when a client needs it, with a test |
| `TOOL_SIDE` | leave | benches and parity harnesses are how measurements get made |
| `ORPHAN` | none to act on | zero exist |

Machine-readable: `data/module_decisions.json` (465 rows, one decision each). Raw measurement:
`data/kernel_modules_2026-12-06.json`.

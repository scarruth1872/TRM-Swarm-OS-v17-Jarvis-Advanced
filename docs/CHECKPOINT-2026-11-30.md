# Checkpoint — 2026-11-30 (end-to-end state)

Tag: `checkpoint-2026-11-30-endtoend`. Machine-readable: `evidence/CHECKPOINT-2026-11-30-endtoend.json`, written by
reading the running platform rather than from notes.

## What is captured

| field | value | where it comes from |
|---|---|---|
| commit | `bfccc24` — *G306: the platform now reports whether its own corpus is stale, and whether a route is really served* | `git rev-parse HEAD` |
| build commit served by the binary | `bfccc24` (no `+dirty`) | `GET /system` → `build_commit` |
| index in use | read from the platform, not typed here: `GET /system` → `evidence_index` (v8 / 3,027 chunks when this was written; the endpoint is authoritative) | `GET /system` |
| corpus staleness | `docs_newer_than_index: 0`, `stale: false`, `reload_required: false` | `GET /system` → `evidence_index` |
| end-to-end test | **16/16 arms** (`tools/e2e_platform_test.py`) | `GET /reason/suite`, `/reading/suite`, `/kv/suite` |
| live crate modules | 44 declared / 44 files / **0 orphaned** | `trm_uefi_kernel/host_council_server/build.rs` counters |
| kernel crate modules | 223 files / 223 reached by the declaration graph / **0 orphaned** | `build.rs` transitive walk |
| voltage | `v_core` 1.472 V, `v_gpu` 1.158 V, `v_soc` 1.025 V, 3800 MHz | HWiNFO64 SM2 via `GET /system` |

The `+dirty` suffix is absent because the binary was rebuilt **after** the commit, from committed source only. The
label's rule is in `trm_uefi_kernel/host_council_server/build.rs`: tracked modifications inside the crate set it, and
unrelated edits elsewhere do not.

## What changed since `checkpoint-domain1-2026-11-28`

- **Module counts are counted, not typed.** `/system` reported `170` as a hardcoded literal; `build.rs` now counts
  declarations and files, and the number carries its denominator (`real_modules_count` 44 with
  `module_files_orphaned` 0).
- **Orphan counts are transitive.** A depth-1 scan reported 81 kernel orphans; the declaration graph (main.rs →
  `modmap_all` → 165 `#[path]` modules) reaches all 223, so the true figure is 0 in that crate and 39 across all
  crates (37 tool-only, 1 wiring gap, 1 unreferenced).
- **`/kv/report` (task 600) exists.** It was advertised as `present` while answering `NOT_FOUND`; the router had no
  branch. Suite status is now derived from the router source (`served.rs`, `TRM_ROUTES`) so that cannot recur.
- **The corpus reports its own freshness**, and discovers the highest `vN` index instead of a hardcoded list.
- **Tasks 571–600 are harnessed**: 26 harnesses, 26 pass, 0 fail (`tools/run_571_600.sh`).

## Known open items (deliberately not closed)

1. **574 analogical reasoning is at parity, not capability.** Gated at `min_cosine 0.95` it scores +0.23 % against
   zero-delta; ungated it was −17.09 %. The threshold was chosen on the folds it is scored on. Recorded in
   `docs/TASKS-571-600-RUN-2026-11-30.md`.

   > **Errata 2026-12-03:** the +0.23 % is in-sample — measured on the folds the 0.95 threshold was selected on (`docs/EVAL-574-HELDOUT-2026-12-03.md`). Held out over 5 Murcko-scaffold folds it is **−0.53 %** (95 % CI [−1.14 %, −0.12 %]), so the parity reading does not survive either (`docs/EVAL-574-HELDOUT-2026-12-03.md`).
2. **591 still abstains on 10 of 27 claims, 3 of them true.** Calibration where it answers is good (Brier 0.0604).
3. **Six kernel files are never referenced** — `dram_pattern_computer` plus five in `host_test`. Not deleted: four sit
   in a crate whose purpose is holding experiments.
4. **37 converter artifacts live in `src/`**, which is why they read as orphans. Moving them is its own job.
5. **`module_registry.json` (repo root) still claims 179/192** and is retained as `superseded_claim` rather than rewritten.
6. **30 uncommitted paths** exist in the tree that this checkpoint did not touch (runtime state such as
   `data/kanban_board.json`, `data/ddr_scan_state.json`, and a deletion under `host_tranche`). They are listed in the
   JSON snapshot's `git_dirty_paths` count and are not part of the checkpoint.

## Restore

```
git checkout checkpoint-2026-11-30-endtoend
cd trm_uefi_kernel/host_council_server && cargo build --release
# the index is not committed (50 MB class, same as v1–v5); rebuild it:
python tools/build_council_index.py --out v6   # requires the embedder on :8593
```

The index blob is deliberately untracked — every version back to v1 has been. `/system`'s `evidence_index` block reports
which file the running process actually loaded, so a missing or older index is visible rather than assumed.

## State at checkpoint time

- `tools/e2e_platform_test.py` — 16/16 arms, including the fail-correctly arm (withhold one premise → UNKNOWN).
- `tools/run_571_600.sh` — 26 harnesses for tasks 571–600, all pass.
- Council: proposal 2649 ran end to end in 5 s with 14 deliberations, phase REJECTED, and its deliberations carry a
  real timestamp (`2026-12-01 02:14:25`) from `trm_uefi_kernel/host_council_server/src/main.rs` rather than the literal
  every earlier record carries.

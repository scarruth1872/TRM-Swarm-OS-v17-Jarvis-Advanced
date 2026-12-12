# theta_ws — Complex Task Suite

`tests/complex_tasks.rs` encodes hard pass criteria beyond unit tests. Each
task group is a scenario with a verdict, not a smoke test.

| Task | Scenario | Pass criterion | Found |
|---|---|---|---|
| 1 | Distillation algebraic identities | Copy=teacher; TaskVector λ∈{0,1} endpoints exact; Slerp endpoints; ScaleAlign self-identity | — |
| 2 | Adversarial inputs | Empty teacher, shape mismatches, NaN/inf weights, zero vectors: no panics, graceful skips, clear reports | ScaleAlign is cross-shape by design (stats are scalars) — documented |
| 3 | Refinement invariants | Determinism (same seed → identical output); loss never increases; finite on valid input; **empty latent rejected, not NaN-divided**; exactly one position required | **2 bugs fixed**: cycle_loss NaN-divided on empty latent; confusing error on multi-position input |
| 4 | Clustering invariants | k=1 degenerate; determinism; k>n points; ragged input rejected; single point | — |
| 5 | Loader edge cases | Blank lines, CRLF, `#` comments skipped; missing floats → error | **1 bug fixed**: loader rejected `#` comment lines |
| 6 | Safetensors odd shapes | Scalar/1D/3D round-trip incl. empty shape | — |
| 7 | Manifest garbage | Unknown roles, missing paths, comments, case-insensitivity | — |

Run: `cargo test --test complex_tasks` (theta_ws crate).

Bugs the suite caught in the first run (all fixed, commit history):
1. `cycle_loss` divided by `z.len()` without an empty guard → NaN loss /
   downstream debug_assert panic on empty latents.
2. `cycle_loss` propagated decode's confusing "length mismatch" error when
   given multi-position input for a single-latent refinement; now validates
   `positions.len() == 1` with a clear message.
3. `load_embeddings` treated `#` lines as data (manifest format allows
   comments; the loader now matches).

Non-bugs clarified by the suite:
- `ScaleAlign` intentionally works across shape mismatches (distribution
  statistics are scalars); element-wise strategies (Copy/TaskVector/Slerp)
  skip mismatches and preserve the student layer.
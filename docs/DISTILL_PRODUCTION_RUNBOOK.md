# DISTILL PRODUCTION RUNBOOK — post-reboot, on metal

Status 2026-12-14: **executed end-to-end on metal** — see `docs/CHECKPOINT-2026-12-12.md` §9. Student
generated on the real theta-200M teacher; real cycle-consistency eval (`theta_ws/examples/eval_variant.rs`)
replaced the hash scorer; council enacted the top 2 unanimously (14/0). A cross-platform bug in
`run_external_eval` (hardcoded `/tmp` variant path) was fixed first (commit `1b79d9b`). The metal run used
`F:\swarm_v2_rust_kernel` (clean sibling of `F:\theta_ws`), leaving the diverged F: install untouched.

Status 2026-12-12: everything below is pre-validated in the cloud sandbox against the real `theta-200M`
checkpoint. What remains is metal-side: real checkpoint pairs, real external eval, platform up. This doc is the
turnkey path once the box returns from the BIOS-3636 reboot (`docs/CHECKPOINT-2026-12-12.md`).

---

## 1. What is already proven (cloud, real weights)

- **Council hook end-to-end on real `theta-200M` weights**: 8 combos enumerated, top 2 voted 14/0 ENACTED,
  valid 865 MB safetensors written (157 tensors each).
- **External eval override proven 2026-12-12**: with `--eval "python3 /tmp/fake_eval.py {variant}"` (hash-derived
  scores), the external score re-ranked the variants and a **different** variant was enacted than under the
  proxy alone (copy @ ext 0.943 vs task-vector @ proxy 1.000). The proxy saturates at 1.000 on several combos —
  the external eval is the tie-breaker it was built for. The command's **last stdout float** is the score;
  `{variant}` is substituted with the variant file path.
- **Memory-safe**: streaming two-pass proposal (score all combos without retaining weights; peak = one variant).
  The 865 MB student/teacher pair fits the 7.8 GB sandbox; metal has 32 GB.

## 2. Production manifest template

Save as e.g. `F:\Development sites\TRM-Swarm-OS-v2\config\distill_manifest.txt`:

    # teacher <path>   — the weight set to learn from (any safetensors dir/file with model weights)
    # student <path>   — the weight set being improved
    # '#' comments allowed; roles are case-insensitive
    teacher <TEACHER_CHECKPOINT_PATH>
    student <STUDENT_CHECKPOINT_PATH>

Notes for choosing the pair on metal:

- Names are **fuzzy-matched** between teacher and student; shapes must line up per matched name, except
  ScaleAlign, which is cross-shape by design (its stats are scalars).
- The platform's LLM checkpoints (Bonsai family etc.) are weight sets like any other — the hook does not care
  that they are not theta-family. A perturbed copy of a checkpoint makes a valid student (see
  `theta_ws/examples/make_student.rs`, deterministic LCG noise relative to tensor RMS).
- 865 MB-class artifacts are normal; enactment writes full safetensors.

Run:

    cd F:\Development sites\TRM-Swarm-OS-v2\swarm_v2_rust_kernel
    cargo run --release -- distill -m ..\config\distill_manifest.txt --top 2 --eval "<REAL_EVAL_CMD> {variant}"

`--eval` is optional; without it the proxy scorer ranks (0.6·teacher-alignment + 0.4·student-preservation).
`--lambdas 0.25,0.5,0.75` and `--top N` tune the combo space and how many variants reach the council vote.

## 3. Real external eval

Replace the hash-based test scorer with whatever the platform can actually measure. Contract: **print one float
(last float wins) per variant; `{variant}` is replaced by the variant path.** Examples:

- a downstream task metric script (accuracy/F1 on a held-out set)
- `python tools/eval_variant.py {variant}` — write this if a real metric harness is wanted
- any executable; quoting rules follow the shell of the invoking console

## 4. Getting theta_ws onto metal (integration plan)

**Updated 2026-12-12: the whole arc is merged into `main`** (fast-forward `04f74f4..e57361a` — `main` was an
ancestor of the cloud branch, no divergence). Primary path on metal, after dealing with the install's local
state (it carries local-only commits and uncommitted changes — commit or stash them first):

    git fetch origin
    git merge origin/main        # theta_ws/ is additive; kernel files may conflict with local edits

The F: install's HEAD (`117fd12`) is **local-only** — it exists on no remote branch (checked 2026-12-12), so
the merge above reconciles two histories, not one. If the kernel-file conflicts are messy, fall back to the
clean options:

1. **Copy the self-contained crate**: `theta_ws/` has no dependencies beyond the Rust std and is
   self-validating. Copy the directory **excluding `target/`** (source is a few MB; the 160 MB on disk is build
   artifacts), then `cargo test` inside it on metal.
2. **Cherry-pick the kernel hook** separately: the council integration touches exactly
   `swarm_v2_rust_kernel/{Cargo.toml, Cargo.lock, src/cli.rs, src/lib.rs, src/main.rs, src/weight_space.rs}`
   (`weight_space.rs` is new; the rest are small diffs). Apply by hand if a cherry-pick conflicts, or take the
   main versions wholesale after diffing.

Do **not** hard-reset the F: install; it carries local changes (checked 2026-12-12).

Everything is on `origin/main` at `e57361a` and on the cloud branch
`room/research-weightspacelabs-theta-3b-for-th-292d`.

## 5. Post-reboot sequence

1. Platform up (`START_TRM_PLATFORM.bat`, elevated) — see `docs/CHECKPOINT-2026-12-12.md` §4.
2. ~~`cd theta_ws && cargo test`~~ **DONE on metal 2026-12-14**: 39/39 passed at `F:\theta_ws` (see
   `docs/CHECKPOINT-2026-12-12.md` §8).
3. ~~Re-download theta-200M for on-metal validation~~ **DONE on metal 2026-12-14**: checkpoint at
   `F:\theta_ws\model.safetensors` (SHA-256 verified against the cloud copy); `validate_200m` **PASSES**
   (ENCODE 4e-6 / DECODE 8e-6 / cosine 1.0). The 3-key fixture generator is committed as
   `tools/make_ref_out.py` (window semantics — see `theta_ws/REVERSE_ENGINEERING.md` §3); regenerate any
   time with `python3 tools/make_ref_out.py <MODEL_DIR>`.
4. Write the production manifest (§2) with real checkpoint paths; run distill with the real eval (§3).
5. Compare enacted variants against the cloud baseline (task-vector λ=0.25 under proxy; copy under the test
   external eval) — a different winner on metal with a real eval is the expected, desired outcome.

## 6. Cross-scale clustering result (2026-12-12, new)

The 50k-model populations of **all three** theta scales were clustered with the same pipeline
(`tools/parquet_to_lines.py` + `cluster_population`, k=8, k-means++ + unit normalization):

| Population | Time | Families recovered |
|---|---|---|
| theta-200M | 0.8 s | BERT/distilbert, Qwen2/3, ViT, T5/ResNet, 98.5 %-vision |
| theta-1B | 0.8 s | vit/t5/resnet, bert/qwen3/distilbert, qwen2/llama, llama/whisper, florence2/detr |
| theta-3B | 0.7 s | bert/qwen3/distilbert, qwen2/llama, vision-enc-dec/vit, florence2, vit/wav2vec2, gpt2/llama, resnet/t5 |

**Finding: the 128-d latent carries family identity scale-invariantly** — the same model families separate the
populations at 200M, 1B, and 3B. Practical consequence: cluster assignments transfer across scales; a centroid
learned on one population is a usable seed/initializer for another (not yet tested — recorded as a hypothesis).
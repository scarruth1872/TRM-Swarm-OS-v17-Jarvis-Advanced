# Does the platform know itself? — and what the modules actually measure (2026-11-30)

Two questions: can the platform state true things about itself, and how fast are the modules just built. The first
answer was no, and the second is precise.

---

# PART 1 — Self-knowledge

## 1.1 Three numbers, none of them a measurement

`GET /system` reported:

```json
"real_modules_count": 170
```

That value was a **hardcoded literal** at `main.rs:5501` — it could not change when the code changed. Beside it:

| source | kernel modules claimed |
|---|---|
| `/system` (`real_modules_count`) | **170** (literal) |
| `module_registry.json` | **179** |
| disk audit: claimed modules whose file is declared via `mod` | **105 of 179** |
| the live binary's own crate | **43 files, 43 declared, 0 orphaned** |
| the no_std kernel crate | **223 files, 142 declared, 81 orphaned** |

Article 119 already recorded the same failure at a smaller scale ("the count is wrong in four places at once"). It was
never fixed at the source: the *reporting* was wrong, not just the article.

## 1.2 The fix: compute it, and show the denominator

`build.rs` now counts, at compile time:

| env var | meaning | value |
|---|---|---|
| `TRM_MODULES_DECLARED` | `mod X;` in this crate's `trm_uefi_kernel/src/main.rs` | **43** |
| `TRM_MODULE_FILES` | `.rs` files on disk in this crate | **43** |
| `TRM_MODULES_ORPHANED` | files never declared (never compiled) | **0** |
| `TRM_MODULES_INLINE` | inline `mod name { }` blocks | 5 |
| `TRM_KERNEL_DECLARED` | declarations in the no_std kernel crate root | **142** |
| `TRM_KERNEL_FILES` | files in that crate | **223** |
| `TRM_KERNEL_ORPHANED` | files there never compiled | **81** *(superseded: a depth-1 count — the true figure is 0, see §3.1)* |

`/system` now serves all of them, plus `real_modules_count_source: "build.rs: `mod X;` declarations in the crate's main.rs
(not a literal)"`, produced by `trm_uefi_kernel/host_council_server/build.rs`. Verified live after deploy:

```json
"real_modules_count": 43, "module_files_on_disk": 43, "module_files_orphaned": 0,
"kernel_crate_module_files": 223, "kernel_crate_modules_declared": 142, "kernel_crate_modules_orphaned": 81
```

Three templated agent strings that asserted "170 bare-metal modules" now point at `/system` instead of carrying a number
that drifts (a `concat!(env!())` substitution inside a string literal does not compile — that mistake was made and
reverted here).

## 1.3 Three defects in my own checker, found by running it

1. **Crate keys used Windows separators**, so the live-crate lookup silently returned `None` and the report printed
   `files None declared None orphans None` — a missing measurement dressed as a pass.
2. **Only 4 crate roots were scanned.** The tree has 48 crates; a module declared in another crate's root is compiled
   and invoked, so scanning two roots inflated orphans (81 → 74 claimed, wrongly).
3. **`declared`/`files` were added across `main.rs` and `lib.rs`**, double-counting every shared module — the build
   printed 266 declarations against 223 files, which is nonsense on its face.

After fixing all three, the Python checker and the Rust build script agree independently: **81 orphaned kernel files,
0 in the live crate.** Two implementations agreeing is the only reason to believe either.

## 1.4 What is still false and stays visible

`module_registry.json` still claims 179 kernel modules and 192 platform modules. It is a generated artifact and was
**not** rewritten: 74 of its kernel entries are files no crate root declares, and 105 of its 192 platform entries are
never imported. Regenerating it is a separate job; leaving the false claim in place while `/system` tells the truth is
the honest intermediate state, and the gap is now measurable on demand:

```
python tools/platform_selfcheck.py   ->  evidence/PLATFORM_SELFCHECK.json
```

---

# PART 2 — Module benchmarks

## 2.1 The packed linear layer, single vector

| arm | median (3 runs) | vs oracle | sign flips |
|---|---|---|---|
| CPU | 11,430 us / layer pair | 9.352e-7 | 0/1408 |
| GPU (RX 6700 XT, Vulkan) | **1.727 ms** / layer pair | 9.352e-7 | 0/1408 |
| GPU vs CPU | — | **0.000e0** | 0/1408 |

## 2.2 Batched — the shape that decides whether any of this is usable

One dispatch per layer pair for the whole batch (`gemv_batch`), no per-item submit or readback:

| items | ms / layer pair | vectors/s | full-model est. |
|---|---|---|---|
| 1 | 1.783 | 561 | **834.5 ms/token** |
| 8 | 1.871 | 4,277 | 109.4 ms/token |
| 32 | 2.728 | 11,730 | 39.9 ms/token |
| 128 | **2.855** | **44,837** | **10.4 ms/token** |

**128 vectors cost 1.6x the wall time of one vector** — 80x the throughput — and parity against the batch-1 result is
**exactly 0.0 with 0 sign flips at every size.** That confirms the earlier reading: the batch-1 figure was measuring
dispatch overhead, not arithmetic.

## 2.3 The two brakes, stated plainly

1. **At batch 1 this kernel is slower than the model it would replace.** 834 ms/token against the incumbent
   gpt-oss-20b at MXFP4 (~21 ms/token, 47 tok/s). Sub-1-bit packing pays only when batched; singly it loses to a
   straightforward 4-bit runtime.
2. **Batching needs shared routing.** The 468 layer-pair figure assumes the tokens in the batch take the same expert
   path. Fourteen agents routed to fourteen different experts cannot share a dispatch, so the 10.4 ms/token is a
   *ceiling for tokens that route alike*, not a claim about the 14-agent council. Per expert the batch is only as large
   as the number of tokens that chose it.

Neither brake is fatal — they say where to aim. The sub-1-bit path is attractive for throughput on many tokens through
one expert, which is exactly the shape of a single agent generating, not of a council of fourteen deliberating at once.

---

# PART 3 — The registry is now derived, and my "81 orphans" was wrong

## 3.1 The number I shipped was an artifact of a depth-1 checker

Part 1 reported **81 orphaned kernel files** and put it in `/system`. It was wrong. The real cause was found by reading
the code instead of trusting the count:

```
trm_uefi_kernel/src/main.rs:91     mod modmap_all;
trm_uefi_kernel/src/modmap_all.rs  165 x { #[path = "x.rs"] pub mod x; }
```

The declaration graph is **transitive**. A file is compiled if the graph reaches it — through `modmap_all.rs`, through
`#[path]` indirection, through nested `mod` declarations. A checker that only scans the crate root's `mod` lines calls
all 165 of those orphans. Both of my implementations did exactly that.

**Consequence, and the lesson: the Python checker and the Rust build script agreeing on "81" was not corroboration.**
They shared the same model, so they shared the bug. Two implementations agreeing is evidence they were written the same
way, not evidence they are right. The disproof came from grep, not from either checker.

Correction to what Part 1 §1.3 said: "two implementations agreeing is the only reason to believe either" is wrong. Two
implementations agreeing *on a model nobody has checked* is the reason to go read the code.

## 3.2 Re-measured with a transitive closure (`tools/registry_derive.py`)

`tools/registry_derive.py` now walks the declaration graph from every crate root, following `#[path]` and nested
`mod`s, and `build.rs` does the same in Rust:

| scope | files | compiled | orphaned |
|---|---|---|---|
| all kernel crates | **407** | **363 (89 %)** | **44 (11 %)** |
| the no_std kernel crate | 223 | **223** | **0** |
| the live host crate | 43 | 43 | 0 |

`/system` now reports `kernel_crate_module_files: 223, declared: 223, orphaned: 0` — verified live against the counters `trm_uefi_kernel/host_council_server/build.rs` emits.

## 3.3 The 44 orphans, classified (the actual decision input)

| class | count | meaning |
|---|---|---|
| `REFERENCED_IN_CODE` | **1** | same-crate code names it, no declaration compiles it — a real wiring gap |
| `REFERENCED_IN_TOOL` | **37** | only Python/tooling mentions it — conversion and one-off tools, not kernel modules |
| `NEVER_REFERENCED` | **6** | nothing anywhere names it — dead weight |

The six that nothing references:

```
trm_uefi_kernel/host_fanout/src/dram_pattern_computer.rs
trm_uefi_kernel/host_test/src/arc_object_sram.rs
trm_uefi_kernel/host_test/src/fast_path_sram_bench.rs
trm_uefi_kernel/host_test/src/float_math.rs
trm_uefi_kernel/host_test/src/harness_gate.rs
trm_uefi_kernel/host_test/src/k3_head_bench.rs
```

The one wiring gap is `trm_uefi_kernel/host_answer/src/time.rs`: that crate root carries an **inline `mod time { }`**, which shadows the
file beside it. The file is dead, but the decision is not "delete" — it is "which one wins".

## 3.4 The decision this supports

1. **Adopt `evidence/MODULE_REGISTRY_DERIVED.json` as the registry.** Every entry carries the measurement that produced
   it; `module_registry.json` is retained as `superseded_claim` with its numbers and a note that it is not a
   measurement. Nothing is deleted — the false record stays visible, as the standing rule requires.
2. **Do not delete the 6.** They are dead by measurement, but removal is a separate change with its own review, and
   four of the six sit in `host_test` — a crate whose purpose is to hold experiments that are not always wired.
3. **Fix `trm_uefi_kernel/host_answer/src/time.rs` by deleting the file, not the inline module**, since the inline one is what the
   crate actually uses. That is a one-line call and it is the only `REFERENCED_IN_CODE` case.
4. **The 37 tool-only files are not orphans in the sense that matters** — they are converter artifacts that live in the
   kernel tree. They should move out of `src/`, which is why they look dead; moving them is a separate job.

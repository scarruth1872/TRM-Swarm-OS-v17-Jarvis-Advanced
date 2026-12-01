# The six files, run for real; four tiers measured as one — `trm_uefi_kernel/tools/substrate_bench/src/main.rs`

Source for every figure: `trm_uefi_kernel/tools/substrate_bench/src/main.rs`, or the harness named on the line.

Every number below comes from `trm_uefi_kernel/tools/substrate_bench/src/main.rs` or from the harness named beside it.

## 1. The six "never referenced" files: five are live, and I was wrong about four

My classifier said these six were referenced nowhere. Reading the code and the `Cargo.toml` showed the third
compilation unit I had ignored: **declared targets**.

| file | verdict | evidence |
|---|---|---|
| `trm_uefi_kernel/host_test/src/fast_path_sram_bench.rs` | **LIVE** — `[[bin]]` target | ran; full report below |
| `trm_uefi_kernel/host_test/src/arc_object_sram.rs` | **LIVE** — `[[bin]]` target | ran; 722 lines of ARC/CAM measurement |
| `trm_uefi_kernel/host_test/src/harness_gate.rs` | **LIVE** — `[[bin]]` target | ran; real-embedding gate 3/4 |
| `trm_uefi_kernel/host_test/src/k3_head_bench.rs` | **LIVE** — `[[bin]]` target | builds, **panics at runtime** |
| `trm_uefi_kernel/host_test/src/float_math.rs` | **LIVE** — `#[path]` shim | `harness_gate.rs` includes it by path; the kernel imports it because bare metal has no `f32::exp` |
| `trm_uefi_kernel/host_fanout/src/dram_pattern_computer.rs` | **ORPHANED** | no `mod`, no target, no path include; the only true orphan of the six |

Re-measured with Cargo.toml targets seeding the walk (`tools/registry_derive.py`): **407 files, 368 compiled (90 %), 39 orphaned** — of which 37 are
tool-only converter artifacts and exactly **one** is referenced nowhere (`dram_pattern_computer`).

## 2. What running them found

**`k3_head_bench` — panics on a stale constant.** `assertion left == right failed: Shield params 522027` (blob) vs
`128811` (expected). 128,811 is the *core* parameter count without the embedding table; the blob carries 522,027. The
bench has been unable to run since embedding tables were added to the heads. It is a one-line fix and a real defect:
the platform's own gate bench is broken.

**`harness_gate` — works, 3/4, with two symptoms.** `experts 64 resident 64`; classifications OK / OK / MISS / OK. But
every line reports `cam=None`, i.e. the SRAM CAM path returns nothing and the decision falls back to cosine, and the run
prints `buffer overflow in c`. A gate that silently degrades to its fallback is the kind of thing that reads as working
until you look at which path answered.

**`fast_path_sram_bench` — reproduces the platform's own figures.** K3 state reduction 130.13 ns; SRAM CAM associative
lookup 307.69 ns; Hopfield recall 6,786.78 ns; 79.86 % hit rate under 80 % recurring traffic; 44.78 us latency; 22,331
tasks/s (4.51x a naive SSM evaluation). These are now *measured by running the binary* `trm_uefi_kernel/host_test/src/fast_path_sram_bench.rs`, not quoted from an article.

**`arc_object_sram` — an honest negative.** 29 scored tasks, 107/320 objects determined, RULE cell 0.8072 against CTRL1
(copy input) 0.8032 and CTRL2 0.2312 — and the bench itself prints **`LIFT cell vs CTRL1 -0.0004`**. The ARC mechanism
does not beat the trivial control. The file is doing exactly what a measurement should: reporting that its idea lost.

## 3. The four tiers as one

`trm_uefi_kernel/tools/substrate_bench`, std-only. Solo, then all at once with the GPU running too.

| tier | solo (best of 3) | concurrent | retention |
|---|---|---|---|
| CPU (scalar f64 FMA loop) | 1.24–1.25 GFLOP/s | **1.13–1.14** | **91 %** |
| RAM (512 MB copy, read+write) | 13.45 GB/s | **12.16–12.73** | **90–95 %** |
| NVMe (buffered seq read, 1 GB) | 4.68 GB/s | **3.36–3.88** | **72–83 %** |
| GPU (packed GEMV, Vulkan) | 1.727 ms / pair | **1.511–1.869 ms** | **unaffected** |
| parity under load | — | **0.000e0, 0 sign flips** | correctness holds |

Cross-check that the load was real: `cpu_percent` read 12–14 % throughout, which is exactly 3 busy threads out of 24
logical CPUs. The sampler was not measuring an idle machine.

**The rails did not move**: `v_core 1.472 V`, `v_gpu 1.158 V`, `v_soc 1.025 V` — byte-identical at idle and under load,
with the clock pinned at 3800 MHz. That is not a measurement failure, it is the box: **VCORE is fixed by the overclock**
(VID 1.09 vs SVI2 1.29 asymmetry), so there is no Vdroop mechanism for load to modulate. On this machine the voltage
doctrine can confirm stability but **cannot** show load-induced droop — and a "harmony 0.9832" style number computed
from these rails would be measuring a constant.

## 4. Four defects in my own harness, found by running it

1. **`[0-9.]*` matches zero digits.** The rails block appears twice in the JSON (`"v_core":"Vcore"` label, then the
   numeric one); the label matched with an empty value and `head -1` took it, printing `NA`. Requiring one digit fixed
   it. The failure mode was an honest null, which is the right way for a parser to fail.
2. **MSYS `/tmp` is invisible to native Python.** The orchestrator wrote `a scratch path under MSYS /tmp` and the Windows python read
   `C:\tmp\sys.json`. Anything a native tool must read goes under `$LOCALAPPDATA` or the repo.
3. **A 2 s HTTP timeout is too short for `/system` under full load** — every sample silently timed out and the first
   run collected zero rails. Under contention the sampler needs 10 s+.
4. **Two of my own metrics were wrong in the flattering direction**: the RAM copy counted only the read (a copy moves
   twice the bytes), and the CPU leg stepped through memory by 8, defeating vectorisation. Both were fixed before any
   ratio was reported.

## 5. What this says about "all is one"

Measured by `trm_uefi_kernel/tools/substrate_bench/src/main.rs`, the substrate does behave as one system: three tiers contending hold 90 %+ of their solo throughput, the GPU
is untouched, and numerical parity is exact while everything else is saturated. The weakest coupling is storage
(72–83 %), which is where any concurrent pipeline will bottleneck first. The voltage tier is the one that cannot
contribute a load signal on this hardware, so it belongs in the report as a *stability* check, not as a coherence score.

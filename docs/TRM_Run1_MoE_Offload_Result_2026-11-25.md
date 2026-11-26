# Run #1 result: hybrid MoE offload — parses and agrees, but LOSES on latency

**2026-11-25.** Pre-registered in `docs/run1_moe_offload_prereg_2026-11-25.json` before measurement: parse
≥13/14, 100% phase agreement with the CPU baseline, full deliberation under 25 s.

Config tested: same GGUF, `-ngl 999 --n-cpu-moe 10 --cache-reuse 256 -c 16384 -fa on --jinja
--chat-template-kwargs reasoning_effort=low -ub 256 -t 12 -fit off`.

## Gates

| gate | result | evidence |
|---|---|---|
| parse ≥13/14 | **PASS** | `parsed=14/14 failed=0` on a live proposal |
| 100% phase agreement | **PASS** | REJECTED vs baseline REJECTED (tally moved A1/R12/Ab1 → A0/R14/Ab0) |
| < 25 s deliberation | **FAIL** | ~140 s of prefill alone before decode begins |

## Why it failed — measured, from llama.cpp's own log

| | CPU baseline `:8587` | hybrid `--n-cpu-moe 10` |
|---|---|---|
| prefill | **~350 tok/s** (`1706 tok / 4.88 s`) | **183–196 tok/s** |
| decode | ~10 tok/s | **26.5 tok/s** |
| prefill for one 1.8 k-token vote | ~5 s | **~10 s** |
| prefill × 14 agents | ~68 s | **~140 s** |

Decode is **2.6× faster**; prefill is **1.9× slower**. This workload is prefill-dominated — 1.2–2.3 k prompt
tokens against 155–256 output tokens per agent — so the placement change is a net loss. The stall is not
"weights crawling 14 times"; it is **1.8 k tokens of invariant prompt re-ingested 14 times**, and moving
experts to the CPU made each ingestion slower.

## Two flag claims that did not hold

1. **`--cache-reuse 256` is disabled by this build**: `cache_reuse is not supported by this context, it will be
   disabled`. The expected 2–3× from shared-prefix reuse did not occur. What did occur is llama.cpp's own LCP
   slot reuse: `sim_best = 0.418, f_keep = 0.365` — about a third of the prefix.
2. **`--fit off` plus explicit `-ngl 999` blocks auto-sizing**: an attempt at a fit-based split aborted with
   `failed to fit params to free device memory: n_gpu_layers already set by user to 999, abort`.

An extra flag earned its keep: **`--jinja`**. On the CPU arm, a 200-token call returned empty content (the
reasoning channel ate the budget); the jinja arm finished in 82–97 tokens with valid JSON. Template fidelity
matters as much as placement.

## Incidental findings, both real

- **`tools/tailnet_bridge.py` (Python, pid 78884) has held `:8022` since 2026-11-21** alongside the kernel —
  two listeners on the council port. A manual kernel start then panicked
  `AddrInUse` at `main.rs:7725`. Not killed: it is not mine to stop without a decision on the tailnet bridge.
- **Memory hazard**: three 20B-class servers resident took free RAM to **1.0 GB**. Recovered to 17.2 GB after
  killing the extras, then 5.4 GB once the CPU arm reloaded. Never run two vote models on this box.
- The manually-started kernel loaded a **different ledger** (441 proposals vs 1,620) — the CWD-relative ledger
  footgun again.

## What the numbers say to do instead

The 14× prefill is the target, not the weights' address:

1. **Batched single vote call** — one prompt containing all 14 agent directives, one prefill, 14 verdicts out.
   With the hybrid's decode (26.5 tok/s) and one 1.8 k prefill: ~10 s + ~42 s ≈ **50 s**; on CPU roughly the
   same shape. This changes vote independence, so it needs its own gate.
2. **Shrink the invariant block** — axioms + ladder + charge currently cost ~1.8 k tokens per agent. Trimming
   to ~400 tokens cuts prefill ~4.5× on either arm, with no model change.
3. Hybrid offload is the right move **for decode-bound work** (single long explanations) and the wrong move for
   prefill-bound fan-out, as measured.

Platform restored: kernel HEALTHY (`23b6f3d`), `:8587` CPU arm serving, `:8593` up, hybrid stopped.

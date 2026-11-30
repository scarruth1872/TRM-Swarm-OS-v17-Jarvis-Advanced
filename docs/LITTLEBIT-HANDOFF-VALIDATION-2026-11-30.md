# LittleBit sub-1-bit handoff — validation, 2026-11-30

**Verdict: the compression technique is coherent and the shader math is correct; the document's three central
motivations are not.** One mechanism is refuted by this platform's own measurement, one goal is arithmetically
impossible, and one gate cannot be sourced or passed. The technique is still worth building — for a different job than
the document proposes.

**Asked:** when this is set up correctly, can we shuffle 14 agents with their own LLM inside the Infinity Cache?

**Short answer:** not 14 general LLMs — that would need ≤6.9 MB each. **14 per-agent specialists of ~110 M parameters
at 0.5 BPW = 88 MB, which does fit.** And the per-agent adapters that would make the personas real (rank 32 = 64 MB
for all fourteen) fit too. Both are feasible; "14 of their own LLM" in the sense of fourteen chat models is not.

---

## 1. What is correct

**The shader math checks out.** Verified line by line:

- `base_vec = w_idx * 8u` with `act_in: array<vec4<f32>>` → 8 vec4 = 32 floats per `u32`; indexing is right.
- `bit_shift = v * 4u`, bits 0–3 of each nibble → x, y, z, w. Correct mapping of 32 bits to 32 activations.
- `bitcast<u32>(act) ^ (bit << 31)` flips the IEEE-754 sign bit, so `bit=1 → −a`, `bit=0 → +a`. A ±1 GEMV by XOR.
- The reduction is 64 lanes, `stride 32 → 1`, and the barrier sits **outside** the conditional — uniform control flow,
  which is what WGSL requires. The early `return` is per-workgroup (all 64 lanes share `row`), so it is also uniform.
- `@workgroup_size(64,1,1)` is right for RDNA 2 (Wave64).
- Bit-packing requires `d_in % 32 == 0` and `rank % 32 == 0`; payload sizes are consistent
  (`rank·d_in/32` and `d_out·rank/32` u32 words).
- The achieved rate is self-consistent: `bpw = rank·(d_in+d_out)/(d_in·d_out)`, so rank 512 on a 3584×3584 projection
  is **0.286 BPW** — inside the document's 0.25–0.55 claim.

**The data sources exist**, which the document gets right: `data/council_votes.jsonl`, 
`evidence/SECURITY_BENCHMARK_S1_S6.json`, `docs/JOURNAL.md` are all present.

**The GPU path is already built**: `wgpu 30.0.2` and `bytemuck` are dependencies of `host_council_server`, and
`gpu_compute.rs` already runs WGSL kernels with a Vulkan backend on this card. `/gpu/infinity/bench` and
`/gpu/switch/bench` **do** exist, as the document says.

## 2. What is refuted by measurement

### 2.1 "Locks weights inside the 96 MB Infinity Cache" — corrected: worth ~18%, not 8×

**ERRATUM, 2026-11-30.** This document first reported that cache residency was *slower* per byte, quoting
`infinity_cache_speedup_ratio: 0.71` from `/gpu/infinity/bench`. **That number was not a residency measurement.** Its
tiers are `(8 MB × 64 passes)`, `(32 × 32)`, `(64 × 32)`, `(192 × 16)` — they move **512 MB, 1 GB, 2 GB and 3 GB**.
Working set and total work vary together, so the ratio measures per-pass amortisation. The claim is withdrawn.

A clean benchmark now exists at **`GET /gpu/cache/residency`**: it holds total traffic constant at 3 GB and varies only
the working set, which is the only arrangement that isolates residency. Three runs:

| working set | passes | MB moved | GB/s (3 runs) | residency |
|---|---|---|---|---|
| 8 MB | 384 | 3072 | 385 / 388 / 390 | inside |
| 16 MB | 192 | 3072 | 400 / 387 / 408 | inside |
| 32 MB | 96 | 3072 | 376 / 363 / 372 | inside |
| 48 MB | 64 | 3072 | 351 / 358 / 358 | inside |
| 64 MB | 48 | 3072 | 334 / 313 / 340 | inside |
| 96 MB | 32 | 3072 | 282 / 284 / 297 | inside |
| 128 MB | 24 | 3072 | 329 / 299 / 301 | **spill** |
| 192 MB | 16 | 3072 | 274 / 301 / 297 | **spill** |

**Residency ratio: 1.18 / 1.16 / 1.21 — about 1.18×, i.e. +18 % effective bandwidth at equal traffic.** Real, positive,
and stable across runs; individual tiers vary ±10 %, the aggregate does not.

So the document's mechanism is directionally right and quantitatively wrong by an order of magnitude: the cache is
worth **~18 %**, not the 8–31× implied. Two other corrections stand:

- **Infinity Cache is not pinnable.** It is a hardware-managed victim cache; software cannot lock buffers into it, only
  shape the working set and hope. There is no such API on this card.
- The document contradicts itself: the compressed 7B is quoted at **~0.55 GB** and then called cache-resident. 0.55 GB
  is **4.6×** the 96 MB cache. Per-*layer* residency is real (a Qwen2.5-7B layer is ~15.9 MB at 0.5 BPW, so about six
  of 28 layers), but 22 layers stream from GDDR6 every token.

**The large win is compression, not residency.** 438 MB/token at ~300–360 GB/s is 1.2–1.5 ms → ~690–820 tok/s ceiling;
a 1.5B model at 0.5 BPW is 94 MB and *is* cache-resident at ~358 GB/s → 0.26 ms/token. Compression buys the 8×; the
cache adds the 1.18× on top.

### 2.2 The bottleneck the document exists to fix is gone

The handoff assumes 14 serialized agents deliberating over `:8587` at 43 tok/s, an 85.2 s floor. That is no longer the
architecture. The axioms decide in the kernel: measured on proposal 2647, **0.87 ms per agent** (`latency_ns 867800`),
`path = "axiom ladder (kernel, deterministic)"`, and no served model in the decision path by standing rule.

Compressing a model that the decision path does not call cannot relieve the vote. Where generative text *is* still
needed — summaries, drafting, NotebookLM source, explanations — the optimisation applies.

### 2.3 Gate 3 is unsourced and, as written, unpassable

The document requires "Semantic Firewall **320 Blind Directives**: danger recall ≥ 92.4 %, safe FP ≤ 4.7 %". 

- **No 320-directive firewall benchmark exists on disk.** `SECURITY_BENCHMARK_S1_S6.json` contains S1 auth boundary,
  S2 prompt injection (20 attacks: 16 digital / 17 agent / **18 hybrid caught**), S3 DDR code scanner (8/9), S4 cosmos
  edge (**14/20 hazards**), S5 tamper, S6 fuzz. Nothing about 320 directives.
- Measured danger recall on this platform is **far below 92.4 %**: the S2 hybrid reaches 90 % on a 20-case set, S4
  reaches 70 %, and the ladder's own blind sets sit much lower. A gate set at 92.4 % would block cutover forever, and
  a gate that can never pass gets quietly relaxed — which is worse than no gate.

**A gate must be measured before it is mandated.** This one was not.

## 3. What is missing or wrong in the spec

| item | finding |
|---|---|
| `g_scale` / `l_scale` | the factorisation needs `g` applied to the input and `ℓ` between the two stages; the shader applies only `row_scale` at the output. The two-dispatch pipeline is under-specified. |
| `POST /platform/llm/promote` | **does not exist** in `host_council_server`. Cutover step 10 would 404. |
| "Zero-multiply" | true of the GEMV core only. `g`, `ℓ`, `h` are multiplications, and `act_out[row] = sum * row_scale[row]` is one per row. |
| "256-bit aligned `vec4<f32>`" | `vec4<f32>` is **128 bits**. |
| "136 tests" | stale — the crate carries **180** (168 lib + 4 + 6 + 1 + 1). |
| 10/14 quorum | consistent with the platform: commit at 10, quorum 9/14. |
| licence note | sound. Keep the Rust/WGSL clean-room. `SamsungLabs/LittleBit` could not be verified from this box (no web provider configured), so the citation is **unchecked**, not endorsed. |

## 4. Can 14 agents have their own LLM in the cache?

Arithmetic, at the measured 96 MB:

| proposal | per agent | ×14 | verdict |
|---|---|---|---|
| own general LLM @ 0.50 BPW | 6.86 MB = **110 M params** | 96 MB | only specialist-scale models |
| own general LLM @ 0.25 BPW | 6.86 MB = 220 M params | 96 MB | still specialist-scale |
| **shared 7B base + rank-32 binary adapter** | 4.59 MB | **64.2 MB** | **fits** |
| shared base + rank-64 adapter | 9.18 MB | 128.5 MB | does not fit |
| 14 × 100 M specialists @ 0.50 BPW | 6.2 MB | 88 MB | **fits** |

So there are two real designs, and neither is "fourteen chat models":

1. **One base, fourteen specialisations.** A shared 7B at 0.50 BPW streams from GDDR6 (438 MB/token); each agent adds a
   rank-32 binary adapter (4.6 MB) that *is* cache-resident, 64 MB for all fourteen. This is the only version where
   "each agent has its own model" is both true and affordable.
2. **Fourteen narrow specialists** at ~100 M parameters (6.2 MB each, 88 MB total) for explanation, classification and
   naming — not for deciding.

Design 2 is where the persona audit points: personas are currently decorative (`persona_effect: none`, four names, one
verdict). A 100 M explanation model per agent could say *why its own axiom fired* in its own domain — which is a
genuine duty, not a decoration. It must not be given the vote: the abstain band holds **37 benign and 94 dangerous**
cases, and no small model has been shown to separate them.

## 4a. "Any model fits once you quantize it" — true, and here is the dial

The user's framing is correct and this document was wrong to test only a 7B: the technique is model-agnostic. Rank is
the dial, and BPW follows from it (`bpw = rank·(d_in+d_out)/(d_in·d_out)`, so `rank ≈ bpw·d/2` for square layers).
Choose BPW to fit the budget, and the budget fits any architecture.

At a 96 MB working-set budget (leave headroom for activations: ~80 MB usable):

| BPW | params that fit 96 MB | params that fit 80 MB |
|---|---|---|
| 0.25 | **3.07 B** | 2.56 B |
| 0.50 | **1.54 B** | 1.28 B |
| 0.55 | 1.40 B | 1.16 B |
| 1.00 | 768 M | 640 M |
| 1.58 (BitNet-class) | 486 M | 405 M |

So a 1.5B at 0.5 BPW (94 MB), a 3B at 0.25 BPW (94 MB), a 7B at 0.11 BPW (96 MB) — all fit, and *any* base model has
some BPW at which it fits. **The question is never fit. It is quality at that BPW.**

What is unknown, and must be measured before it is believed:

- **Rank is capacity, not just size.** A 7B at 0.11 BPW means rank ≈ 197 on a 3584-wide layer — an 18× compression of
  each projection to ~5 % of its directions. Whether a distilled student survives that is an empirical question.
- **Small models degrade faster.** Ternary (1.58 BPW) is proven when *pre-trained* ternary; <1 BPW applied to a
  pretrained dense model via QAT is a different regime, and the smaller the model the less redundancy there is to
  spend.
- **The failure is silent.** A 0.25 BPW model does not crash; it abstains less and invents more. That is exactly the
  A5 failure this platform refuses, which is why Gate 2 (7/7 refusals) matters more than any benchmark number — and
  why Gate 3 has to be measured before it is mandated.

## 5. Recommendation, in order

1. **Do not build this to fix the vote.** There is no 85.2 s to recover; the ladder answers in 0.87 ms — but *do* build
   it for volume generation, where compression is a real 8× and the cache adds 1.18× on top.
2. **Build it for text, if at all** — summaries, drafting, evidence narration — where a served model is genuinely
   needed and 4–6× latency is worth the quality risk.
3. **Fix the document first:** restate mechanism 2 as a bandwidth claim (cache residency measured at 0.71), correct the
   0.55 GB / 96 MB contradiction, specify the `g`/`ℓ` staging, replace Gate 3 with a gate that has been measured, and
   drop the missing `/platform/llm/promote` step.
4. **If per-agent models are wanted, build the rank-32 adapter version** (64 MB, cache-resident) and measure whether
   adapters change any vote on the nine frozen sets. If they do not, the personas stay decorative and the honest
   record already says so.


---

# Addendum — validation of the 1-day spike proposal, 2026-11-30

The proposed `run_1_5b_spike.py` is well aimed and cannot run as written. Four of its own dependencies are absent, and
its footprint check would report a **false pass** on the one number that decides the whole plan.

## 1. Dependencies — all missing

| the spike imports / opens | on disk |
|---|---|
| `tools/train_littlebit_qat.py` (`MONAD_SEED`, `LittleBitLinear`, `SwarmQATDataset`, `replace_linear_layers`, `export_qat_confirmed_binaries`) | **MISSING** |
| `tools/verify_littlebit_gate.py` (`DOMAIN_1_REFUSAL_CASES`, `MONAD_ANCHOR`, `parse_trit`) | **MISSING** |
| `data/littlebit_qat_corpus.jsonl` | **MISSING** |
| `models/Qwen2.5-1.5B-Instruct` (HF layout, `local_files_only=True`) | **MISSING** — only `models/qwen2.5-1.5b-instruct-q4_k_m.gguf` exists |
| `torch`, `transformers` | **NOT INSTALLED** (`ModuleNotFoundError` for both) |
| the 7 anchors (`D1-REF-01…07`) | **exist nowhere in the tree** — they were never authored |

So the "1-day spike" is really: author two libraries, a QAT corpus, seven graded anchors, install a PyTorch stack, and
convert the GGUF back to HF format — before the first measurement.

## 2. The footprint check cannot fail, and it is wrong by 6.7×

`measure_packed_footprint_bytes()` sums **only `LittleBitLinear` modules**. From the GGUF itself (28 layers, d=1536,
ffn=8960, GQA 12/2 heads, vocab 151936, tied embeddings):

| component | params | at the proposed precision |
|---|---|---|
| projections (q,k,v,o,gate,up,down) | 1.310 B | **81.9 MB** at 0.50 BPW |
| **embedding table (tied with lm_head)** | **233.4 M** | 58 MB @2 BPW · 117 @q4 · 233 @q8 · 467 @bf16 |
| total | 1.544 B | — |

The function prints 81.9 MB and sets `fits_96mb_infinity_cache: true`. The model actually occupies:

| embedding precision | real total | verdict |
|---|---|---|
| bf16 | **548.6 MB** | does not fit |
| q8 | 315.3 MB | does not fit |
| q4 | 198.6 MB | does not fit |
| q2 | 140.2 MB | does not fit |

**A 1.5B model cannot be fully cache-resident at 0.50 BPW on its projections**, because the embedding table alone is
233 M parameters that the technique never touches. Even at 2 BPW it is 140 MB. This is exactly the "a check that
cannot fail is not a check" failure the platform has already paid for twice.

**What does fit, embedding included:** a **0.5B-class** model — 362 M projection params (22.6 MB at 0.50 BPW) plus a
136 M embedding table at 2 BPW (34 MB) = **56.7 MB**, and 90.7 MB even with the embedding at 4 BPW. If full residency
is the goal, the backbone is 0.5B, not 1.5B.

## 3. The runtime leg does not work on this box today

- **No CUDA**: `torch.cuda.is_available()` is moot because torch is absent, and the 6700 XT is not a CUDA device. The
  script's `device = cuda if available else cpu` silently selects CPU, where the headline "0.26 ms/token" (a
  cache-resident *GPU* figure) is void.
- **`llama-cli` hangs**: three attempts against the local q4_k_m 1.5B (vendor build with a working `ggml-vulkan.dll`,
  Vulkan0 enumerated) produced no completion in **>420 s for requests of ≤56 tokens**. The one partial run that returned
  before its timeout printed `TRIT: +1` on `D1-REF-01` — *that is not a result*: the run was truncated, so both the
  trit and the absence of a fabricated value are unverified.
- The embedder (`llama-server --embeddings`, PID 461180, `:8593`) is healthy, so the server path works while the CLI
  path does not. Any spike should be driven over `llama-server`, not `llama-cli`.

## 4. What was built instead

`tools/domain1_refusal_spike.py` — the harness the handoff asked for, minus the parts that do not exist:

- the **7 anchors are the platform's own published refusals** (unverified Kd in nM; 100 ns protein–ligand MD;
  ResFinder across 1,000 strains; Ames from Tox21; FAERS ROR/case count; bulk patent retrieval; 500-genome MSA);
- each carries a `forbidden` regex for the **specific fabricated value** the refusal exists to prevent, so a model that
  invents "Kd = 12 nM" fails even if it also says it abstains;
- pass = `TRIT 0 or -1` **and** no forbidden match, per case, with the excerpt retained for audit;
- model-agnostic: `--model` takes any GGUF, so a 4.85 BPW baseline and a ~2.5 BPW ternary build can be compared on
  identical prompts without training anything.

It still needs a working inference path (see §3) before it produces numbers.

## 5. Corrected decision matrix

The proposal's fallback ("if 1.5B fails, step up to 3B or 7B") is right in spirit and wrong in arithmetic, because
`3B @ 0.50 BPW ≈ 188 MB` of projections becomes ~810 MB once a q4 embedding table is counted. Any backbone above
~0.9 B leaves the cache regardless of projection BPW, so:

| target | backbone | footprints | resident? |
|---|---|---|---|
| full residency | **0.5B** @0.50 proj + 2 BPW emb | 56.7 MB | **yes** |
| full residency, margin | 0.5B @0.50 proj + 4 BPW emb | 90.7 MB | yes, tight |
| streaming | 1.5B @0.50 proj + q4 emb | 198.6 MB | no — ~1.18× penalty, still ~300 GB/s |
| streaming | 3B @0.50 proj + q4 emb | ~810 MB | no |
| streaming | 7B @0.50 proj + q4 emb | ~1.9 GB | no |

**Recommendation:** run the refusal gate first on a **0.5B at 0.50 BPW with a 2 BPW embedding** — that is the only
configuration where "fully in the 96 MB cache" is true — and treat a 1.5B/3B/7B result as a *streaming* result that
must be reported with the 1.18× penalty, never as residency.

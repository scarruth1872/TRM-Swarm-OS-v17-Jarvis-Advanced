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

### 2.1 "Locks weights inside the 96 MB Infinity Cache" — the platform measured the opposite

`GET /gpu/infinity/bench` on this machine, right now:

| working set | residency | effective bandwidth | ops/s |
|---|---|---|---|
| 8 MB | inside 96 MB | 168.4 GB/s | 336.9 Gops/s |
| 32 MB | inside 96 MB | 294.1 GB/s | 588.3 Gops/s |
| 64 MB | inside 96 MB | 315.5 GB/s | 631.0 Gops/s |
| 192 MB | **spills to GDDR6** | **446.9 GB/s** | **893.7 Gops/s** |

**`infinity_cache_speedup_ratio: 0.71`.** The cache-resident tier is *slower per operation* than the spilling tier,
because at small working sets these kernels are launch- and latency-bound, not bandwidth-bound. The largest tier wins
by amortising dispatch across more passes.

Two further problems with the mechanism as written:

- **Infinity Cache is not pinnable.** It is a hardware-managed L2/L3 victim cache. Software cannot "lock weights
  inside" it; you can only shape the working set and hope for residency. There is no API on this card that pins a
  buffer there.
- The document contradicts itself: the compressed 7B is quoted at **~0.55 GB**, then described as cache-resident. 0.55
  GB is **4.6×** the 96 MB cache. Per-*layer* residency is real (a Qwen2.5-7B layer is ~15.9 MB at 0.5 BPW, so about
  six of 28 layers could be resident), but 22 layers still stream from GDDR6 every token.

**The win is bandwidth, not residency** — and it does not need the cache at all. 438 MB per token at the measured
446.9 GB/s is 0.98 ms → a ~1,020 tok/s ceiling, realistically 150 tok/s at 15 % efficiency:

| tokens/s achieved | 14 agents × 200 tokens | vs today's 85.2 s |
|---|---|---|
| 100 | 28.0 s | 3.0× |
| 150 | 18.7 s | 4.6× |
| 200 | 14.0 s | 6.1× |

The document's 10–14 s is therefore **optimistic but the right order** — it needs 200–280 tok/s, which is a 0.25 BPW
or 3B-class result, not 0.50 BPW 7B.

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

## 5. Recommendation, in order

1. **Do not build this to fix the vote.** There is no 85.2 s to recover; the ladder answers in 0.87 ms.
2. **Build it for text, if at all** — summaries, drafting, evidence narration — where a served model is genuinely
   needed and 4–6× latency is worth the quality risk.
3. **Fix the document first:** restate mechanism 2 as a bandwidth claim (cache residency measured at 0.71), correct the
   0.55 GB / 96 MB contradiction, specify the `g`/`ℓ` staging, replace Gate 3 with a gate that has been measured, and
   drop the missing `/platform/llm/promote` step.
4. **If per-agent models are wanted, build the rank-32 adapter version** (64 MB, cache-resident) and measure whether
   adapters change any vote on the nine frozen sets. If they do not, the personas stay decorative and the honest
   record already says so.

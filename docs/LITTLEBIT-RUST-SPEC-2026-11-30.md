# LittleBit in Rust — the data and the math (engineering spec)

Clean-room specification for implementing the LittleBit rank-factorised sub-1-bit linear layer in the TRM Swarm OS kernel.
Written from reading `SamsungLabs/LittleBit` @ `ef9ec70` (CC BY-NC 4.0) as a *specification only*; no reference code is
copied, linked or vendored. Every constant below is either read from that source or measured on this box (marked
**measured**).

---

## 1. THE DATA

### 1.1 One linear layer, before compression

| item | value |
|---|---|
| weight `W` | `out_features × in_features`, bf16 on disk, fp32 in any arithmetic |
| bias | `out_features`, fp32, untouched by the scheme |
| layer norms | fp32, untouched |
| `lm_head` | **excluded** by the reference (`exclude_names=["lm_head"]`) |
| embeddings | **not touched** — `nn.Embedding`, not `nn.Linear` |

The scheme replaces `W` with two sign matrices and four scale vectors:

| tensor | shape | dtype | stored as |
|---|---|---|---|
| `Uq` | `out × r` | ±1 | **1 bit/element**, 32 per `u32` |
| `Vq` | `r × in` | ±1 | **1 bit/element**, 32 per `u32` |
| `u1` | `out` | f32/f16 | 16 bits/element (reference counts 16) |
| `u2` | `r` | f32/f16 | 16 bits/element |
| `v1` | `r` | f32/f16 | 16 bits/element |
| `v2` | `in` | f32/f16 | 16 bits/element |
| residual set | same again | — | optional, second copy of all six |

### 1.2 Effective bits — the budget identity

```
without residual:  eff_bits = ( r·(out + in + 16) + 16·(out + in) ) / (out·in)
with    residual:  eff_bits = ( r·2·(out + in + 16) + 32·(out + in) ) / (out·in)
```

The reference inverts this to pick rank from a target (`_estimate_split_dim`), rounded **down to a multiple of 8**, floor
`min_split_dim = 8`. For square layers `r ≈ bpw · d / 2`.

**Measured** — Instella-MoE expert `gate_proj` (1408 × 2048), the ranks that hit the budgets actually used:

| target | r | eff bits (formula) |
|---|---|---|
| 0.50 | 260 (with residual) / 392 (without) | 0.50 |
| 1.00 | 560 (with residual) / 812 (without) | 1.00 |
| r = 812, no residual | 812 | 1.00 |

### 1.3 The model this is aimed at (measured from its own files)

`/f/models/instella-moe-think`, `InstellaMoEForCausalLM`, `model_type: deepseek_v3`, 31.73 GB bf16, 5,344 tensors:

| property | value |
|---|---|
| layers | 27 (layer 0 dense, layers 1–26 MoE) |
| hidden / heads | 2,048 / 16 (16 KV heads, MLA: `kv_a_proj_with_mqa`, `kv_b_proj`) |
| experts | **64 per MoE layer, top-6 active**, `moe_intermediate_size` 1,408 |
| dense ffn | `intermediate_size` 10,944 |
| vocab | 128,896 |
| expert matrices | **4,992** = 64 experts × 3 projections × 26 layers, each a separate 2-D `nn.Linear` weight |
| expert instances | **1,664** = 64 × 26 (three matrices each) |
| expert param share | ~14.4 B of 15.9 B = **91 %** |

Per-expert per-layer matrix count is 3 (`gate_proj`, `up_proj`, `down_proj`); `down_proj` is transposed relative to the
other two (2048 × 1408 vs 1408 × 2048).

---

## 2. THE MATH

### 2.1 Representation

```
W ≈ Ŵ = diag(u1) · Uq · diag(u2 · v1) · Vqᵀ · diag(v2)          [main term]
    + diag(u1R) · UqR · diag(u2R · v1R) · VqRᵀ · diag(v2R)      [optional residual term]
```

### 2.2 Forward — the exact order the reference uses

```python
y = ((((x * v2) @ Vq.T) * (v1 * u2)) @ Uq.T) * u1
```

Scale input → project to rank → scale rank → project out → scale output. The order matters for fp16 headroom, not for
fp32 parity; the reference rescales by an exact power of two when running in fp16 so the binary matmul cannot overflow
65504.

### 2.3 Decomposition (initialisation, offline)

1. **Truncated SVD** — `svd_lowrank(W, q=r)`; split `sqrt(S)` across both factors:
   `U = Uₜ·√S` (`out × r`), `V = √S·Vₜ` (`r × in`), so `U·V ≈ W`.
2. **Joint ITQ rotation** (opt-in; LittleBit-2). Concatenate `X = [U ; Vᵀ]` (`(out+in) × r`), then iterate
   `B = sign(X·R)`, `M = Bᵀ·X`, `R = V·Uᵀ` from `SVD(M)` — orthogonal Procrustes, so `‖B − X·R‖` shrinks.
   Then `U ← U·R`, `V ← Rᵀ·V`. **`U·V` is unchanged** (rotation is absorbed), so ITQ only decides *how much survives
   `sign()`* — it never changes the unquantised product.
3. **Sign** — `Uq = sign(U)`, `Vq = sign(V)`. This is the 1-bit event.
4. **Rank-one magnitude** — factor each factor's *absolute value* into two vectors:
   `|U| ≈ u1ᵀ·u2` and `|V| ≈ v1ᵀ·v2`, each the leading singular triple with `√S` split across the pair.

### 2.4 Measured fidelity on real Instella expert weights

Relative Frobenius error `‖W − Ŵ‖/‖W‖`, 18 real matrices (6 experts × gate/up/down), fp32, CPU:

| configuration | eff bits | rel err | variance explained |
|---|---|---|---|
| plain 1-bit sign + per-row scale | 1.01 | 0.605 | 63 % |
| LittleBit r=812, **no ITQ** | 1.00 | 0.793 | 37 % |
| LittleBit r=812, **ITQ** | 1.00 | 0.687 | 53 % |
| LittleBit r=812, **ITQ + residual** | 2.00 | **0.483** | 77 % |
| LittleBit r=392, ITQ (a true 0.50) | 0.50 | 0.789 | 38 % |
| LittleBit r=260, ITQ + residual (true 0.50) | 0.50 | 0.737 | 46 % |

Ablation, mean of 6: **ITQ buys 0.106**, **the residual buys 0.204**. Both mechanisms are load-bearing.

**Consequences to carry into the implementation:**

- **Rank is capacity, not just size.** The same matrix at 0.50 bpw explains 46 % of its variance untrained; no packing
  trick recovers the rest — only QAT does. Any packing of the *unquantised* weights must keep exact fp32 parity; do not
  "improve" the numbers by changing the decomposition.
- **All 64 experts are equivalent** (rel err 0.789–0.810 across experts 0/7/13/29/41/63, range 0.02). No expert is
  privileged; nothing to cherry-pick.
- **`down_proj` is consistently ~0.02 worse** than `gate_proj`/`up_proj` (0.809 vs 0.789 at 0.50): it is the transposed
  shape (2048 × 1408) and carries the same energy in fewer rows.

### 2.5 Cost model for the kernel (per token, per expert)

| quantity | formula |
|---|---|
| bytes read | `r·(out+in)/8` packed bits + 4 scale vectors × 2 bytes |
| adds (no multiplies) | `out·r + r·in` |
| multiplies | only 3 elementwise scale passes: `in + r + out` |

At `r = 812`, `out = 1408`, `in = 2048`: **2.8 M adds, 4,268 multiplies** in place of 2.88 M multiply-adds. The saving
is the multiplies (they become bit tests + conditional negate), and the byte saving is 8×.

---

## 3. PACKED FORMAT (`LBIT2`)

Little-endian, 64-byte header, sections 4-byte aligned, `bytemuck`-castable:

| off | size | type | field |
|---|---|---|---|
| 0 | 8 | `[u8;8]` | magic `"LBIT0002"` |
| 8 | 4 | u32 | `out_features` |
| 12 | 4 | u32 | `in_features` |
| 16 | 4 | u32 | `rank` |
| 20 | 4 | u32 | `flags` — bit0 `HAS_RESIDUAL`, bit1 `QAT_CONFIRMED`, bit2 `ITQ_ROTATED` |
| 24 | 4 | u32 | `u_words` = `ceil(out·r/32)` |
| 28 | 4 | u32 | `v_words` = `ceil(r·in/32)` |
| 32 | 4 | u32 | `payload_bytes` |
| 36 | 4 | u32 | reserved (0) |
| 40 | 8 | u64 | `source_sha256[:8]` of the original weight tensor bytes |
| 48 | 16 | — | reserved (0) |

Payload order: `U_w[u_words]`, `V_w[v_words]`, `u1[out]`, `u2[r]`, `v1[r]`, `v2[in]` as f16 (→ f32 at load), then the
same six again if `HAS_RESIDUAL`.

**Bit polarity is part of the format: a set bit is `+1`, a clear bit is `−1`.** Fixing this explicitly is what makes two
independent implementations comparable; the reference's `sign()` yields `+1` for `x ≥ 0`, so `x = 0` maps to `+1` and
there is no third state to represent.

---

## 4. KERNEL DESIGN

### 4.1 Sign extraction with zero multiplies

```rust
#[inline] fn pm1(bit: u32) -> f32 { f32::from_bits(0x3F80_0000 | (bit << 31)) }  // +1.0 / -1.0
```

`0x3F800000 = 1.0f32`; OR-ing bit 31 sets the sign. Every weight contribution becomes `if bit { +x } else { -x }`, which
`select` compiles to a sign bit flip — no FP multiply.

### 4.2 Two GEMVs, in the reference's order

```
z[i] = x[i] * v2[i]                                   // in
h[k] = Σ_i pm1(V_bit[k,i]) * z[i]                     // r × in  — GEMV #1
g[k] = h[k] * (v1[k] * u2[k])                         // r
y[j] = u1[j] * Σ_k pm1(U_bit[j,k]) * g[k]             // out × r — GEMV #2
```

Row-major bit layout: element `(row, col)` is `bits[row*cols + col]`, word `w = idx >> 5`, bit `idx & 31`.

### 4.3 CPU arm

- Accumulate in f32 with a **fixed sequential order** (col 0 → in−1) so CPU and GPU can be compared; any reassociation
  on the GPU must be declared as a difference, not hidden.
- Process 32 columns per word, testing bits with `(w >> b) & 1`.

### 4.4 WGSL arm (wgpu 30.0.2, existing `tools/gpu_ssm_parity` harness pattern)

- `@workgroup_size(64)`, one invocation per output row, loop over words.
- Weights as `array<u32>` in storage; `x`, `y` as `array<f32>`.
- Uniform carries `rows`, `cols`, `words_per_row`, `scale_sel`, `xstride` — mirroring `k_matvec.wgsl`'s `P` struct so the
  existing dispatch code can be reused.
- Use the **popcount trick** for the dot product instead of per-bit selects where it wins:
  `Σ pm1(bit)·x = 2·Σ_{bit set} x − Σ_all x`. This needs the row sum of `x` once (cheap, shared across rows) and then
  only the set bits are accumulated — typically ~50 % fewer FLOPs, and no per-element select.

### 4.5 Parity protocol (the gate)

1. Python oracle computes `Ŵ` from the *packed* signs (not from `sign()` of the continuous factors) and `y_ref = Ŵ·x` in
   float64, then casts to f32.
2. Fixture written once: header + payload + `x` + `y_ref`, so the Rust arms never re-derive anything.
3. Rust CPU arm must match `y_ref` within `1e-5·‖y‖`; the GPU arm is compared against the **CPU arm**, not against
   Python, so the port's own arithmetic drift is isolated from the algorithm's.
4. **Decision parity, not similarity**: the shipping use is a vote/trit, so also assert the sign of each output element
   matches between arms, and report the count. A tolerance that hides flipped signs is not a gate.

---

## 5. WHAT THE PLATFORM ALREADY HAS (reuse, do not rebuild)

| need | existing asset |
|---|---|
| trit packing / balanced ternary | `host_council_server/src/turbovec.rs` — `pack_4_trits`, `unpack_4_trits`, `quantize_158`, `quantize_16x` |
| ternary heads + packing report | `host_council_server/src/k3_ternary.rs` (`TriVec`, `TriExpert`, `TriHead`, `pack_report`) |
| SRAM/CAM ternary store | `host_council_server/src/k3_ternary_sram.rs` (`PATTERN_STRIDE`, `CAM_LINES`) |
| wgpu 30 device/pipeline boilerplate | `host_council_server/src/gpu_compute.rs` (`status_json`, `run_k3_dispatch`, bench routes) |
| working WGSL GEMV + parity harness | `trm_uefi_kernel/tools/gpu_ssm_parity/` — `k_matvec.wgsl`, `k_expert.wgsl`, `main.rs` (1,299 lines) |
| route idiom for exposing results | `voltage::gate()` + `response_json` in `main.rs` |

Dependencies present: `wgpu 30.0.2`, `pollster 1.0.3`, `bytemuck 1.25.2`. **No `nalgebra`/`faer`** — any SVD or
orthogonalisation must be hand-written (randomised SVD + Gram–Schmidt + Jacobi for the `r×r` Procrustes step).

---

## 6. OPEN ITEMS

- **The decomposition (offline) is Python-only today.** Porting it to Rust needs a randomised SVD; the runtime kernel does
  not depend on it, because the packed artifact is the interface.
- **QAT cannot run on this box** (no CUDA, no NVIDIA GPU). Any 0.50 BPW claim must therefore be measured as init-only
  error, or trained off-box and verified here.
- **`k_expert.wgsl` already exists** — check whether its expert dispatch matches the 64-expert top-6 shape before writing
  a new one.

---

## 7. VERIFIED — the Rust kernel runs and the gate passes

`trm_uefi_kernel/tools/littlebit_parity/` (wgpu 30.0.2, Vulkan, no external math crates). Fixture: layer-1 expert-0
`gate_proj` (1408 × 2048) at rank 812, ITQ-rotated, 0.997 bpw, 364 KB packed — `evidence/LITTLEBIT_FIXTURE_gate_l1e0.*`.

| arm | result |
|---|---|
| CPU median (3 runs) | **11,397 us** per layer pair, 246 M add/s |
| GPU median (3 runs) | **1.713 ms** per layer pair (1.583 / 1.713 / 3.057) — **6.7× the CPU arm** |
| CPU vs f64 oracle | **9.352e-7** relative |
| **GPU vs CPU** | **0.000e0 — bit-identical** |
| sign parity, all arms | **0 / 1408 flips** |
| adapter | `AMD Radeon RX 6700 XT`, Vulkan, AMD proprietary driver |

Two engineering facts came out of getting there, both worth keeping:

1. **Rows must be word-aligned in the format.** Rank 812 is not a multiple of 32, so contiguous packing put row *r+1*'s
   first element inside row *r*'s last word and no per-row kernel could index it (`index out of bounds: len 35728,
   index 35728`). Every row is now padded to a whole `u32`; the spec's §3 payload is word-per-row and the packer in
   `python/lb_fixture.py` enforces it.
2. **Compiling the shader per call dominates a single-layer measurement.** The first kernel built the shader module and
   compute pipeline inside every dispatch: 2.974 ms per layer pair. Hoisting them into `PackedGemv::new` gave 1.713 ms
   with identical numerics — 42 % of the original time was compiling WGSL, not doing arithmetic. Any per-layer number
   measured before that fix was measuring the compiler.

**What this number is not:** 1.7 ms at batch 1 across two dispatches is launch-bound, not throughput. A token through
the real model touches 6 experts × 3 projections × 26 layers; at this shape the kernel is unusable and the honest
statement is "correct, and unmeasured at the shape that matters". The next measurement is a batched dispatch with the
buffers reused, and the gate for it stays the same: sign parity against the CPU arm.

---

## 8. VERIFIED — the sovereign decomposer (no Python in the path)

`trm_uefi_kernel/tools/littlebit_decompose/` — SVD, ITQ and rank-1 magnitudes in Rust, no external math crates, `std`
only. Input: the real expert matrix as raw bf16 (`evidence/LITTLEBIT_W_gate_l1e0.bf16`, 5.8 MB), so it needs neither
Python nor a safetensors parser.

**Algorithm choices, each the cheap exact route:**

| stage | method | why |
|---|---|---|
| range finder | randomised SVD (Halko–Martinsson–Tropp), q=2 power iterations, oversample 12, MGS-QR with reorthogonalisation | full SVD at rank 812 of a 1408×2048 matrix is 58 % of the spectrum; randomised with power iterations is far cheaper for the same subspace |
| small eigensolver | **symmetric Jacobi** on the k×k Gram matrix | O(k³) with a tiny constant — a Jacobi *SVD* of the big matrix would cost a factor of min(m,n) more |
| ITQ | Procrustes `R = polar(M)ᵀ` computed from the eigen of `MᵀM` | avoids an SVD of M per iteration; 20 iterations as the reference does |
| rank-1 magnitudes | power iteration on `\|U\|ᵀ\|U\|` and `\|V\|\|V\|ᵀ` | leading singular pair, 40 iterations |

**Measured against the numpy pipeline on the same matrix:**

| | numpy (LAPACK) | Rust (sovereign) |
|---|---|---|
| exact rank-812 truncation (the ceiling) | **0.2614** | 0.2715 |
| **packed, ITQ ×20, no residual** | **0.6783** | **0.6906** |
| pack round-trip `max\|Δ\|` | — | **0.0 exactly** |
| runtime | ~60 s | **235 s** (rsvd 24 + itq 208 + rank1 1) |
| artifact | `LITTLEBIT_FIXTURE_gate_l1e0.lbit2` | `LITTLEBIT_FIXTURE_gate_l1e0.rust.lbit2` |

The 0.012 gap between 0.6906 and 0.6783 decomposes cleanly: **0.010 is the subspace** (0.2715 vs 0.2614 — the flat
spectrum, σ₁ 2.99 to σ₈₁₂ 0.59, is the worst case for a randomised range finder, so more power iterations would close
it) and the remainder is ITQ initialisation ordering. The pack round-trip is **exactly zero**, so the exported file
carries precisely the reconstruction that was measured — no drift is hidden between measurement and artifact.

Two measured facts worth carrying forward:

- **ITQ iterations matter more than subspace accuracy.** Cutting ITQ from 20 to 6 with a *better* subspace made the
  packed error worse (0.7073 → **0.7100**); restoring 20 with the same subspace gave **0.6906**. The rotation is not
  decoration — it is worth more than the extra power iteration.
- **Row-blocked `std::thread::scope` matmuls bought almost nothing** (13.4 s → 10.4 s per ITQ iteration on 24 threads).
  The inner product streams a 5.3 MB operand per output row at f64, so it is memory-bound and ILP-bound, not
  thread-starved. A conversion rate of 235 s per matrix is **13 days for Instella's 4,992 expert matrices** — the next real
  optimization is f32 with cache blocking (or the GPU), not more threads. Stated plainly: this is a correct sovereign
  decomposer, not yet a fleet converter.

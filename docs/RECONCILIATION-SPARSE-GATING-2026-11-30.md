# Reconciliation — counts, sparse gating, and where the Infinity Cache actually is (2026-11-30)

Stepping back after the LittleBit arc (G295–G299). Three things needed checking, and one of them was my own arithmetic.

---

## 1. The count: 4,992 is matrices, not experts

`F:/models/instella-moe-think`, from its own `model.safetensors.index.json`:

| quantity | value |
|---|---|
| experts per MoE layer | **64** |
| MoE layers | **26** (layer 0 is dense; 1–26 are MoE) |
| expert **instances** | **1,664** = 64 × 26 |
| projections per expert | 3 (`gate_proj`, `up_proj`, `down_proj`) |
| expert **matrices** | **4,992** = 1,664 × 3 |

Verified: layer 1 holds 192 expert matrices = 64 experts × 3. So **"4,992 experts" in commit G299 is wrong** — it is
4,992 matrices over 1,664 expert instances. The 13.6-day conversion estimate stands (it was always matrices × 235 s),
but the noun was wrong and the record is corrected in `LITTLEBIT-RUST-SPEC` §1.3 and §8.

## 2. We never left the Infinity Cache

The decision path is the **sparse gate**, and it is measured on disk, not projected:

| object | size | share of the 96 MB Infinity Cache |
|---|---|---|
| `k3_heads.bin` as shipped (15 heads, **dense f32**, header `K3HD` v3, dim 96) | **31.32 MB** | **31.1 %** |
| the same gate at 1.58-bit (2 bits/trit) | 3.92 MB | 3.9 % |

**3.2× headroom as shipped.** There is no compression problem on the decision path, and there never was — the numbers
that said otherwise (990 MB, 9.9× the cache) were Instella's *whole-model* footprint, which was never the decision path
and was never resident.

## 3. So what is LittleBit for? Not this.

| target | cache fit | cost | verdict |
|---|---|---|---|
| **gate heads** (dim 96) | already 31 % of cache, 3.2× headroom | packed ternary measured **9.4× SLOWER** at this size (bit-unpacking does not amortise on small matrices) | **do not apply** — it would cost accuracy and speed for a fit we already have |
| **Instella experts** (15.9 B @ 0.50 BPW) | 994 MB = **9.9× the cache** | 235 s × 4,992 matrices = **13.6 days** | whole-model ternarisation — the doctrine's explicit failure mode ("not a smaller model, a different, incoherent one"), and it needs QAT this box cannot run |
| **deliberation LLM** (gpt-oss-20b, 4.25 BPW, 47 tok/s) | 1.4 GB footprint, 225 MB/token | needs QAT (CUDA) | the one place the technique would pay — **off** the decision path, and blocked |

**Conclusion: the platform stays in the Infinity Cache by not quantising the parts that already fit, and LittleBit has
no role in the decision path.** The machinery built this arc is correct and verified, and it is dormant until a target
appears that is both too big for the cache and trainable.

## 4. Conformance against the reference (`SamsungLabs/LittleBit` @ ef9ec70)

| # | reference does | ours does | match? | measured consequence |
|---|---|---|---|---|
| 1 | `svd_lowrank(W, q=r)` then `√S` split across U and V | randomized SVD (q=2 power iters, oversample 12) + same `√S` split | **approximate** | ceiling 0.2715 vs numpy 0.2614 |
| 2 | joint ITQ: `B=sign(XR)`, `M=BᵀX`, `R=VUᵀ` from `SVD(M)` | same iteration, `R = polar(M)ᵀ` from the eigen of `MᵀM` | **equivalent** | Procrustes solution is the same orthogonal R; 20 iterations |
| 3 | optional residual term (second full factor set) | **not implemented** | **missing** | worth 0.204 of error — the largest single gap |
| 4 | rank-1 magnitudes from `svd_lowrank(q=1)` | power iteration (40 steps) on `\|U\|ᵀ\|U\|` | **approximate** | small; folded into the 0.6906 |
| 5 | `split_dim` rounded **down to a multiple of 8**, floor 8 | rank used as given (812) | **divergent** | cosmetic: reference would pick 808 |
| 6 | `sign(0) → +1` (committed fix `y[y==0]=1`) | bit set = +1, so zero → +1 | **match** | polarity is part of the LBIT2 format |
| 7 | scales stored 16-bit | f16 scales in the payload | **match** | oracle must use the f16 values (measured 3.9e-4 if it does not) |
| 8 | patches every `nn.Linear`, excludes `lm_head` | consumes an already-decomposed LBIT2 file | n/a | our kernel is the runtime; the patcher is a converter concern |

**Net:** the runtime is faithful (GPU vs CPU **0.0** sign-flip-clean), the decomposer reproduces the technique to
0.6906 vs 0.6783, and the one substantive omission is the **residual term**, which is where most of the remaining
error sits.

## 5. What changed in the shipped platform: nothing

`git diff --name-only` per commit, G295–G299: **0 kernel source files changed in every commit.** All 3,306 inserted
lines are `tools/`, `docs/` and `evidence/`. The live `host_council_server.exe` was never rebuilt or touched by this
arc, and `/health` behaviour is unchanged.

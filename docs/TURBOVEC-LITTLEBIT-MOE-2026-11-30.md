# TurboVec → LittleBit, and the MoE route to 14 agents in the cache — 2026-11-30

Three questions: does TurboVec compose with LittleBit, can one quantized MoE replace fourteen models, and is there a
LittleBit setup doc in the repo. The third has a one-line answer; the first two are arithmetic and both come out well.

---

## 0. There is no LittleBit doc in this repository

`ripgrep` across the whole tree, case-insensitive, for `littlebit`:

```
docs/LITTLEBIT-HANDOFF-VALIDATION-2026-11-30.md     <- written this session
tools/domain1_refusal_spike.py                      <- written this session
```

Nothing else. `~/Downloads` holds one file — the handoff that was pasted in — and no setup guide exists anywhere else
on disk. So the only "setup tips" are the handoff's own, already corrected in G292 and G294: the cache is worth ~1.18×
not 8×, `POST /platform/llm/promote` does not exist, Gate 3 is unsourced, and the footprint check omits the embedding
table.

---

## 1. TurboVec is real, in the kernel, and measured

`trm_uefi_kernel/src/turbovec.rs`, compiled into `host_council_server` (`mod turbovec`, exercised by `bench.rs`):

| primitive | what it does |
|---|---|
| `TurboVec158Quantizer` | 1.58-bit balanced ternary — trit packing/unpacking |
| `TurboVec16xQuantizer` | 2-bit scalar, per-block scale — 16× compression |
| `FemtosecondGenomicSSMScanner` | SSM scan over packed codes |
| `TurbovecMemory` / `embed_ternary` | the memory layer; deterministic ternary embeddings |

Measured live just now:

| endpoint | result |
|---|---|
| `GET /turbovec/bench` | **775,039 pairs/s**, 1,290 ns per triple, dim 128, 16× quantizer |
| `GET /turbovec/tritpack` | **0.692 ns/op**, 800,000 trit↔code round-trips, checksum clean |

And the platform already measured the thing that matters most about it (`evidence/turbovec_two_stage.txt`, 107 real
docs, 2,153 dims, chance 0.93 %):

| configuration | recall@1 | recall@3 |
|---|---|---|
| full precision | 99.1 % | 100 % |
| **1.58-bit alone** | **18.7 %** | 39.3 % |
| 1.58-bit shortlist + fp32 rerank, K=20 | **99.1 %** | — |
| compression | **16.0× exact** (921,484 → 57,673 bytes) | |

The recorded conclusion is the useful part: **1.58-bit is exact as a store and lossy as a ranking; the fix is a rerank
stage, not a wider quantiser.**

---

## 2. How TurboVec and LittleBit compose — three tensors, three quantisers

They do not stack on the same tensor. They cover different ones, and together they cover the whole model:

| tensor | size (Qwen2.5-1.5B) | quantiser | precision | why this one |
|---|---|---|---|---|
| **linear projections** (q,k,v,o,gate,up,down) | 1.310 B | **LittleBit** | 0.25–0.55 BPW | rank-factorised ±1 matrices; sign-XOR GEMV, no multiplies |
| **token embedding table** | 233.4 M | **TurboVec16x** | 2-bit (16×) → 58 MB | a lookup: per-row scale keeps it usable; no rerank is possible here |
| **memory / retrieval vectors** | corpus | **TurboVec158 + fp32 rerank** | 1.58-bit coarse, fp32 top-20 | exact as a store, and the rerank restores the ranking |

**The trap to avoid:** putting 1.58-bit on the embedding *table*. The two-stage result that rescues retrieval has no
analogue inside a transformer — a token lookup cannot be reranked, so the 18.7 % ranking loss would be paid straight
into every forward pass. 2-bit scalar with per-row scales is the right tool there, and that is exactly
`TurboVec16xQuantizer`.

**With TurboVec on the embedding table, the residency claim finally becomes true:** 0.5B-class = 362 M projections at
0.50 BPW (22.6 MB) + 136 M embeddings at 2 bit (34 MB) = **56.7 MB, inside 96 MB**. LittleBit alone could never get
there, because it never touches the 233 M-parameter table; TurboVec is the half that closes it.

---

## 3. The law that changes the whole design: per-token cost is ACTIVE params

For decode, bytes moved per token are the parameters actually evaluated — and in a MoE that is the *active* experts,
not the whole model. Footprint and speed therefore stop being the same constraint:

- **footprint** (what must fit in 96 MB) counts everything, embedding table included;
- **bandwidth** (what costs milliseconds) counts only active weights. The embedding table costs ~one row per token, not
  the table.

Measured bandwidth 358 GB/s resident / 302 GB/s spilling; per-token cost computed from those:

| model | total | active | BPW | footprint | per-token | ms/token | tok/s ceiling |
|---|---|---|---|---|---|---|---|
| Qwen2.5-0.5B dense | 0.49 B | 0.49 B | 0.50 | **90 MB — fits** | 30.7 MB | 0.09 | 11,659 |
| Qwen2.5-1.5B dense | 1.54 B | 1.54 B | 0.50 | 198 MB | 96.2 MB | 0.27 | 3,721 |
| Qwen2.5-7B dense | 7.6 B | 7.6 B | 0.50 | 713 MB | 474 MB | 1.32 | 755 |
| **gpt-oss-20b MoE** | 21 B | 3.6 B | 0.50 | 1,400 MB | **225 MB** | 0.63 | **1,593** |
| gpt-oss-20b MoE | 21 B | 3.6 B | 1.58 | 4,208 MB | 710 MB | 1.98 | 504 |
| Mixtral-8x7B MoE | 46.7 B | 12.9 B | 0.50 | 3,050 MB | 806 MB | 2.25 | 444 |

**A 21 B MoE at 0.50 BPW is twice as fast per token as a 7 B dense**, because it evaluates 3.6 B rather than 7.6 B. That
is the whole argument for your MoE instinct: sparsity buys capability without buying bandwidth.

### The 14-agent case: the cache holds the ACTIVE EXPERT, not the model

| design | total | active | footprint | per-token | one expert |
|---|---|---|---|---|---|
| 14 × 300 M + 0.8 B shared | 5.0 B | 1.10 B | 414 MB | 68.5 MB | **18.8 MB — fits** |
| **14 × 500 M + 0.8 B shared** | **7.8 B** | **1.30 B** | 589 MB | **81.0 MB** | **31.2 MB — fits** |
| 14 × 700 M + 0.8 B shared | 10.6 B | 1.50 B | 764 MB | 93.5 MB | **43.8 MB — fits** |

So "fourteen agents, each with its own model, inside the Infinity Cache" is achievable — but not the way the handoff
imagined it. Not fourteen whole models resident (impossible: 14 × 6.9 MB of budget). Instead: **shared attention
resident + the one active expert resident + the other thirteen streamed from GDDR6 only when the router selects them.**
The cache holds whichever agent is thinking, which is what a cache is for.

---

## 4. The honest constraints

1. **Routing is learned, not assigned.** You cannot declare "expert 7 is Shield". Specialisation comes from training
   data or expert-choice routing with a domain hint, and until that is done the fourteen experts are fourteen unnamed
   sub-networks. This also means the persona problem is not solved by MoE — it is *movable* to MoE, where it becomes a
   router-training problem with a measurable objective instead of a decoration problem.
2. **No MoE GGUF is on disk.** The tree holds dense models only (`qwen2.5-1.5b-q4_k_m`, `qwen3-4b-q4_k_m`,
   Bonsai 27B Q1/Q2, Ternary-Bonsai 1.7B/4B/8B). `gpt-oss-20b` was served at `:8587` previously but is not in the repo,
   so any MoE test needs a download.
3. **Quality is still the open question**, and it is not answered by any of the arithmetic above. The gate is the seven
   Domain 1 refusal anchors — now written, with forbidden-value regexes, in `tools/domain1_refusal_spike.py` — and it
   still needs a working inference path (`llama-cli` hangs on this box; drive `llama-server`).

---

## 5. Recommendation, in order

1. **Adopt the three-quantiser stack** as the design: LittleBit on projections, TurboVec16x on the embedding table,
   TurboVec158 + rerank on the memory layer. Each has measured evidence behind it, and together they cover 100 % of a
   model's bytes — which LittleBit alone did not.
2. **Build the 14-expert MoE at 0.50 BPW**, not fourteen dense models: 7.8 B total / 1.3 B active, 81 MB per token,
   31 MB per expert so the active expert is resident. This is the only shape where your goal is arithmetically true.
3. **Answer quality on the smallest thing that can fail**: the 0.5B dense at 0.50 BPW with a TurboVec16x embedding
   (56.7 MB, fully resident) against the seven refusal anchors — before ranking a single expert or scaling to 7.8 B.
   If a 0.5B abstains 7/7, the architecture is worth building; if it fabricates, nothing above it will be safe.
4. **Do not put 1.58-bit on the embedding table**, whatever else is decided. That is the one place the rerank rescue
   does not exist.

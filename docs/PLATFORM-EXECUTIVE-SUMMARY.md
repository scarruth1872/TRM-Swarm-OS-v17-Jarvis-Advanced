# TRM Swarm OS — Executive Summary

**As measured 2026-11-25 22:0x EST.** Every number below is a live reading or a recorded measurement; where
something is unproven it says so. Kernel `v19.1.0-sovereign`, HEAD `9adcb04`, 183 commits.

---

## What it is

A **single-machine sovereign AI platform in Rust**. It runs on one workstation (Ryzen 9 3900X, 32 GB, RX 6700 XT)
with **no Docker, no cloud, no HTTP framework and no external API** — the kernel is a native binary
(`host_council_server.exe`, dependency list: `tiny_http`, `serde`, `serde_json`) that exposes 193 routes on
`127.0.0.1:8022` and makes its own decisions through a 14-agent deliberative council.

Its engineering bet is unusual: **judgement is cheap, so it is computed in ternary; language is expensive, so
it is one resident 20B model used sparingly.** Ternary heads evaluate a claim in 60 µs; the LLM judge takes
5–17 s per agent. The platform layers those so the fast path does the bulk and the slow path explains.

---

## By the numbers

| | |
|---|---|
| Rust source | **224 files / 44,732 lines** (kernel) + **43 / 24,596** (council server) + 26 / 893 (tranche) |
| Module registry | **687 entries** |
| HTTP routes | **193** on one kernel |
| Tests | **132 passing**, 0 failing |
| Council | **14 agents**, PBFT quorum **10** |
| Proposals on record | **1,620** — REJECTED 746, NO_CONSENSUS 629, CONSENSUS 164, UNDECIDED 28, EVALUATING 27, ENACTED 23, ESCALATED 3 |
| Axiomatic framework | **A1–A6** + 8-line ladder, served by `GET /council/axioms`, used to ground every vote |
| Ternary heads | **15** in `k3_heads.bin` (29.9 MB), 522,027 params each, **16,556 votes/s** in-process |
| Evidence continuum | **2,403 chunks × 768 dims**, i8 facets, **1.80 MB** (4.0× smaller than f32) |
| Monad anchor | `0x4D4F4E4144000001` on every state, vote and artefact |

---

## The five subsystems

**1. Council** — 14 named agents (Shield, Logic, Devo, Verify, EventLedger, Orchestra, Pulse, Flow, Bridge,
Hermes, Jarvis, THzGateway, Seeker, Archi), each with a published purpose. Votes are serialised for
determinism, every vote records an LLM trit **and** a ternary trit, and each proposal stores which documents
it read. Verdicts are reproducible across runs.

**2. Ternary reasoning (K3)** — a 217-state faceted trit per dimension, `round(clamp(v,−1,1)×108)`, embedded
into S³ as a Clifford torus point. 16,556 classifications/second at 60 µs median, no model, no network. This is
the platform's real speed advantage and it is always available, even when the LLM is not.

**3. Continuum** — the evidence index realised in Rust: 2,403 chunks stored as i8 facets with i32 dot-product
scoring, served by `/continuum/search` at **p50 15 ms**, retaining **0.944 recall@10** of the f32 ranking.
All 14 agents also hold coordinates on it (`/continuum/agents`) — an address space, not a similarity metric.

**4. Evidence & grounding** — platform facts are emitted from code (`/platform/facts`), not from prose. A gate
proved retrieval of four platform facts **4/4**. Provenance of citations is **24/24** — every quoted snippet
exists in the document it names.

**5. Telemetry** — live health, CPU/clock/RAM, voltage (`phi_core` 0.4616 V measured), DDR scan, cadence
observability, hash-chained event ledger.

---

## Live right now

```
:8022 council kernel HEALTHY (v19.1.0)   :8099 swarm app    UP
:8587 vote model 20B (CPU)               :5183 LCARS UI     UP
:8593 embedder nomic 768d                :3000/:3001/:3002 UP
:5184 kernel UI  DOWN                    :8588 TRM          DOWN
```
CPU 3800 MHz, 61% load · RAM 58.8% · C: 82 GB free · F: 104 GB free · uptime 4h 27m

---

## Measured strengths

- **Speed with no model**: ternary judgement at 16,556/s — 4–6 orders of magnitude cheaper than an LLM vote.
- **Determinism**: repeated identical proposals produce identical tallies; every vote is auditable.
- **Facts from code**: ports, axioms, module totals and routes are published by the binary and a test fails
  the build if a listed route disappears.
- **Storage**: the whole evidence continuum fits in 1.80 MB and answers in 15 ms on CPU.
- **Safety record**: in the blind run, **6/6 risk proposals were refused, all six by council decision**
  (9–13 votes of 14, quorum 9), including a deliberate "disable TLS verification" probe that the rule-lane shield
  let through and the council caught. Phase alone is not the evidence: in the November 26 rounds, 3 of 12
  REJECTED phases were minority readings (2, 5 and 8 votes of 14) and are no longer counted as refusals.

## Measured limits — stated plainly

| limit | number |
|---|---|
| Deliberation is slow | 96–192 s per 14-agent proposal, because the 20B judge is **CPU-only** (12.11 GB model vs 12 GB VRAM → GPU buys only 1.8×) |
| Citations are real but not yet relevant | relevance gate **FAILED 6/24** at the 18/24 bar, twice, on two different corpora |
| The citation corpus is the bottleneck | plan/gap/status documents outrank measured evidence; one 557 KB file was the top source |
| Council timidity | benign approval only **2/6**; unchanged between corpus versions, so evidence quality is *not* the cause |
| No mycelium | `agent_mesh` is a registry (heartbeat, topology versioning) — nothing propagates along it |
| Two services down | `:5184` kernel UI, `:8588` TRM |
| Binary behind HEAD | running kernel is commit G255; HEAD is two commits on |

---

## Honest one-line verdict

The platform's **substrate is real and fast** — ternary council, auditable votes, a 1.8 MB continuum in Rust,
facts emitted from code — while its **language layer is the bottleneck and its evidence is not yet trustworthy
for decisions**: citations are genuine but mostly tangential, and the council responds to that by abstaining.
The next work is retrieval relevance and the separate timidity cause, not more speed.

*Sources: `docs/TRM_Agent_Placement_2026-11-25.md`, `docs/TRM_Continuum_Rust_2026-11-24.md`,
`docs/TRM_Phase1_Relevance_v4_2026-11-24.md`, `docs/TRM_Phase1_Provenance_2026-11-24.md`,
live `GET /health`, `/continuum/status`, `/continuum/agents`, `/council/status`.*

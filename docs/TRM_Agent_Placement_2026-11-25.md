# Agents placed on the continuum — and the placement rule was degenerate until it was centred

**2026-11-25.** Item 7 from the briefing: no agent had a position on the continuum, only evidence chunks did.
All 14 now do, via `GET /continuum/agents`. The interesting part is that the first placement run exposed a
defect in the rule I had already documented.

## The rule (fixed before any agent was placed)

    representation = the agent's own published `purpose` text in AGENTS (main.rs) — no invented vector
    facet row      = to_facet() of its :8593 embedding — the SAME rule used for evidence chunks
    cell           = dominant axis of that row on the 217-state axis — no special-casing for agents
    turn           = roster index / 14 — evenly spaced phases, reproducible
    torus point    = FacetedTrit::to_4d_torus(turn), the kernel's own Clifford embedding

A test enforces the geometry: every point satisfies x²+y² = ½ and z²+w² = ½ to 1e-3, which is the accuracy
of `faceted_torus_ternary`'s own polynomial sin/cos (measured residual 1.6e-4).

## First result: 14 agents, 7 cells, 3.7% of the axis

    distinct agent cells: 7 of 14      (Hermes=Bridge=92, Logic=Devo=Verify=90, Pulse=Flow=Seeker=91)
    cells spanned:        88..95       = 3.7% of 0..216
    chunk cells occupied: 23 of 217

**Cause, measured — not guessed.** 13 of the 14 purpose embeddings peak on the **same dimension (dim 2)**;
their pairwise cosine is 0.60 mean (0.47–0.74). Embeddings carry a large common-mode component, so
`argmax |facet|` was deciding every cell from a shared bias direction. That also explains the 23/217 figure.

**ERRATA against my own earlier documents.** `docs/TRM_Torus_Architecture_2026-11-24.md` and
`docs/TRM_Continuum_Rust_2026-11-24.md` explained the thin occupancy as the axis being "overspecified for
unit-normalised embeddings (facets span [-26,+22], 48 of 217 states used)". That was plausible and wrong: the
narrow facet *range* is real, but the occupancy collapse came from the bias dimension winning `argmax`, not
from the axis having more states than the data needs. The corrected property is recorded here; the original
claims stay in place.

## Fixed: centre the row before choosing the dominant axis

`cell = argmax |row[j] − corpus_mean[j]|`, same axis, same quantiser, same 217 states.

    chunk cells occupied: 23 -> 40 of 217
    distinct agent cells:  7 -> 10 of 14
    agent band:        88..95 -> 97..122 (12% of the axis)

## What the placement now says, honestly

| reading | number |
|---|---|
| agents sharing an exact cell | 4 pairs (Hermes/Shield 97, Jarvis/Pulse/Archi 117, Bridge/Orchestra 102) |
| occupied chunk cells with no agent exactly on them | **30 of 40** |
| agent with the most chunk cells nearest to it | Hermes, 9 |
| agents nearest to zero chunk cells | Shield, Pulse, Orchestra, Archi |

The 30/40 gap is a substantive finding, not a bug: the agents are described in **governance** language ("no
capability is widened without consent") while the corpus is **technical** documents, so the two populations
sit in different bands of the same axis. Placement is faithful; the roster's self-description simply does not
span the corpus's subject matter.

## What placement does not do

It does not change a vote, a weight, the evidence ranking, or the 0.30 floor. Torus distance was measured
useless for ranking (0.038–0.044 recall@10 against cosine, with unquantised controls at 0.081), so the
coordinate is an **address**, not a similarity. Any future use of proximity must beat the integer facet dot
in a pre-registered comparison or be recorded as decoration.

## Where this leaves the continuum

- evidence: placed, ranked by i32 dot, 0.950 recall@10 vs f32, p50 15 ms
- agents: placed, 10 distinct cells, geometry verified, address only
- retrieval relevance: still FAIL 6/24 — placement does not touch it
- timidity: unchanged; placement gives the data needed to test "did an agent abstain on evidence outside its
  own cell?" — a hypothesis for a pre-registered round, not a conclusion

132 tests pass. Endpoints: `GET /continuum/status`, `/continuum/agents`, `/continuum/search?q=&k=`.

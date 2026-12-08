# K3 store audit — the instrument the fabric map said was missing

**Date:** 2026-12-07 · **Where:** field laptop (NODE-004), read-only · **Tool:** `tools/k3_store_audit.py`

`FABRIC_UNIFICATION_MAP.md` on that host (NODE-004) says the `.k3` store cannot be read by `/k3/overlap`, so *"neither is
authoritative until something can read both."* This is that reader (`tools/k3_store_audit.py`), and this is what it measured.

## What each file actually is

Both layouts are taken from their own writers, not guessed:

| store | writer | layout |
|---|---|---|
| `swarm_v2_nand_fabric.turbovec` | `packed_ternary.rs::load` | 128-byte header `TURBOVEC`, u32 version/dim/vectors/bits, u64 `keys_off`, u32 `keys_len`; then `vectors` rows of `8 + (dim*bits+7)/8` bytes (f32 scale + f32 vmin prefix); doc-id keys as JSON at `keys_off` |
| `swarm_v2_nand_fabric.k3` | `nand_append.rs` | **no header and no keys**: a flat array, 2 trits per byte, one 4-bit nibble per trit, `00`=−1 `01`=0 `11`=+1, everything else illegal |

## Measured

```
.turbovec   207,364 vectors · dim 768 · 2 bits · 200 B/row · keys 207,364
            128 + 207,364 x 200 = 41,472,928 = keys_off          <- the header self-checks
.k3         767,616,965 B total
            60,450,128 B written (last non-zero byte at 60,450,127, one contiguous span)
            157,422 rows at 384 B (768 trits) = 60,450,048 B, + 80 B residue
            707,166,837 B of the file is ZERO - 92.1% is untouched capacity
alphabet    the written span contains exactly 9 byte values, all combinations of nibbles {0,1,3}
            100.00% legal trit pairs, 0 illegal nibbles
```

**The row count corroborates the other agent's note exactly:** it says "157,422 rows of live content"; the last written
byte divided by the 384-byte dense stride gives 157,422.

## The comparison — and why 35% would have been a lie

Sampled 2,019 matched row indices, 1,550,592 trits:

| measure | value |
|---|---|
| agreement | **0.3518** |
| chance agreement from each store's own marginals | **0.3523** |
| agreement − chance | **−0.0006** |
| marginals, `.turbovec` (−1 / 0 / +1) | 1.97% / 48.39% / 49.64% |
| marginals, `.k3` (−1 / 0 / +1) | 28.44% / 67.92% / 3.64% |

Shift sweep (the stores differ by 49,942 rows, so an offset was the obvious hypothesis): agreement stays at chance for
every tested shift — `0 → 0.3483`, `+49,942 → 0.3624`, `−49,942 → 0.3489`, `±1, ±10, ±1,000` all ≈ 0.35.

## Conclusion

1. **The `.k3` is not a ternary copy of the current canonical store**, at any alignment tested. Match-independence is
   exact (−0.0006 from chance), and the marginals are inverted: the packed store is 49.6% +1 and 2% −1; the `.k3` is
   28.4% −1 and 3.6% +1.
2. **It cannot be joined to a document id at all.** A key-set comparison is not "unavailable because the instrument is
   missing" — it is unavailable because the file contains no keys. `/k3/overlap`'s refusal is correct.
3. **It is 92% empty.** 707 MB of the 767 MB is zeros, so "767 MB dense" overstates what exists by ~13x. Any plan that
   budgets disk or load time against 767 MB should use **60.45 MB written / 157,422 rows**.
4. **`k3_retrieval.rs`'s 17-path fallback is unverifiable by construction** for this file: a reader cannot tell which
   corpus it just answered from. That is the real risk the map names — a 2,180-vector variant answering in the same
   shape — except here it applies to an 157,422-row store with no identity at all.

## What this does not settle

- **Whether the `.k3` is the only copy of pre-rewrite vectors.** It is not the *current* vectors; proving it is the only
  copy of older ones needs a keyed write (ids alongside trits) or a re-embed that can be diffed.
- **A 3-way comparison** against `swarm_v2_nand_fabric.tercode` (TRITCODE, which *does* carry keys) — that store was not
  present on this host at audit time.

## Method notes, because two of my own bugs are in this history

1. The first run passed the **turbovec** file handle into the `.k3` reader, decoded turbovec bytes at `.k3` offsets and
   reported 1,253,910 "illegal nibbles" and 48% agreement. That was a measurement of my bug. An alphabet scan
   (`k3_alphabet.py`) proved the live region is 100% legal trit pairs before the comparison was trusted.
2. A raw agreement of 0.35 sounds like partial agreement. Against the ternary chance baseline of 0.3523 it means **no
   agreement at all** — which is why the tool now reports marginals, chance, and agreement-minus-chance rather than a
   bare percentage.

---

# Third leg: `.tercode` (the keyed format) — and the join that was never impossible

The first audit said the key-set comparison was impossible *for the `.k3`* because it has no keys. But `.tercode` —
`swarm_v2_nand_fabric.tercode`, 49,721,774 B, present all along at the repo root — **does** carry keys, and it is
written from the engine's own trits (`-1→0, 0→1, +1→2`, 2 bits per trit, `packed_ternary.rs::TerStore`). So the join
is possible between the two keyed stores, and `tools/store_audit.py` now does all three.

## Headers, each self-checking

| store | bytes | vectors | bits/trit | stride | keys | `128 + vectors×stride == keys_off` |
|---|---|---|---|---|---|---|
| `.turbovec` | 51,380,686 | 207,364 | 2 | 200 B | 207,364 | ✅ |
| `.tercode` | 49,721,774 | 207,364 | 2 | 192 B | 207,364 | ✅ |
| `.k3` | 767,616,965 | 157,422 rows written | 4 | 384 B | **none** | n/a |

## 1. The key sets are identical — and both stores carry 625 duplicate rows

```
tercode vs turbovec:  unique 206,739 / 206,739 · shared 206,739 · only_a 0 · only_b 0 · jaccard 1.0
```

So `.tercode` covers `.turbovec` exactly. **206,739 unique ids across 207,364 rows = 625 duplicated ids**, which is the
discrepancy between the map's 206,739 and the header's 207,364 — not a stale count, but real duplicate rows in both
stores. A retrieval that returns both copies of an id will double-count it.

## 2. Key-matched content: related, but the keyed trit store is sign-only

```
1,200 shared keys · 921,600 trits
agreement 0.5156 · chance 0.2556 · minus_chance +0.2598
marginals tercode   -1 50.38%   0 0.00%   +1 49.62%
marginals turbovec  -1  1.96%   0 48.19%  +1 49.86%
```

Two things this says that a bare "51% agreement" would hide:

- The stores are **genuinely related** (+0.26 over chance): where the packed store says +1, tercode usually says +1.
- **`.tercode` contains no zero trits at all.** It is the sign of the vector, not the vector: its own writer docs admit
  a 4-level code "cannot carry the engine's zero trit, so the sign expansion is a different (sign-only)
  representation". In K3 logic `0` is UNKNOWN, so a store that cannot represent it is not the engine's alphabet either.

## 3. `.k3` is independent of both — the "only copy" question, answered

```
k3 vs tercode   (both are trits, no quantizer bridge)   agreement 0.1581 · chance 0.1596 · minus_chance -0.0015
k3 vs turbovec  (quantizer bridge, declared)            agreement 0.3537 · chance 0.3541 · minus_chance -0.0004
k3 marginals    -1 28.08%   0 68.26%   +1 3.66%
```

**Zero relationship at matched indices**, against both keyed stores. The `.k3` is therefore *not* a copy of either:

- It is **not redundant** — its 157,422 rows appear nowhere else, so it may indeed hold pre-rewrite content.
- It is **not attributable** — no keys, so nothing in it can be cited, joined, or diffed to a document.
- It is the **only store with zero trits at a realistic rate** (68.3%), i.e. the most engine-like content on the host,
  sitting in the one file that cannot name what it holds.

That inversion is the actual finding: *the keyed stores are sign-only, and the trit store is keyless.*

## What this changes

1. `.k3` may stay out of the canonical question — not because it is a rival, but because it is unattributable. Nothing
   should read it and claim a citation.
2. `.tercode` must not be described as "the engine's trits" in retrieval docs: it is the engine's **signs**. If a query
   depends on UNKNOWN (`0`) trits, tercode cannot express it and ranking differences will follow.
3. The 625 duplicate ids want de-duplication in both keyed stores, or every id-based score is doubled.

## Method notes (continued)

3. The first three-way run reported **3,028 trits for 1,514 rows** and a marginal of 193.4 — the `.k3` getter returns
   `(trits, illegal)` and only the *second* operand was unwrapped, so the tuple was zipped against a row. Both sides
   are unwrapped now and rows of unequal length are skipped rather than compared. The numbers above are from the
   corrected run; the broken run's figures are not quoted anywhere.

## 4. The 625 extra rows are 196 ids ingested up to four times

```
tercode : rows 207,364 · unique 206,739 · duplicate ids 196 · extra rows 625
turbovec: rows 207,364 · unique 206,739 · duplicate ids 196 · extra rows 625   (identical duplicate set)

  x4  src/trm_uefi_kernel/host_council_server/src/k3_shard.rs#0   (…#1 …#5 likewise x4)
  duplicates by source file (path prefix elided): FULL_RUST_GAP_ANALYSIS_20261204.md 41 · main.rs 33 · k3_shard.rs 24 · pointer_input.rs 15
```

Same chunk id, same text, four rows — an ingest that ran over the same file four times without a de-dupe key, not
four chunks that happen to share an id. Consequences worth stating plainly:

- a query whose best match is one of those chunks fills up to **4 of its top-k slots with identical text**, pushing
  distinct documents out of the answer while every score still looks correct;
- any "documents covered" count computed from rows overstates coverage by 625;
- the two keyed stores carry the *same* duplicate set, so this was not introduced by re-encoding.

**Not fixed from this side.** De-duplicating means rewriting another host's canonical store, which is that store's
owner's call — and the only safe form is a rebuild that keeps `vectors`, `keys` and `rows_end` consistent, followed by
the same audit. Recorded here so the fix is a rebuild, not an in-place truncation.

The engine's own corpus is a third population again: `/k3/status` reports
`source: kernel_knowledge_index.json` (on NODE-004), **199,218 documents**, state `warming` — neither the 207,364
stored rows nor the 206,739 distinct ids. So three counts describe one corpus, and no two agree.

## 5. The de-duplicating rebuild (task `t_81723822`, blocked on the owner)

`tools/dedupe_store_rebuild.py` collapses duplicate ids into a **new** file, never in place, and refuses to run without a
named approver. It was proven under `--conflict-policy last` (16.99 s): 207,669 rows -> 206,870, `self_consistent True`,
header FNV recomputed and matching, `sampled 301 · identical 301 · problems []`.

Two things it established that matter more than the rebuild itself:

1. **The store grew while it was being audited** — 207,364 rows / 49,721,774 B / FNV `0xbfd7290e…` at the first audit,
   207,669 / 49,798,830 B / `0xe743de62…` twenty-five minutes later. Every count in this document is a snapshot, and a
   real rebuild needs the writing kernel quiesced, because a candidate taken from a moving store is a candidate of a
   different store.
2. **The duplicates are not all duplicates.** 217 surplus rows are byte-identical copies (safe to collapse); **582 are
   not** — one document id naming two different vectors, median agreement 0.755 (+0.25 over chance), i.e. the chunk was
   re-embedded rather than re-encoded. Collapsing those means choosing which embedding survives, which is the store
   owner's decision, so the tool's default is `refuse` and it says exactly why:

```
refusing: 582 duplicate rows carry DIFFERENT bytes than their first copy, i.e. one document id names more than
one vector. Collapsing those silently picks a vector. Name a policy (--conflict-policy first|last) in the rebuild
record, or resolve those ids first.
```

The task holds the acceptance criteria (quiesced rebuild, `duplicate ids == 0`, a query that used to return 4 copies
returning 4 distinct ids, original kept as `.pre-dedupe` for rollback). It is a **blocked** card: nothing runs it until a
human names the policy.

## 6. Executed: the rebuild landed, in a quiesced window, on the owner's instruction

Policy **`last`** (keep the newest append), approved by the store's owner. The window was confirmed idle first — store
size unchanged across 15 s — then the supervisor was stopped **before** the kernel, because `swarm_supervisor.py`
respawns it: killing the kernel alone brought it back as pid 2912 within seconds and the swap's precondition check
refused, correctly. A kernel launched from `start_platform.bat` over SSH also died with the session, so the restart went
through `Start-ScheduledTask TRM-Swarm-Supervisor`, which lives in its own session.

| | before | after |
|---|---|---|
| `.turbovec` served by the kernel | 243,611 rows · 60,592,008 B | **242,812 rows · 60,149,501 B** |
| `.tercode` | 207,669 rows · 49,798,830 B | **206,870 rows · 49,398,845 B** |
| duplicate ids | 275 (799 surplus rows) | **0** |
| query `duplicate ids in the store` | 17 distinct of 20 | **20 distinct of 20** |
| query `k3 shard append trits…` | 18 distinct of 20 | **20 distinct of 20** |
| query `build the kernel with cargo` | 19 distinct of 20 | **20 distinct of 20** |

Re-parsed after the swap with `tools/dedupe_store_rebuild.py` (`rows == unique == 242,812/206,870`, `duplicate ids 0`,
`self_consistent True`), by the kernel's own `/k3/retrieve` reporting `store.vectors 242,812`, and by the three
acceptance queries above. Originals are kept as `swarm_v2_nand_fabric.{turbovec,tercode}.pre-dedupe`; rollback is a
rename back after stopping the supervisor.

**The restart also fixed the tailnet outage that caused five platform motions.** The kernel now listens on
`127.0.0.1` **and** `100.123.215.119` because the supervisor applied `TRM_PEER_BIND`/`TRM_BIND_HOST_2`; direct launches
bound loopback only, which is why the fabric saw NODE-004 as down while its own `curl` answered `status: HEALTHY`.
`/fabric/scorecard` (`trm_uefi_kernel/host_council_server/src/fabric_dispatch.rs`) re-measured 32 checks, `UNREACHABLE 0`, `0 disagreements`; motions `#1029–#1032` were sealed
against that measurement. `#1024` and `#1034` stay open: both ask who owns the peer's findings, which its own loop does.

**Two caveats that outlive this rebuild.** `last` is evidence-supported, not proven — within-era agreement was 0.91, so
the copies were not deterministic re-encodes and an earlier build embedded by a *different encoder* would need dropping
wholesale rather than resolving id by id. And `.tercode` is a 03:02 snapshot while `.turbovec` was live until 09:29, so
the two stores now differ by ~36k rows; if `.tercode` is meant to mirror the corpus, it needs the ingest run again.


# K3 store audit — the instrument the fabric map said was missing

**Date:** 2026-12-07 · **Where:** field laptop (NODE-004), read-only · **Tool:** `tools/k3_store_audit.py`

`docs/FABRIC_UNIFICATION_MAP.md` on that host says the `.k3` store cannot be read by `/k3/overlap`, so *"neither is
authoritative until something can read both."* This is that reader, and this is what it measured.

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

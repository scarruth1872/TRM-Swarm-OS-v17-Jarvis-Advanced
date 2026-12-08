"""dedupe_era_analysis.py - decide the duplicate-conflict policy on evidence, not preference, before a rebuild.

Where this fits: `tools/dedupe_store_rebuild.py` refuses to collapse duplicate ids whose bytes differ, because one
document id naming two vectors means choosing which embedding survives. This tool answers "which one is stale?" from the
store alone - no encoder, no corpus, no rebuild. Copies written near each other in row order are from the same build;
if those agree much better than copies from different builds, the duplicates are write eras and the older eras are stale.

Measured on NODE-004's `swarm_v2_nand_fabric.tercode` (207,669 rows, 275 duplicate ids, 1,379 pairs):
  within 64 rows  median agreement 0.9076 · 65-1k 0.7357 · >1k 1.0000
  odd-one-out per id: oldest is the outlier 62 · newest 16 · neither 57
  => supports --conflict-policy last, and does NOT prove it: within-era agreement is 0.91, so the embeddings are not
     deterministic re-encodes of identical text. Read the caveat before trusting the conclusion.


If duplicates were "the same text embedded once per build", copies cluster by era: copies written near each other in row
order agree almost perfectly, and copies from an earlier build agree only through their shared text. That is testable
from the store alone - no encoder, no corpus, no guessing - and it decides the policy on evidence:

  * cross-era agreement ~0.75 + within-era ~1.0  -> older eras are STALE re-embeddings, keep the newest
  * all pairs ~0.75 with no within-era structure  -> unrelated vectors sharing a key; the id is broken, not stale
  * all pairs ~1.0                                -> pure re-encode drift, any copy is fine
"""
import collections
import json
import struct
import sys
from pathlib import Path

p = Path(sys.argv[1])
with p.open("rb") as f:
    h = f.read(128)
dim = struct.unpack_from("<I", h, 12)[0]
vectors = struct.unpack_from("<I", h, 16)[0]
bits = struct.unpack_from("<I", h, 20)[0]
stride = struct.unpack_from("<I", h, 24)[0]
keys_off = struct.unpack_from("<Q", h, 32)[0]
keys_len = struct.unpack_from("<I", h, 40)[0]
with p.open("rb") as f:
    f.seek(keys_off)
    keys = json.loads(f.read(keys_len).decode("utf-8", "replace"))["keys"]

positions = collections.defaultdict(list)
for i, k in enumerate(keys):
    positions[k].append(i)
dups = {k: v for k, v in positions.items() if len(v) > 1}

fh = p.open("rb")


def trits(i):
    fh.seek(128 + i * stride)
    blob = fh.read(stride)
    out = []
    for j in range(dim):
        c = (blob[(j * bits) // 8] >> ((j * bits) % 8)) & ((1 << bits) - 1)
        out.append(-1 if c == 0 else (0 if c == 1 else 1))
    return out


def agree(a, b):
    n = len(a)
    ca, cb = collections.Counter(a), collections.Counter(b)
    chance = sum((ca[t] / n) * (cb[t] / n) for t in (-1, 0, 1))
    return sum(1 for x, y in zip(a, b) if x == y) / n, chance


gap_pairs = []      # (row_gap, agreement, chance) for every pair of copies of one id
within = []         # agreement where the two copies are adjacent in row order AND close together
across = []         # agreement where the copies are far apart in row order
for key, idxs in dups.items():
    if len(idxs) < 2 or len(idxs) > 8:
        continue
    rows = [trits(i) for i in idxs]
    for a in range(len(idxs)):
        for b in range(a + 1, len(idxs)):
            ag, ch = agree(rows[a], rows[b])
            gap = idxs[b] - idxs[a]
            gap_pairs.append((gap, ag, ch))
            (within if gap <= 64 else across).append(ag)

print(f"store rows {vectors:,}  duplicate ids {len(dups)}  pairs compared {len(gap_pairs):,}")
if not gap_pairs:
    raise SystemExit("no pairs")

gaps = sorted(g for g, _, _ in gap_pairs)
print(f"row gap between copies: min {gaps[0]}  median {gaps[len(gaps)//2]}  max {gaps[-1]}")
print(f"pairs whose copies sit within 64 rows of each other: {len(within)}")
if within:
    w = sorted(within)
    print(f"  within-era agreement: min {w[0]:.4f} median {w[len(w)//2]:.4f} max {w[-1]:.4f}")
if across:
    a = sorted(across)
    print(f"  cross-era  agreement: min {a[0]:.4f} median {a[len(a)//2]:.4f} max {a[-1]:.4f}")

# the decisive shape test: does agreement FALL with row distance?
buckets = collections.defaultdict(list)
for gap, ag, _ in gap_pairs:
    b = "<=64" if gap <= 64 else ("65-1k" if gap <= 1000 else (">1k" if gap <= 100_000 else ">100k"))
    buckets[b].append(ag)
print("\nagreement by row distance between copies:")
for b in ("<=64", "65-1k", ">1k", ">100k"):
    if buckets.get(b):
        v = sorted(buckets[b])
        print(f"  {b:>6}: n={len(v):<6} median {v[len(v)//2]:.4f}  min {v[0]:.4f}  max {v[-1]:.4f}")

# which copy is the odd one out? the newest is idxs[-1]; count ids where it agrees least with the rest
odd_newest = odd_oldest = neither = 0
for key, idxs in dups.items():
    if len(idxs) < 3 or len(idxs) > 6:
        continue
    rows = [trits(i) for i in idxs]
    scores = []
    for a in range(len(idxs)):
        tot = 0.0
        for b in range(len(idxs)):
            if a != b:
                tot += agree(rows[a], rows[b])[0]
        scores.append(tot / (len(idxs) - 1))
    if scores[-1] < min(scores[:-1]) - 1e-9:
        odd_newest += 1
    elif scores[0] < min(scores[1:]) - 1e-9:
        odd_oldest += 1
    else:
        neither += 1
print(f"\nodd-one-out per id (>=3 copies): newest is odd {odd_newest}  oldest is odd {odd_oldest}  neither {neither}")
print(f"  (oldest being the outlier means the early builds are the stale ones: keep the newest)")

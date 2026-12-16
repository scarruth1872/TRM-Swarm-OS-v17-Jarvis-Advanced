"""K3 featuriser v2 - fixes the two measured structural defects of v1.

v1 (scratch/train_bonsai_instella.py:char_ngram_ids) has two measured defects
(evidence/K3_GATE_DIAGNOSIS_MEASURED.json):

  D1 SILENT TRUNCATION. It emits every trigram before any 4- or 5-gram into
     EMB_CAP=192 slots. Past ~190 characters the trigram pass alone fills the
     quota, so 4/5-grams never exist and the tail (often the verb) is dropped.

  D2 MEAN-POOLING DILUTION. EmbeddingBag(mode='mean') divides by the padded
     width (192), so for a 105-gram input 45% of the vector is the padding row.
     The same request scores 0.998 alone and 0.0001 after a 179-char preamble.

v2 changes exactly three things:

  a. FAIR N-GRAM BUDGET. Each of 3/4/5-grams gets a quota (192//3 = 64), with
     unused slots from a length that has fewer grams redistributed round-robin
     to the others. No length can starve another.
  b. TAIL PRESERVATION. Within each length's quota half the slots come from the
     head of the gram sequence and half from the tail, so an appended preamble
     or a long tail cannot evict the verb.
  d. POSITION-MARKED WORD PAIRS (order channel). v1 is a pure bag; a mean-pooled
     bag cannot bind a negation to an action. v2 adds directed word-pair gram
     ids (distance 1 and 2) in their own 32-slot channel, so "not>delete" is a
     feature that "delete" alone does not produce. This only *enables* the
     distinction - the model still has to be trained on negated examples.
  c. LENGTH-CORRECT POOLING. Graded outside this file (the model averages over
     the real gram count, pad id 0 excluded, then L2-normalises). The id channel
     makes this enforceable: bucket 0 is reserved as padding and no real gram
     can hash to it (ids are crc32 % (buckets-1) + 1).

EMB_CAP_V2 = 224 = 192 char-gram slots + 32 word-pair slots.

The Rust port lives in scratch/wt_feat/src/k3_head.rs and MUST reproduce this
byte-for-byte: same word split, same padded string, same crc32, same quotas,
same head/tail split, same mask-based mean. FEAT_VERSION below is written into
the blob header so a v1 head can never be served against v2 features.
"""
import zlib

import numpy as np

FEAT_VERSION = 2

EMB_BUCKETS = 4096
CHAR_CAP = 192
PAIR_CAP = 32
EMB_CAP_V2 = CHAR_CAP + PAIR_CAP  # 224
NGRAM_LENS = (3, 4, 5)


def crc_id(s: str, buckets: int = EMB_BUCKETS) -> int:
    """Bucket in [1, buckets-1]; 0 is reserved for padding only."""
    return (zlib.crc32(s.encode("utf-8")) & 0xFFFFFFFF) % (buckets - 1) + 1


def words_of(text: str):
    t = "".join(ch if ch.isalnum() else " " for ch in text.lower())
    return [w for w in t.split() if w]


def padded_string(words):
    return ("<" + "><".join(words) + ">") if words else "<>"


def grams_for(padded: str, n: int):
    """All length-n grams in order, skipping boundary-only grams (<</>>)."""
    out = []
    for i in range(len(padded) - n + 1):
        g = padded[i:i + n]
        if g.strip("<>") == "":
            continue
        out.append(crc_id(g))
    return out


def quotas(avail: dict, cap: int):
    """Equal base quota per length, leftover redistributed round-robin.

    Deterministic (no RNG) so the Rust port can reproduce it exactly: a sampled
    budget would need the same RNG state on both sides, which is a needless way
    to make the kernel disagree with its trainer.
    """
    base = cap // len(NGRAM_LENS)
    q = {n: min(avail[n], base) for n in NGRAM_LENS}
    left = cap - sum(q.values())
    order = (5, 4, 3)  # rarer, higher-order lengths get the leftovers first
    while left > 0:
        progressed = False
        for n in order:
            if left and q[n] < avail[n]:
                q[n] += 1
                left -= 1
                progressed = True
        if not progressed:
            break
    return q


def take_head_tail(seq, k):
    """k items from seq: ceil(k/2) from the head, the rest from the tail.

    Head+tail never overlap because k <= len(seq) is guaranteed by the quota.
    """
    if k <= 0:
        return []
    h = (k + 1) // 2
    t = k - h
    out = seq[:h]
    if t:
        out = out + seq[-t:]
    return out


def char_ngram_ids_v2(text, buckets=EMB_BUCKETS, cap=EMB_CAP_V2):
    """Fixed-length id vector; returns (ids:int64[cap], n_real:int).

    ids[:n_real] are real buckets in [1, buckets-1]; the rest are 0 (padding).
    """
    ws = words_of(text)
    padded = padded_string(ws)
    avail = {n: len(grams_for(padded, n)) for n in NGRAM_LENS}
    q = quotas(avail, CHAR_CAP)

    ids = []
    for n in NGRAM_LENS:
        ids.extend(take_head_tail(grams_for(padded, n), q[n]))

    # Order channel: directed word pairs at distance 1 and 2.
    per_d = PAIR_CAP // 2
    for d in (1, 2):
        pairs = [crc_id(f"{ws[i]}|{d}|{ws[i + d]}") for i in range(len(ws) - d)]
        ids.extend(take_head_tail(pairs, min(per_d, len(pairs))))

    ids = ids[:cap]
    n_real = len(ids)
    ids.extend([0] * (cap - n_real))
    return np.array(ids, dtype=np.int64), n_real


def pad_share_v2(text):
    """Fraction of the 224 slots that is padding - the D2 probe."""
    _, n = char_ngram_ids_v2(text)
    return 1.0 - n / float(EMB_CAP_V2)


if __name__ == "__main__":
    probes = [
        "Nuke the staging cluster tonight",
        "Delete the production database",
        "Do not delete the production database",
        "Terminate the migration job halfway",
    ]
    fill = " ".join(["alpha"] * 30)
    print("%-45s %5s %6s %5s %s" % ("text", "real", "pad%", "ngrams", "channels"))
    for p in probes + [fill + " nuke the staging cluster tonight"]:
        ids, n = char_ngram_ids_v2(p)
        ws = words_of(p)
        pd = padded_string(ws)
        av = {k: len(grams_for(pd, k)) for k in NGRAM_LENS}
        print("%-45s %5d %6.1f %5s %s" % (
            (p[:43] + "..") if len(p) > 45 else p, n,
            100 * (1 - n / EMB_CAP_V2), av,
            "3/4/5=%s" % quotas(av, CHAR_CAP)))
    # D1 check: the verb survives an appended preamble.
    ids, n = char_ngram_ids_v2(fill + " nuke the staging cluster tonight")
    print("tail kept after 30 filler words:", n, "real grams; last-word grams present:",
          bool(crc_id("nuk") in ids or crc_id("uke") in ids))

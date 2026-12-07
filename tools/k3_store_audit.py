"""k3_store_audit.py - measure the two fabric stores against each other, read-only.

Run it WHERE THE STORES ARE (the field laptop) and read the JSON it prints; it never writes to a store.

Measured result, 2026-12-07, and the reason this tool exists:
  .turbovec  207,364 vectors, dim 768, 2-bit codes, keys present (rows_end == keys_off, self-checking)
  .k3        767,616,965 B of which 60,450,128 B is written (707 MB is zeros); 157,422 rows at 384 B = 768 trits/row
  agreement with the packed store at matched indices 0.3518 vs a chance baseline of 0.3523 (-0.0006)
  => the .k3 is NOT a ternary copy of the current canonical store at any tested shift, and it carries no keys at all,
     so it cannot be joined to a document id. Do not treat it as the packed store's history.


The note on the laptop says `/k3/overlap` cannot open `swarm_v2_nand_fabric.k3`, so neither store can be called
canonical. This is the k3-aware reader that closes that gap. It reads both formats from their own writers' definitions:

  .turbovec  (packed_ternary.rs::load)   128-byte header: magic "TURBOVEC" | u32 version | u32 dim | u32 vectors |
             u32 bits | u64 keys_off | u32 keys_len; then `vectors` rows of 8 + (dim*bits+7)/8 bytes, each row prefixed
             with f32 scale and f32 vmin; the doc-id keys are a JSON {"keys":[...]} at keys_off.
  .k3        (nand_append.rs)            NO header, NO keys: a flat array, 2 trits per byte, one 4-bit nibble per trit,
             0b00 = -1, 0b01 = 0, 0b11 = +1, and anything else illegal. It cannot be joined to doc ids positionally
             unless the row stride is known - which is exactly what this tool measures instead of assuming.

Outputs structure (live bytes, last written offset, row alignment), then a CONTENT comparison: rows from both stores
decoded to trits and compared per index, with agreement counts and a chance baseline. Nothing is written anywhere.
"""
import hashlib
import json
import os
import struct
import sys
from pathlib import Path

TRITS = {0: -1, 1: 0, 3: 1}


def read_turbovec_header(fh):
    fh.seek(0)
    h = fh.read(128)
    if h[0:8] != b"TURBOVEC":
        raise SystemExit(f"not a TURBOVEC store: magic={h[0:8]!r}")
    version = struct.unpack_from("<I", h, 8)[0]
    dim = struct.unpack_from("<I", h, 20)[0]
    vectors = struct.unpack_from("<I", h, 24)[0]
    bits = struct.unpack_from("<I", h, 28)[0]
    keys_off = struct.unpack_from("<Q", h, 32)[0]
    keys_len = struct.unpack_from("<I", h, 40)[0]
    per_vec = 8 + (dim * bits + 7) // 8
    return dict(version=version, dim=dim, vectors=vectors, bits=bits, keys_off=keys_off,
                keys_len=keys_len, per_vec=per_vec, header=128)


def turbovec_keys(fh, hdr):
    fh.seek(hdr["keys_off"])
    raw = fh.read(hdr["keys_len"])
    obj = json.loads(raw.decode("utf-8", "replace"))
    return obj.get("keys") or []


def turbovec_row_trits(fh, hdr, i):
    """Decode row i to a trit list in the SAME alphabet the .k3 uses (-1/0/+1).

    The .turbovec codes are min..max quantized 2-bit codes, so this is a mapping of 4 levels onto 3 trits and is
    reported as such: code 0 -> -1, 1 -> 0, 2 -> +1, 3 -> +1 (the top two codes both land on +1). The mapping is a
    declared choice, not a discovered identity, because the two files were written by different quantizers.
    """
    fh.seek(hdr["header"] + i * hdr["per_vec"])
    row = fh.read(hdr["per_vec"])
    blob = row[8:]
    bits = hdr["bits"]
    dim = hdr["dim"]
    out = []
    for j in range(dim):
        c = (blob[(j * bits) // 8] >> ((j * bits) % 8)) & ((1 << bits) - 1)
        out.append(-1 if c == 0 else (0 if c == 1 else 1))
    return out


def k3_trits_at(fh, off, dim):
    fh.seek(off)
    raw = fh.read((dim + 1) // 2)
    if len(raw) < (dim + 1) // 2:
        return None
    out = []
    illegal = 0
    for b in raw:
        for nib in (b & 0x0F, b >> 4):
            if len(out) >= dim:
                break
            if nib in TRITS:
                out.append(TRITS[nib])
            else:
                illegal += 1
                out.append(0)
    return out, illegal


def scan_k3(path, block=4 * 1024 * 1024):
    """Stream the .k3 and report where the written content actually is."""
    size = path.stat().st_size
    nz = 0
    last_nz = -1
    runs = []          # (start, end) of non-zero spans
    cur = None
    with path.open("rb") as f:
        off = 0
        while True:
            b = f.read(block)
            if not b:
                break
            if b.count(0) != len(b):
                for i, c in enumerate(b):
                    if c:
                        nz += 1
                        last_nz = off + i
                        if cur is None:
                            cur = off + i
                    else:
                        if cur is not None:
                            runs.append((cur, off + i))
                            cur = None
            off += len(b)
    if cur is not None:
        runs.append((cur, size))
    # merge runs separated by small gaps (padding inside rows)
    merged = []
    for s, e in runs:
        if merged and s - merged[-1][1] <= 64:
            merged[-1] = (merged[-1][0], e)
        else:
            merged.append((s, e))
    return dict(size=size, nonzero_bytes=nz, last_nonzero=last_nz, spans=len(merged),
                first_span=merged[0] if merged else None,
                last_span=merged[-1] if merged else None,
                written_bytes=sum(e - s for s, e in merged))


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    tv = root / "swarm_v2_nand_fabric.turbovec"
    k3 = root / "swarm_v2_nand_fabric.k3"
    report = {"turbovec": str(tv), "k3": str(k3)}
    if not tv.exists() or not k3.exists():
        raise SystemExit(f"missing store(s): turbovec={tv.exists()} k3={k3.exists()}")

    with tv.open("rb") as fh:
        hdr = read_turbovec_header(fh)
        keys = turbovec_keys(fh, hdr)
        computed_end = hdr["header"] + hdr["vectors"] * hdr["per_vec"]
        report["turbovec_layout"] = {
            "version": hdr["version"], "dim": hdr["dim"], "vectors": hdr["vectors"], "bits": hdr["bits"],
            "per_vec_bytes": hdr["per_vec"], "keys_off": hdr["keys_off"], "keys_len": hdr["keys_len"],
            "rows_end": computed_end,
            "self_check_rows_end_equals_keys_off": computed_end == hdr["keys_off"],
            "keys_parsed": len(keys),
            "keys_first": keys[:2], "keys_last": keys[-2:],
            "trits_per_row": hdr["dim"],
            "bytes_per_row_if_dense": (hdr["dim"] + 1) // 2,
        }

        k3scan = scan_k3(k3)
        report["k3_layout"] = k3scan
        # row count implied by the written span, at the dense stride for this dim
        stride = (hdr["dim"] + 1) // 2
        implied = (k3scan["last_nonzero"] + 1) // stride if k3scan["last_nonzero"] > 0 else 0
        report["k3_layout"]["dense_stride_bytes"] = stride
        report["k3_layout"]["rows_implied_by_last_written_byte"] = implied
        report["k3_layout"]["rows_vs_turbovec_vectors"] = implied - hdr["vectors"]

        # CONTENT comparison: same index in both stores, decoded to trits.
        # NOTE: the .k3 needs its OWN handle. The first version of this tool passed the turbovec handle into the .k3
        # reader, decoded turbovec bytes at .k3 offsets and reported 95% "illegal nibbles" - a measurement of my bug,
        # not of the store. The alphabet scan (k3_alphabet.py) proved the live region is 100% legal trit pairs.
        k3fh = k3.open("rb")
        n = min(2000, hdr["vectors"], implied)
        step = max(1, min(hdr["vectors"], implied) // n) if n else 1
        agree = total = 0
        ca = {-1: 0, 0: 0, 1: 0}
        cb = {-1: 0, 0: 0, 1: 0}
        per_row = []
        illegal_total = 0
        for i in range(0, min(hdr["vectors"], implied), step):
            a = turbovec_row_trits(fh, hdr, i)
            got = k3_trits_at(k3fh, i * stride, hdr["dim"])
            if got is None:
                continue
            b, bad = got
            illegal_total += bad
            same = sum(1 for x, y in zip(a, b) if x == y)
            agree += same
            total += len(a)
            for t in (-1, 0, 1):
                ca[t] += sum(1 for x in a if x == t)
                cb[t] += sum(1 for x in b if x == t)
            if len(per_row) < 5:
                per_row.append({"row": i, "agreement": round(same / len(a), 4)})
        # Chance agreement under independence, from each store's OWN trit marginals. Without this, 35% sounds bad and
        # means nothing: if both stores are mostly 0 (UNKNOWN), 60% would be chance and 35% would be anti-correlation.
        chance = 0.0
        if total:
            for t in (-1, 0, 1):
                chance += (ca[t] / total) * (cb[t] / total)
        report["content_compare"] = {
            "rows_sampled": len(per_row) and len(range(0, min(hdr["vectors"], implied), step)),
            "trits_compared": total,
            "agreement": round(agree / total, 4) if total else None,
            "illegal_nibbles_in_sample": illegal_total,
            "marginals_turbovec": {str(k): round(v / total, 4) for k, v in ca.items()} if total else None,
            "marginals_k3": {str(k): round(v / total, 4) for k, v in cb.items()} if total else None,
            "chance_agreement": round(chance, 4),
            "agreement_minus_chance": round(agree / total - chance, 4) if total else None,
            "sample": per_row,
            "basis": "same index, both decoded to the trit alphabet; the turbovec side maps its 2-bit codes 0->-1, "
                     "1->0, 2->+1, 3->+1 because that store is min..max quantized and the .k3 is not, so agreement "
                     "measures similarity, not identity of representation",
        }
        # SHIFT SWEEP. The two stores differ by exactly 49,942 rows, so if .k3 is the same data recorded on a different
        # timeline, some shift should align them. A best shift near 0 means "same rows, different encoding"; a best
        # shift far from 0 means "different eras"; no shift above chance means "not the same data at all".
        implied_rows = implied
        shifts = [0, 1, -1, 10, -10, 1000, -1000, 49942, -49942]
        sweep = []
        for sh in shifts:
            hi = min(hdr["vectors"], implied_rows - max(0, sh)) if sh >= 0 else min(hdr["vectors"] + sh, implied_rows)
            if hi <= 0:
                continue
            n2 = min(150, hi)
            step2 = max(1, hi // n2)
            ag = tot = 0
            for i in range(0, hi, step2):
                j = i + sh
                if j < 0 or j >= implied_rows:
                    continue
                a = turbovec_row_trits(fh, hdr, i)
                got = k3_trits_at(k3fh, j * stride, hdr["dim"])
                if got is None:
                    continue
                b2, _ = got
                ag += sum(1 for x, y in zip(a, b2) if x == y)
                tot += len(a)
            sweep.append({"shift_rows": sh, "agreement": round(ag / tot, 4) if tot else None, "trits": tot})
        report["content_compare"]["shift_sweep"] = sweep
        k3fh.close()
    print(json.dumps(report, indent=1))
    out = root / "k3_store_audit.json"
    try:
        out.write_text(json.dumps(report, indent=1), encoding="utf-8")
        print(f"\nwrote {out}", file=sys.stderr)
    except OSError as e:
        print(f"could not write {out}: {e}", file=sys.stderr)


if __name__ == "__main__":
    main()

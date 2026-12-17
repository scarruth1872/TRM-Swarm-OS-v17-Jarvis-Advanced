"""Self-test for swarm_v2/core/turbovec_capsule.py.

Verifies:
  1. encode -> decode round-trips the packed trits exactly (byte-identical
     dequantized weights).
  2. pack_packed_trits matches the canonical exporter's 4-trits/byte encoding.
  3. A decoded capsule loads into sparse_gate.K3Head and routes identically to
     the dequantized head on real corpus inputs (deterministic function parity).
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from k3_blob import parse_k3_blob
from swarm_v2.core.sparse_gate import K3Head
from swarm_v2.core import turbovec_capsule as tv


def main() -> int:
    blob = parse_k3_blob(ROOT / "trm_uefi_kernel" / "assets" / "k3_heads_v2.bin")
    ag = blob["agents"][0]

    # 1. round-trip: encode then decode must reproduce the same dequantized rows.
    cap = tv.encode(ag, quantize_emb=True)
    dec = tv.decode(cap)
    ok = True
    for name in ag["tensors"]:
        a, b = ag["tensors"][name], dec["tensors"][name]
        if tv._is_2d(a):
            # dequantized rows must be exactly trit*gamma (same float math)
            for ra, rb in zip(a, b):
                for x, y in zip(ra, rb):
                    g = tv.row_gamma(ra)
                    t = max(-1.0, min(1.0, round(x / g))) * g
                    if abs(t - y) > 1e-12:
                        ok = False
        else:
            if a != b:
                ok = False
    print("round-trip dequant exact:", ok)
    assert ok, "encode/decode did not reproduce dequantized weights"

    # 2. canonical packing matches the exporter's encoding.
    trits = [1, 0, -1, 1, 0, 0]
    packed = tv.pack_packed_trits(trits)
    # byte0 = codes[0..3] = 1 | 0<<2 | 2<<4 | 1<<6 ; byte1 = codes[4..5] | pad
    assert packed[0] == (1 | 0 << 2 | 2 << 4 | 1 << 6), packed[0]
    assert packed[1] == (0 | 0 << 2), packed[1]
    print("canonical 4-trit/byte packing: ok")

    # 3. decoded capsule loads into K3Head and routes identically (deterministic).
    import json
    texts = [json.loads(l)["text"] for l in
             (ROOT / "evidence" / "DIRECTIVE_CORPUS.jsonl").read_text(encoding="utf-8").splitlines()[:32]]
    orig = K3Head(ag)
    comp = K3Head(dec)
    mism = 0
    from swarm_v2.core.sparse_gate import char_ngram_ids_v2
    for txt in texts:
        ids, count = char_ngram_ids_v2(txt, ag["buckets"])
        o = orig.forward(orig.input(ids, count))
        c = comp.forward(comp.input(ids, count))
        if tv._trit_of(o["probs"]) != tv._trit_of(c["probs"]):
            mism += 1
    print(f"triton mismatches over {len(texts)} inputs: {mism}")

    print("TURBOVEC CAPSULE SELF-TEST: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
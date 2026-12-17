"""TurboVec capsule — the canonical compressed K3 head format.

A *capsule* is a K3 head's agent dict with its 2-D weight matrices quantized to
balanced ternary trits {-1, 0, +1} using the repo's TurboVec scheme
(swarm_v2/core/export_trm7m_turbovec_158.py):

    per-row gamma = mean(|row|) + 1e-9
    trit          = clip(round(W / gamma), -1, +1)
    dequant(W)    = trit * gamma

1-D tensors (biases, norm.w, gate.b, ...) stay FP32.  The dequantized head is a
plain agent dict, so it loads straight into `sparse_gate.K3Head` — no runtime
changes.  This is the storage / routing / transport format; it is NOT intended
for high-fidelity expert selection (see the parity report).

The packed on-disk form (2 bits/trit, 4 trits/byte) mirrors the canonical
exporter exactly:  0 -> 00b, +1 -> 01b, -1 -> 10b.

Parity is measured, not assumed: `parity_report` compares the original head and
the dequantized head over held-out inputs (weight rel-L2, gate-Trit agreement,
top-2 expert-set agreement).
"""
from __future__ import annotations

import json
import math
import random
from pathlib import Path
from typing import Optional

CAPSULE_VERSION = 1
TRIT_ENCODING = "0->00b, +1->01b, -1->10b (2 bits/trit, 4 trits/byte)"


# ---------------------------------------------------------------------------
# quantization math (repo TurboVec)
# ---------------------------------------------------------------------------
def row_gamma(row) -> float:
    """Per-row scale = mean(|row|) + 1e-9 (matches the canonical exporter)."""
    return (sum(abs(v) for v in row) / len(row) + 1e-9) if row else 1e-9


def quantize_matrix(rows):
    """Quantize a 2-D matrix -> (packed_trits: bytes, gammas: list[float]).

    Trits are packed 4-per-byte using the canonical encoding.  Returns the raw
    packed bytes and the per-row FP32 scales; `dequantize_matrix` rebuilds the
    dequantized rows from these.
    """
    gammas = []
    codes = bytearray()  # one 2-bit code per trit, row-major
    for row in rows:
        g = row_gamma(row)
        gammas.append(g)
        for v in row:
            t = round(v / g)
            t = -1 if t < -1 else 1 if t > 1 else int(t)
            codes.append(0 if t == 0 else 1 if t == 1 else 2)
    packed = _pack_codes(codes)
    return packed, gammas


def dequantize_matrix(packed: bytes, gammas, n_rows: int, n_cols: int):
    """Rebuild dequantized rows from packed trits + per-row scales."""
    codes = _unpack_codes(packed, n_rows * n_cols)
    rows = []
    for i in range(n_rows):
        g = gammas[i]
        rows.append([_code_to_trit(codes[i * n_cols + j]) * g for j in range(n_cols)])
    return rows


def _code_to_trit(c: int) -> int:
    return 1 if c == 1 else -1 if c == 2 else 0


def _pack_codes(codes) -> bytes:
    """Pack a sequence of 2-bit codes into bytes, 4 per byte, LSB-first.
    Pads the final byte with zero codes so partial groups are safe."""
    n = len(codes)
    pad = (4 - (n % 4)) % 4
    codes = list(codes) + [0] * pad
    out = bytearray()
    for i in range(0, len(codes), 4):
        b = codes[i] | (codes[i + 1] << 2) | (codes[i + 2] << 4) | (codes[i + 3] << 6)
        out.append(b)
    return bytes(out)


def _unpack_codes(packed: bytes, n_codes: int):
    codes = []
    for b in packed:
        codes.append(b & 3)
        codes.append((b >> 2) & 3)
        codes.append((b >> 4) & 3)
        codes.append((b >> 6) & 3)
    return codes[:n_codes]


def pack_packed_trits(trits) -> bytes:
    """Canonical `pack_trits`: map {-1,0,1} to {0,1,2} then 4 trits/byte."""
    codes = bytearray(len(trits))
    for i, t in enumerate(trits):
        codes[i] = 1 if t == 1 else 2 if t == -1 else 0
    return _pack_codes(codes)


# ---------------------------------------------------------------------------
# capsule encode / decode
# ---------------------------------------------------------------------------
def _is_2d(val) -> bool:
    return isinstance(val, list) and len(val) > 1 and isinstance(val[0], list)


def encode(agent: dict, quantize_emb: bool = True) -> dict:
    """Quantize an agent dict into a TurboVec capsule.

    `quantize_emb=False` keeps the `emb` matrix FP32 (scenario B in the parity
    report: ~2x lower weight error, better expert fidelity, less compression).
    """
    packed_meta = {}
    fp32 = {}
    for name, val in agent["tensors"].items():
        if _is_2d(val) and not (name == "emb" and not quantize_emb):
            packed, gammas = quantize_matrix(val)
            n_rows, n_cols = len(val), len(val[0])
            packed_meta[name] = {
                "shape": [n_rows, n_cols],
                "gammas": gammas,
                "packed_b64": _b64(packed),
            }
        else:
            fp32[name] = val  # 1-D stays FP32 (blob stores 1-D as [[flat]])
    capsule = {
        "capsule_version": CAPSULE_VERSION,
        "format": "turbovec",
        "quantize_emb": quantize_emb,
        "trits": TRIT_ENCODING,
        "name": agent["name"],
        "dim": agent["dim"],
        "state_dim": agent["state_dim"],
        "n_experts": agent["n_experts"],
        "buckets": agent["buckets"],
        "feat_version": agent["feat_version"],
        "meta": packed_meta,
        "fp32": fp32,
    }
    return capsule


def decode(capsule: dict) -> dict:
    """Rebuild an agent dict from a capsule. Output loads into K3Head unchanged."""
    tensors = dict(capsule.get("fp32", {}))
    for name, m in capsule["meta"].items():
        n_rows, n_cols = m["shape"]
        packed = _unb64(m["packed_b64"])
        tensors[name] = dequantize_matrix(packed, m["gammas"], n_rows, n_cols)
    agent = {k: capsule[k] for k in
             ("name", "dim", "state_dim", "n_experts", "buckets", "feat_version")}
    agent["tensors"] = tensors
    return agent


# ---------------------------------------------------------------------------
# base64 helpers (packed trits are binary; keep the capsule JSON-portable)
# ---------------------------------------------------------------------------
import base64


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


def _unb64(s: str) -> bytes:
    return base64.b64decode(s.encode("ascii"))


# ---------------------------------------------------------------------------
# parity: weight rel-L2 + function (Trit / expert) agreement
# ---------------------------------------------------------------------------
def _flatten(val):
    if not val:
        return []
    if isinstance(val[0], list):
        return list(val[0]) if len(val) == 1 else [v for row in val for v in row]
    return list(val)


def weight_rel_l2(orig_tensors: dict, dequant_tensors: dict) -> float:
    num = den = 0.0
    for name in orig_tensors:
        a, b = orig_tensors[name], dequant_tensors.get(name)
        if b is None:
            continue
        for x, y in zip(_flatten(a), _flatten(b)):
            num += (x - y) ** 2
            den += x * x
    return math.sqrt(num / den) if den else 0.0


def _trit_of(probs) -> int:
    return max(range(len(probs)), key=lambda i: (probs[i], -i))


def parity_report(orig_agent: dict, capsule: dict, texts, head_cls=None):
    """Measure weight + function parity between the original head and the
    dequantized capsule.  Returns a dict of metrics.  `head_cls` defaults to
    `sparse_gate.K3Head`."""
    if head_cls is None:
        from swarm_v2.core.sparse_gate import K3Head
        head_cls = K3Head
    dequant = decode(capsule)
    orig = head_cls(orig_agent)
    comp = head_cls(dequant)
    w = weight_rel_l2(orig_agent["tensors"], dequant["tensors"])
    trit_ok = exp_ok = n = 0
    logit = 0.0
    for txt in texts:
        ids, count = _featurize(txt, orig_agent["buckets"])
        o = orig.forward(orig.input(ids, count))
        c = comp.forward(comp.input(ids, count))
        n += 1
        trit_ok += _trit_of(o["probs"]) == _trit_of(c["probs"])
        setO = {e["expert"] for e in o["fired_experts"]}
        setC = {e["expert"] for e in c["fired_experts"]}
        exp_ok += setO == setC
        logit += sum(abs(x - y) for x, y in zip(o["logits"], c["logits"])) / len(o["logits"])
    return {
        "weight_rel_l2": w,
        "trit_agreement": trit_ok / n if n else 0.0,
        "expert_agreement": exp_ok / n if n else 0.0,
        "mean_abs_logit_delta": logit / n if n else 0.0,
        "n_inputs": n,
    }


def _featurize(text: str, buckets: int):
    from swarm_v2.core.sparse_gate import char_ngram_ids_v2
    return char_ngram_ids_v2(text, buckets)


# ---------------------------------------------------------------------------
# CLI: encode every head in the blob, write capsules, print parity
# ---------------------------------------------------------------------------
def build_capsules(blob_path: Path, out_dir: Path, corpus_path: Path,
                   n_inputs: int = 128, seed: int = 20261215,
                   quantize_emb: bool = True) -> dict:
    import sys
    root = Path(__file__).resolve().parent.parent.parent
    sys.path.insert(0, str(root / "tools"))
    from k3_blob import parse_k3_blob
    blob = parse_k3_blob(blob_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    texts = [json.loads(l)["text"] for l in corpus_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    random.seed(seed)
    if len(texts) > n_inputs:
        texts = random.sample(texts, n_inputs)
    summary = {"capsule_version": CAPSULE_VERSION, "format": "turbovec",
               "quantize_emb": quantize_emb, "heads": []}
    for ag in blob["agents"]:
        cap = encode(ag, quantize_emb=quantize_emb)
        (out_dir / f"{ag['name']}.capsule.json").write_text(json.dumps(cap), encoding="utf-8")
        rep = parity_report(ag, cap, texts)
        summary["heads"].append({"name": ag["name"], **rep})
        print(f"{ag['name']:12s} w={rep['weight_rel_l2']:.3f} "
              f"trit={rep['trit_agreement']:.3f} exp={rep['expert_agreement']:.3f} "
              f"logit={rep['mean_abs_logit_delta']:.4f}")
    summary_path = out_dir / "summary.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    import argparse
    ROOT = Path(__file__).resolve().parent.parent.parent
    ap = argparse.ArgumentParser(description="Build TurboVec capsules for the K3 heads.")
    ap.add_argument("--blob", default=str(ROOT / "trm_uefi_kernel" / "assets" / "k3_heads_v2.bin"))
    ap.add_argument("--out", default=str(ROOT / "turbovec_capsules"))
    ap.add_argument("--corpus", default=str(ROOT / "evidence" / "DIRECTIVE_CORPUS.jsonl"))
    ap.add_argument("--n-inputs", type=int, default=128)
    ap.add_argument("--seed", type=int, default=20261215)
    ap.add_argument("--keep-emb-fp32", action="store_true",
                    help="scenario B: keep emb FP32 (higher fidelity, less compression)")
    args = ap.parse_args()
    build_capsules(Path(args.blob), Path(args.out), Path(args.corpus),
                   n_inputs=args.n_inputs, seed=args.seed,
                   quantize_emb=not args.keep_emb_fp32)
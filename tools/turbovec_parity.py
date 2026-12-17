"""TurboVec parity on the K3 heads: WEIGHT parity + FUNCTION parity.

Weight parity  : rel L2 between original weights and TurboVec-dequantized weights.
Function parity: does the compressed head still ROUTE the same? We feed the same
                 featurized inputs to the original head and the compressed head and
                 measure agreement of (a) the gate Trit (BLOCK/ANALYZE/PROCEED) and
                 (b) the top-2 fired experts.

TurboVec math is the repo's own (swarm_v2/core/export_trm7m_turbovec_158.py):
    per-row gamma = mean(|row|);  trit = clip(round(W/(gamma+1e-9)), -1, 1);
    dequant weight = trit * gamma.  1-D vectors (biases, norm) stay FP32.

Two scenarios are measured because `emb` is ~75% of every head's params:
    A "full"    : quantize ALL 2-D tensors incl. emb  (max compression)
    B "compute" : keep emb FP32, quantize only the compute weights (max fidelity)
"""
from __future__ import annotations

import copy
import json
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT))

from k3_blob import parse_k3_blob
from swarm_v2.core.sparse_gate import K3Head, char_ngram_ids_v2, CLASS_NAMES

BLOB = ROOT / "trm_uefi_kernel" / "assets" / "k3_heads_v2.bin"
CORPUS = ROOT / "evidence" / "DIRECTIVE_CORPUS.jsonl"
N_INPUTS = 128
SEED = 20261215


def is_2d(val) -> bool:
    return isinstance(val, list) and len(val) > 1 and isinstance(val[0], list)


def turbovec_dequant_rows(rows):
    """Repo TurboVec: per-row scale gamma, ternary trit, dequant = trit*gamma."""
    out = []
    for row in rows:
        gamma = (sum(abs(v) for v in row) / len(row)) + 1e-9 if row else 1e-9
        out.append([max(-1.0, min(1.0, round(v / gamma))) * gamma for v in row])
    return out


def make_compressed(agent: dict, quantize_emb: bool) -> dict:
    ag = copy.deepcopy(agent)
    t = ag["tensors"]
    for name, val in list(t.items()):
        if not is_2d(val):
            continue  # 1-D (biases, norm.w) stays FP32
        if name == "emb" and not quantize_emb:
            continue
        t[name] = turbovec_dequant_rows(val)
    return ag


def flatten(val):
    if not val:
        return []
    if isinstance(val[0], list):
        return list(val[0]) if len(val) == 1 else [v for row in val for v in row]
    return list(val)


def rel_l2(tensors_a: dict, tensors_b: dict) -> float:
    num = den = 0.0
    for name in tensors_a:
        a, b = tensors_a[name], tensors_b.get(name)
        if b is None:
            continue
        for x, y in zip(flatten(a), flatten(b)):
            num += (x - y) ** 2
            den += x * x
    return math.sqrt(num / den) if den else 0.0


def trit_of(probs) -> int:
    return max(range(len(probs)), key=lambda i: (probs[i], -i))


def main() -> None:
    random.seed(SEED)
    blob = parse_k3_blob(BLOB)
    agents = blob["agents"]

    texts = [json.loads(l)["text"] for l in CORPUS.read_text(encoding="utf-8").splitlines() if l.strip()]
    if len(texts) > N_INPUTS:
        texts = random.sample(texts, N_INPUTS)
    print(f"heads={len(agents)}  inputs={len(texts)}  seed={SEED}")
    print(f"{'head':10s} {'wA':>6s} {'wB':>6s} | {'tritA':>6s} {'tritB':>6s} {'expA':>6s} {'expB':>6s} {'logitA':>7s} {'logitB':>7s}")

    agg = {k: [] for k in ("wA", "wB", "tritA", "tritB", "expA", "expB", "logitA", "logitB")}
    for ag in agents:
        orig = K3Head(ag)
        compA = K3Head(make_compressed(ag, quantize_emb=True))
        compB = K3Head(make_compressed(ag, quantize_emb=False))

        wA = rel_l2(ag["tensors"], make_compressed(ag, True)["tensors"])
        wB = rel_l2(ag["tensors"], make_compressed(ag, False)["tensors"])

        tA = tB = eA = eB = n = 0
        logit_corr_num = 0.0
        for txt in texts:
            ids, count = char_ngram_ids_v2(txt, ag["buckets"])
            o = orig.forward(orig.input(ids, count))
            ca = compA.forward(compA.input(ids, count))
            cb = compB.forward(compB.input(ids, count))
            n += 1
            tA += trit_of(o["probs"]) == trit_of(ca["probs"])
            tB += trit_of(o["probs"]) == trit_of(cb["probs"])
            setO = {e["expert"] for e in o["fired_experts"]}
            setA = {e["expert"] for e in ca["fired_experts"]}
            setB = {e["expert"] for e in cb["fired_experts"]}
            eA += setO == setA
            eB += setO == setB
            # logit agreement: mean abs diff (scenario A)
            logit_corr_num += sum(abs(x - y) for x, y in zip(o["logits"], ca["logits"])) / len(o["logits"])

        agg["wA"].append(wA); agg["wB"].append(wB)
        agg["tritA"].append(tA / n); agg["tritB"].append(tB / n)
        agg["expA"].append(eA / n); agg["expB"].append(eB / n)
        agg["logitA"].append(logit_corr_num / n)
        print(f"{ag['name']:10s} {wA:6.3f} {wB:6.3f} | {tA/n:6.3f} {tB/n:6.3f} {eA/n:6.3f} {eB/n:6.3f} "
              f"{logit_corr_num/n:7.4f}")

    print("-" * 70)
    mean = lambda xs: sum(xs) / len(xs)
    print(f"MEAN  wA={mean(agg['wA']):.4f} wB={mean(agg['wB']):.4f} | "
          f"tritA={mean(agg['tritA']):.4f} tritB={mean(agg['tritB']):.4f} "
          f"expA={mean(agg['expA']):.4f} expB={mean(agg['expB']):.4f} "
          f"logitA={mean(agg['logitA']):.4f}")
    print("w=weight rel-L2, trit=gate Trit agreement, exp=top-2 expert-set agreement, logit=mean|Δlogit| (scenario A)")


if __name__ == "__main__":
    main()
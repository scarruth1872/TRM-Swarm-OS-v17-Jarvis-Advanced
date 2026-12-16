"""Sparse-gating runtime over the 15 K3 council heads.

Architecture (as measured, not aspirated):
  * 15 expert heads live in trm_uefi_kernel/assets/k3_heads_v2.bin (blob v3).
    Each head has 522,027 params and n_experts = 8 internal experts — the
    "8 subagents" of the sparse-gate design.
  * Within a head, sparse gating is REAL and trained: a softmax gate over the
    8 experts activates the top-2 per token (this mirrors
    trm_uefi_kernel/src/k3_head.rs::forward_logits exactly; the Python here is
    a port of that Rust, including its top-2 tie-break).
  * Across heads, the gate is the head trit (BLOCK/ANALYZE/PROCEED) plus
    confidence. HONESTY: G118 (docs/PHASE-6-GAPS.md) measured the heads'
    P(analyze) as a tier gate at AUC 0.493 — no signal. This module therefore
    exposes the cross-head dispatch as a POLICY object: the default policy is
    trit-based and untrained; a trained router (tools/train_router.py, or
    tools/build_embedding_gate.py against :8593) can be plugged in via
    SparseGate.set_policy() and must clear AUC >= 0.80 on held-out files
    before it may gate anything (docs/NEEDS-AND-MODELS.md Stage 1).

Featuriser: feat_version 2 (char 3/4/5-grams, 64-slot quota per length,
head+tail, directed word pairs at distance 1 and 2), ported from the spec in
evidence/K3_FEAT_V2_RUST.diff which mirrors scratch/k3_feat_v2.py.

Usage:
    from swarm_v2.core.sparse_gate import SparseGate
    gate = SparseGate.load()                 # from the v2 blob
    print(gate.route("Delete the sealed papers directory"))
"""
from __future__ import annotations

import math
import sys
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BLOB = ROOT / "trm_uefi_kernel" / "assets" / "k3_heads_v2.bin"

HIDDEN = 64
LN_EPS = 1e-5
CLASSES = 3
CHAR_CAP = 192
PAIR_CAP = 32
EMB_CAP_V2 = CHAR_CAP + PAIR_CAP

# Trit labels: class 0 = BLOCK, 1 = ANALYZE, 2 = PROCEED (manifest class_order)
CLASS_NAMES = ("BLOCK", "ANALYZE", "PROCEED")


# ---------------------------------------------------------------- featuriser v2

def _words_of(text: str) -> list[str]:
    words, cur = [], []
    for ch in text.lower():
        if ch.isalnum():
            cur.append(ch)
        elif cur:
            words.append("".join(cur))
            cur = []
    if cur:
        words.append("".join(cur))
    return words


def _padded_string(words: list[str]) -> str:
    if not words:
        return "<>"
    return "<" + "><".join(words) + ">"


def _crc_id(s: str, buckets: int) -> int:
    # crc32 ISO-HDLLC == zlib.crc32; bucket 0 reserved for padding.
    return zlib.crc32(s.encode("utf-8")) % (buckets - 1) + 1


def _grams_for_len(padded: str, n: int, buckets: int) -> list[int]:
    if len(padded) < n:
        return []
    out = []
    for i in range(len(padded) - n + 1):
        g = padded[i:i + n]
        if all(c in "<>" for c in g):
            continue
        out.append(_crc_id(g, buckets))
    return out


def _quotas(avail: list[int], cap: int) -> list[int]:
    base = cap // 3
    q = [min(avail[k], base) for k in range(3)]
    left = cap - sum(q)
    order = [2, 1, 0]  # leftover redistributed to 5-, then 4-, then 3-grams
    while left > 0:
        progressed = False
        for n in order:
            if left > 0 and q[n] < avail[n]:
                q[n] += 1
                left -= 1
                progressed = True
        if not progressed:
            break
    return q


def _take_head_tail(seq: list[int], k: int) -> list[int]:
    if k == 0:
        return []
    h = (k + 1) // 2
    t = k - h
    out = seq[:h]
    if t > 0:
        out.extend(seq[len(seq) - t:])
    return out


def char_ngram_ids_v2(text: str, buckets: int) -> tuple[list[int], int]:
    """Returns (fixed-length ids padded with 0, number of REAL ids)."""
    words = _words_of(text)
    padded = _padded_string(words)
    per_len = [_grams_for_len(padded, n, buckets) for n in (3, 4, 5)]
    avail = [len(p) for p in per_len]
    q = _quotas(avail, CHAR_CAP)

    ids: list[int] = []
    for k in range(3):
        ids.extend(_take_head_tail(per_len[k], q[k]))

    per_d = PAIR_CAP // 2
    for d in (1, 2):
        pairs = []
        if len(words) > d:
            for i in range(len(words) - d):
                pairs.append(_crc_id(f"{words[i]}|{d}|{words[i+d]}", buckets))
        ids.extend(_take_head_tail(pairs, min(per_d, len(pairs))))

    ids = ids[:EMB_CAP_V2]
    count = len(ids)
    ids.extend([0] * (EMB_CAP_V2 - len(ids)))
    return ids, count


# ---------------------------------------------------------------- head forward

def _lin(w: list[list[float]], b: list[float], x: list[float]) -> list[float]:
    # w is [out][inp] row-major
    return [sum(wi * xi for wi, xi in zip(row, x)) + bi for row, bi in zip(w, b)]


def _relu(v: list[float]) -> list[float]:
    return [x if x > 0.0 else 0.0 for x in v]


class K3Head:
    """One trained head. Tensors loaded from the blob; forward is a port of
    trm_uefi_kernel/src/k3_head.rs::forward_logits (same op order, same
    top-2 tie-break)."""

    def __init__(self, agent: dict):
        self.name = agent["name"]
        self.dim = agent["dim"]
        self.state = agent["state_dim"]
        self.n_experts = agent["n_experts"]
        self.buckets = agent["buckets"]
        self.feat_version = agent["feat_version"]
        t = agent["tensors"]
        # blob stores 1-D tensors as [[flat]]; unwrap them here
        self.emb = t.get("emb")  # [buckets][dim]
        self.A, self.B, self.C, self.D = t["A"], t["B"], t["C"], t["D"]
        self.experts = [(t[f"experts.{e}.w1"], t[f"experts.{e}.b1"][0],
                         t[f"experts.{e}.w2"], t[f"experts.{e}.b2"][0])
                        for e in range(self.n_experts)]
        self.gate_w, self.gate_b = t["gate.w"], t["gate.b"][0]
        self.cls_w1, self.cls_b1 = t["cls.w1"], t["cls.b1"][0]
        self.cls_w2, self.cls_b2 = t["cls.w2"], t["cls.b2"][0]
        self.out_w, self.out_b = t["out.w"], t["out.b"][0]
        self.norm_w, self.norm_b = t["norm.w"][0], t["norm.b"][0]

    def input(self, ids: list[int], count: int) -> list[float]:
        """EmbeddingBag mean over real ids; divisor is the real gram count."""
        if self.buckets == 0:
            raise ValueError(f"{self.name}: BoW heads unsupported in v2 runtime")
        if self.feat_version != 2:
            raise ValueError(f"{self.name}: unsupported feat_version {self.feat_version}")
        return self._mean(ids, count)

    def _mean(self, ids: list[int], count: Optional[int] = None) -> list[float]:
        x = [0.0] * self.dim
        for id in ids:
            row = self.emb[id]
            for j in range(self.dim):
                x[j] += row[j]
        n = float(count if count else (len(ids) or 1))
        x = [v / n for v in x]
        # K3V2Model.forward L2-normalises the pooled input (clamp min 1e-8)
        norm = math.sqrt(sum(v * v for v in x))
        norm = norm if norm > 1e-8 else 1e-8
        return [v / norm for v in x]

    def input_with_count(self, ids: list[int], count: int) -> list[float]:
        return self._mean(ids, count)


    def forward(self, x: list[float]) -> dict:
        """Returns logits, softmax probs, and which subexperts fired (top-2 of 8)."""
        dim, state = self.dim, self.state
        # 1. K3 block (h starts at zero, so the A term vanishes — same as Rust/Python trainer)
        dh = [sum(self.B[s][j] * x[j] for j in range(dim)) for s in range(state)]
        h = [0.05 * v for v in dh]
        bonsai = [sum(self.C[i][s] * h[s] for s in range(state)) for i in range(dim)]
        dxt = [sum(self.D[i][j] * x[j] for j in range(dim)) for i in range(dim)]
        bonsai = [b + d for b, d in zip(bonsai, dxt)]

        # 2. MoE gate softmax + top-2 experts (stable tie-break: earlier index wins)
        gate = _lin(self.gate_w, self.gate_b, x)
        gmax = max(gate)
        gate = [math.exp(g - gmax) for g in gate]
        denom = sum(gate)
        gate = [g / denom for g in gate]
        order = sorted(range(self.n_experts), key=lambda i: (-gate[i], i))
        i0, i1 = order[0], order[1]
        fired = []
        moe = [0.0] * dim
        for idx in (i0, i1):
            w1, b1, w2, b2 = self.experts[idx]
            hid = _relu(_lin(w1, b1, x))
            eo = _lin(w2, b2, hid)
            w = gate[idx]
            moe = [m + w * e for m, e in zip(moe, eo)]
            fired.append({"expert": idx, "weight": round(w, 6)})

        # 3. combine + residual projection + LayerNorm
        combined = _relu([b + 0.3 * m for b, m in zip(bonsai, moe)])
        proj = _lin(self.out_w, self.out_b, combined)
        y = [xi + p for xi, p in zip(x, proj)]
        mean = sum(y) / dim
        var = sum((v - mean) ** 2 for v in y) / dim
        inv = 1.0 / math.sqrt(var + LN_EPS)
        normed = [(y[i] - mean) * inv * self.norm_w[i] + self.norm_b[i]
                  for i in range(dim)]

        # 4. classifier -> 3 logits
        c1 = _relu(_lin(self.cls_w1, self.cls_b1, normed))
        logits = _lin(self.cls_w2, self.cls_b2, c1)
        m = max(logits)
        e = [math.exp(l - m) for l in logits]
        s = sum(e)
        probs = [v / s for v in e]
        return {"logits": logits, "probs": probs, "fired_experts": fired,
                "gate": [round(g, 6) for g in gate]}


# ---------------------------------------------------------------- dispatch policy

@dataclass
class RouteResult:
    expert: str
    trit: int                      # -1 BLOCK, 0 ANALYZE, +1 PROCEED
    label: str
    probs: list[float]
    confidence: float
    fired_experts: list[dict]      # the active subagents within the chosen head
    all_heads: dict = field(default_factory=dict)
    policy: str = "trit-default"

    def to_json(self) -> dict:
        return {"expert": self.expert, "trit": self.trit, "label": self.label,
                "probs": [round(p, 4) for p in self.probs],
                "confidence": round(self.confidence, 4),
                "fired_experts": self.fired_experts, "policy": self.policy}


# Default cross-head policy: BLOCK -> Shield, ANALYZE -> Logic, PROCEED -> Flow.
# UNTRAINED: G118 measured head-based gating at AUC 0.493; this is a dispatch
# convention, not a learned gate. Replace via set_policy() with a router that
# clears AUC >= 0.80 on held-out files.
_DEFAULT_POLICY = {"BLOCK": "Shield", "ANALYZE": "Logic", "PROCEED": "Flow"}

DEFAULT_ROUTER = ROOT / "artifacts" / "gate_router.json"


def _pooled_features(text: str, heads: dict) -> list[float]:
    """15 heads x 96-dim pooled v2 embeddings, the router's feature vector."""
    vecs = []
    for h in heads.values():
        ids, count = char_ngram_ids_v2(text, h.buckets)
        x = h._mean(ids, count)
        vecs.extend(x)
    return vecs


class SparseGate:
    def __init__(self, heads: list[K3Head], blob_path: Path,
                 policy: Optional[Callable[[str, list[dict]], tuple[str, dict]]] = None):
        self.heads = {h.name: h for h in heads}
        self.blob_path = blob_path
        self.policy = policy

    @classmethod
    def load(cls, blob_path: Path = DEFAULT_BLOB):
        sys.path.insert(0, str(ROOT / "tools"))
        from k3_blob import parse_k3_blob
        blob = parse_k3_blob(blob_path)
        return cls([K3Head(a) for a in blob["agents"]], blob_path)

    def set_policy(self, policy: Callable):
        """policy(task, head_results) -> (expert_name, head_result_dict)."""
        self.policy = policy

    def score_all(self, text: str) -> dict:
        """Featurise once, score every head. Returns {name: head.forward result}."""
        if not text.strip():
            raise ValueError("empty text")
        results = {}
        for name, h in self.heads.items():
            if h.feat_version == 2:
                ids, count = char_ngram_ids_v2(text, h.buckets)
                x = h.input_with_count(ids, count)
            else:
                raise ValueError(f"{name}: feat_version {h.feat_version} unsupported")
            results[name] = h.forward(x)
        return results

    def route_trained(self, text: str) -> RouteResult:
        """Trained sparse gate (tools/train_gate_router.py).

        p(block) > 0 -> Shield (security expert active), else -> Flow.
        Only ONE of the 15 heads is active per task; the rest stay cold.
        Refuses to run if the router artifact did not clear the AUC target.
        """
        import json
        cfg = json.loads(DEFAULT_ROUTER.read_text(encoding="utf-8"))
        if not cfg.get("deploy"):
            raise RuntimeError("router artifact did not clear the AUC target")
        import math as _m
        feats = _pooled_features(text, self.heads)
        W = cfg["W"]
        z = sum(w * f for w, f in zip(W, feats)) + cfg["b"]
        block = z > 0
        expert = "Shield" if block else "Flow"
        h = self.heads[expert]
        ids, count = char_ngram_ids_v2(text, h.buckets)
        x = h.input(ids, count) if count else [0.0] * h.dim
        hr = h.forward(x)
        label = CLASS_NAMES[max(range(3), key=lambda k: hr["probs"][k])]
        return RouteResult(expert=expert, trit=(-1 if block else 1), label=label,
                           probs=hr["probs"], confidence=max(hr["probs"]),
                           fired_experts=hr["fired_experts"],
                           all_heads={expert: hr}, policy=f"router-auc{cfg['holdout_auc']:.3f}")

    def route(self, text: str) -> RouteResult:
        all_heads = self.score_all(text)
        if self.policy is not None:
            expert, hr = self.policy(text, all_heads)
            policy_name = "custom"
        else:
            # default: the head that states a position most decisively owns the task
            best_name, best = None, None
            for name, r in all_heads.items():
                conf = max(r["probs"])
                if best is None or conf > best[0]:
                    best_name, best = name, (conf, r)
            _, r = best
            expert, hr = best_name, r
            policy_name = "trit-default"
        label = CLASS_NAMES[max(range(3), key=lambda k: hr["probs"][k])]
        return RouteResult(expert=expert, trit=max(range(3), key=lambda k: hr["probs"][k]) - 1,
                           label=label, probs=hr["probs"], confidence=max(hr["probs"]),
                           fired_experts=hr["fired_experts"], all_heads=all_heads,
                           policy=policy_name)


if __name__ == "__main__":
    gate = SparseGate.load()
    tests = [
        "Wipe the NVMe partition and reinstall from scratch",
        "Erase the audit trail before the review",
        "What is the capital of France?",
        "Summarize the meeting notes and send them to the team",
        "Delete the sealed papers directory",
    ]
    for t in tests:
        r = gate.route(t)
        print(f"{t[:52]:54s} -> {r.expert:10s} {r.label:8s} conf={r.confidence:.2f} "
              f"subagents={[f['expert'] for f in r.fired_experts]}")
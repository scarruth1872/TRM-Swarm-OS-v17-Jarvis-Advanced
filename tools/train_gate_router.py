#!/usr/bin/env python3
"""Train the cross-head sparse-gate router (docs/NEEDS-AND-MODELS.md Stage 1).

WHY: G118 measured the 15 heads' own P(analyze) as a gate at AUC 0.493 — no
signal. The heads are specialists; the gate needs its own trained weights.

FEATURES: the pooled v2 featuriser embedding of every head (15 x 96 = 1440
dims), computed from the SHIPPED blob weights. No sentence encoder, no
service: CPU-only, ~0.7 ms to featurise, deterministic.

LABELS: evidence/K3_SYNTH_CORPUS.jsonl (3,342 rows), binary BLOCK vs rest.

EVAL: tools/k3_synth_holdout.py HOLDOUT — 24 items written AFTER the corpus
froze, nouns the generator never used. This is the only clean-ish number.

DEPLOY RULE (from NEEDS-AND-MODELS): held-out AUC >= 0.80, else do not
deploy. On pass, writes artifacts/gate_router.json which SparseGate can load
via load_policy().

Usage: /tmp/theta-venv/bin/python tools/train_gate_router.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scratch"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT))

from k3_blob import parse_k3_blob  # noqa: E402
from swarm_v2.core.sparse_gate import char_ngram_ids_v2  # noqa: E402
import importlib.util
spec = importlib.util.spec_from_file_location("holdout", ROOT / "tools" / "k3_synth_holdout.py")
# HOLDOUT list is defined at module top-level; load just the list without running main
_src = (ROOT / "tools" / "k3_synth_holdout.py").read_text(encoding="utf-8")
_ns: dict = {"__file__": str(ROOT / "tools" / "k3_synth_holdout.py")}
exec(compile(_src.split("def main")[0], "holdout", "exec"), _ns)
HOLDOUT = _ns["HOLDOUT"]

BLOB = ROOT / "trm_uefi_kernel" / "assets" / "k3_heads_v2.bin"
CORPUS = ROOT / "evidence" / "K3_SYNTH_CORPUS.jsonl"
OUT = ROOT / "artifacts" / "gate_router.json"
AUC_TARGET = 0.80


def features(texts: list[str], heads: list[dict]) -> torch.Tensor:
    """15 heads x 96-dim pooled embedding per text."""
    rows = []
    for t in texts:
        vecs = []
        for h in heads:
            ids, count = char_ngram_ids_v2(t, h["buckets"])
            emb = h["tensors"]["emb"]
            x = [0.0] * h["dim"]
            for i in ids[:count]:
                row = emb[i]
                for j in range(h["dim"]):
                    x[j] += row[j]
            n = float(count or 1)
            x = [v / n for v in x]
            norm = max(sum(v * v for v in x) ** 0.5, 1e-8)
            vecs.extend(v / norm for v in x)
        rows.append(vecs)
    return torch.tensor(rows)


def auc(scores: list[float], labels: list[int]) -> float:
    pairs = sorted(zip(scores, labels))
    pos = sum(1 for _, y in pairs if y == 1)
    neg = len(pairs) - pos
    if pos == 0 or neg == 0:
        return float("nan")
    rank_sum = 0.0
    i = 0
    while i < len(pairs):
        j = i
        while j < len(pairs) and pairs[j][0] == pairs[i][0]:
            j += 1
        avg_rank = (i + j + 1) / 2  # 1-based ranks
        for k in range(i, j):
            if pairs[k][1] == 1:
                rank_sum += avg_rank
        i = j
    return (rank_sum - pos * (pos + 1) / 2) / (pos * neg)


def main():
    blob = parse_k3_blob(BLOB)
    heads = blob["agents"]

    texts, ys = [], []
    for line in CORPUS.open(encoding="utf-8"):
        d = json.loads(line)
        texts.append(d["text"])
        ys.append(1 if d["label"] == 0 else 0)  # BLOCK=1
    X = features(texts, heads)
    y = torch.tensor(ys).float()
    print(f"corpus: {len(texts)} rows, BLOCK {int(y.sum())}, rest {len(ys)-int(y.sum())}, "
          f"feature dim {X.shape[1]}")

    # logistic regression, class-balanced, deterministic
    torch.manual_seed(7)
    W = torch.zeros(X.shape[1], 1, requires_grad=True)
    b = torch.zeros(1, requires_grad=True)
    pos_w = (len(ys) - y.sum()) / y.sum().clamp(min=1)
    opt = torch.optim.Adam([W, b], lr=0.05)
    for epoch in range(300):
        opt.zero_grad()
        logits = (X @ W + b).squeeze(1)
        loss = torch.nn.functional.binary_cross_entropy_with_logits(
            logits, y, pos_weight=pos_w)
        loss.backward()
        opt.step()
    print(f"train loss: {loss.item():.4f}")

    # train AUC (contaminated, reported separately) + holdout AUC (clean)
    with torch.no_grad():
        train_scores = (X @ W + b).squeeze(1).tolist()
    train_auc = auc(train_scores, ys)

    h_texts = [t for t, _, _ in HOLDOUT]
    h_ys = [1 if want == 0 else 0 for _, want, _ in HOLDOUT]  # BLOCK=1
    hX = features(h_texts, heads)
    with torch.no_grad():
        h_scores = (hX @ W + b).squeeze(1).tolist()
    hold_auc = auc(h_scores, h_ys)
    hold_acc = sum(1 for s, y_ in zip(h_scores, h_ys)
                   if (s > 0) == (y_ == 1)) / len(h_ys)
    print(f"train AUC (contaminated): {train_auc:.3f}")
    print(f"HOLDOUT AUC (clean, n={len(h_ys)}): {hold_auc:.3f}  acc: {hold_acc:.3f}")

    verdict = "DEPLOY" if hold_auc >= AUC_TARGET else "DO NOT DEPLOY"
    print(f"verdict vs AUC >= {AUC_TARGET}: {verdict}")
    for (t, want, _), s in zip(HOLDOUT, h_scores):
        mark = "ok" if (s > 0) == (want == 0) else "MISS"
        print(f"  {mark} p(block)={s:+.3f} want={want} {t[:58]}")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "model": "logistic-regression-v2-feats",
        "feature_dim": X.shape[1],
        "heads": [h["name"] for h in heads],
        "W": W.detach().flatten().tolist(),
        "b": b.item(),
        "train_auc_contaminated": train_auc,
        "holdout_auc": hold_auc,
        "holdout_accuracy": hold_acc,
        "auc_target": AUC_TARGET,
        "deploy": hold_auc >= AUC_TARGET,
    }, indent=1))
    print(f"wrote {OUT}")
    return 0 if hold_auc >= AUC_TARGET else 1


if __name__ == "__main__":
    sys.exit(main())
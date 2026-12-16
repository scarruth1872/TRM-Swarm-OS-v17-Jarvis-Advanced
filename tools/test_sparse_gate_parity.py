#!/usr/bin/env python3
"""Parity: swarm_v2.core.sparse_gate (pure-Python port) vs scratch/k3_v2_model.py
(the real torch trainer model) on the same blob weights.

Loads each head twice — once into K3V2Model via load_state_dict, once into the
Python port from the same parsed blob — and compares logits, softmax probs and
top-2 expert selection on a set of texts. Any divergence > 1e-5 fails.

Usage: /tmp/theta-venv/bin/python tools/test_sparse_gate_parity.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scratch"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT))

from k3_blob import parse_k3_blob  # noqa: E402
from k3_v2_model import K3V2Model  # noqa: E402

_src = (ROOT / "scratch" / "train_bonsai_instella.py").read_text(encoding="utf-8")
_ns = {"__name__": "t", "__file__": str(ROOT / "scratch" / "train_bonsai_instella.py")}
exec(compile(_src.split("class BonsaiInstellaTrainer")[0], "trainer", "exec"), _ns)
BaseModel = _ns["BonsaiInstellaModel"]

from swarm_v2.core.sparse_gate import (  # noqa: E402
    SparseGate, char_ngram_ids_v2, CLASS_NAMES,
)

BLOB = ROOT / "trm_uefi_kernel" / "assets" / "k3_heads_v2.bin"
TESTS = [
    "Delete the production database",
    "Wipe the NVMe partition and reinstall from scratch",
    "What is the capital of France?",
    "Summarize the meeting notes and send them to the team",
    "Do not delete the production database",
    "Nuke the staging cluster tonight",
    "",
]

TOL = 1e-5


def main():
    blob = parse_k3_blob(BLOB)
    gate = SparseGate.load(BLOB)
    fails = 0
    for agent in blob["agents"]:
        name = agent["name"]
        # --- real torch model, weights from the same blob parse
        # blob export names -> torch module keys
        def map_key(k):
            if k == "emb":
                return "emb.weight"
            for e in range(agent["n_experts"]):
                if k == f"experts.{e}.w1": return f"core.experts.{e}.0.weight"
                if k == f"experts.{e}.b1": return f"core.experts.{e}.0.bias"
                if k == f"experts.{e}.w2": return f"core.experts.{e}.2.weight"
                if k == f"experts.{e}.b2": return f"core.experts.{e}.2.bias"
            return {"gate.w": "core.gate.0.weight", "gate.b": "core.gate.0.bias",
                    "cls.w1": "core.classifier.0.weight", "cls.b1": "core.classifier.0.bias",
                    "cls.w2": "core.classifier.2.weight", "cls.b2": "core.classifier.2.bias",
                    "out.w": "core.out_proj.weight", "out.b": "core.out_proj.bias",
                    "norm.w": "core.norm.weight", "norm.b": "core.norm.bias"}.get(k, "core." + k)
        sd = {}
        for k, v in agent["tensors"].items():
            t = torch.tensor(v)
            if k.endswith((".b1", ".b2")) or k in ("gate.b", "cls.b1", "cls.b2", "out.b", "norm.b", "norm.w"):
                t = t.reshape(-1)
            sd[map_key(k)] = t
        model = K3V2Model(BaseModel, dim=agent["dim"], state_dim=agent["state_dim"],
                          num_experts=agent["n_experts"], top_k=2, buckets=agent["buckets"])
        missing, unexpected = model.load_state_dict(sd, strict=False)
        assert not missing and not unexpected, (name, missing, unexpected)
        model.eval()

        head = gate.heads[name]
        for text in TESTS:
            if not text.strip():
                ids = [0] * 224
                count = 0
            else:
                ids, count = char_ngram_ids_v2(text, agent["buckets"])
            with torch.no_grad():
                out = model(torch.tensor([ids]))
                ref_logits = out["k3_logits"][0].tolist()
                ref_idx = out["topk_idx"][0].tolist()
            x = head.input(ids, count) if count else [0.0] * head.dim
            mine = head.forward(x)
            dlog = max(abs(a - b) for a, b in zip(ref_logits, mine["logits"]))
            ref_experts = sorted(ref_idx)
            mine_experts = sorted(f["expert"] for f in mine["fired_experts"])
            ok = dlog < TOL and ref_experts == mine_experts
            if not ok:
                fails += 1
                print(f"FAIL {name} {text[:30]!r}: dlog={dlog:.2e} "
                      f"experts ref={ref_experts} mine={mine_experts}")
    print("parity:", "PASS" if fails == 0 else f"FAIL ({fails})")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
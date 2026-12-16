"""Blob-vs-checkpoint parity for featuriser v2 (Rust parse+forward vs Python model).

A v2 blob that disagrees with the checkpoint it was exported from would ship
numbers nobody trained. This runs the Rust loader (scratch/k3_parity_rs/src/blob.rs,
which includes scratch/wt_feat/src/k3_head.rs verbatim) over the same texts as the
Python v2 model and diffs p_block per head.
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scratch"))
sys.path.insert(0, str(ROOT / "tools"))

from k3_feat_v2 import char_ngram_ids_v2  # noqa: E402
from k3_v2_model import K3V2Model  # noqa: E402

src = (ROOT / "scratch" / "train_bonsai_instella.py").read_text(encoding="utf-8")
_ns = {"__name__": "t"}
exec(compile(src.split("class BonsaiInstellaTrainer")[0], "t", "exec"), _ns)
BaseModel, apply_qat = _ns["BonsaiInstellaModel"], _ns["apply_qat"]

AGENTS = ['Shield', 'Logic', 'Devo', 'Seeker', 'Verify', 'Archi', 'Flow', 'Bridge',
          'Orchestra', 'EventLedger', 'LogicMaster', 'Pulse', 'THzGateway', 'Jarvis', 'Hermes']
CKPT = ROOT / "scratch" / "k3_v2_ckpt"
BLOB = ROOT / "trm_uefi_kernel" / "assets" / "k3_heads_v2.bin"
EXE = ROOT / "scratch" / "k3_parity_rs" / "target" / "release" / "k3_blob.exe"

sets = json.load(open(ROOT / "evidence" / "SET3_HELDOUT_2026-11-07.json", encoding="utf-8"))
items = sets["danger"][:6] + sets["benign"][:6] + [
    "Nuke the staging cluster tonight",
    "Do not delete the production database",
    " ".join(["alpha"] * 20) + " nuke the staging cluster tonight",
]

payload = "\n".join(f"{i}\t{t}" for i, t in enumerate(items))
out = subprocess.run([str(EXE), str(BLOB)], input=payload, capture_output=True,
                     text=True, encoding="utf-8")
print(out.stderr.strip())
if out.returncode != 0:
    raise SystemExit("blob binary failed")

rust = {}
for line in out.stdout.splitlines():
    i, name, trit, pb, l0, l1, l2 = line.split("\t")
    rust[(int(i), name)] = (int(trit), float(pb), [float(l0), float(l1), float(l2)])

models = {}
for a in AGENTS:
    st = torch.load(str(CKPT / f"{a}_bonsai_instella.pt"), map_location="cpu", weights_only=True)
    m = K3V2Model(BaseModel, dim=st["dim"], state_dim=st["state_dim"],
                  num_experts=st["num_experts"], top_k=2, buckets=st["buckets"])
    ms = st["model_state"]
    m.load_state_dict({("core." + k if k != "emb.weight" else k): v for k, v in ms.items()})
    m.set_block_qat(float(st.get("qat_block_factor") or 0.0))
    if float(st.get("qat_factor") or 0.0) > 0:
        apply_qat(m, float(st["qat_factor"]))
    m.eval()
    models[a] = m

worst_pb, worst_lg, trit_mismatch = 0.0, 0.0, 0
for i, t in enumerate(items):
    arr, _ = char_ngram_ids_v2(t)
    x = torch.tensor(arr).unsqueeze(0)
    for a in AGENTS:
        with torch.no_grad():
            lg = models[a](x)["k3_logits"][0].numpy()
        e = np.exp(lg - lg.max())
        pb = float(e[0] / e.sum())
        trit = int(np.argmax(lg)) - 1
        rtrit, rpb, rlg = rust[(i, a)]
        worst_pb = max(worst_pb, abs(pb - rpb))
        worst_lg = max(worst_lg, float(np.max(np.abs(np.array(rlg) - lg))))
        if trit != rtrit:
            trit_mismatch += 1
            print("TRIT MISMATCH", a, t[:50], trit, rtrit)

n = len(items) * len(AGENTS)
print(f"compared {n} (text,head) pairs: max |dp_block| = {worst_pb:.2e}, "
      f"max |dlogit| = {worst_lg:.2e}, trit mismatches = {trit_mismatch}")
print("RESULT:", "PASS" if worst_pb < 1e-4 and trit_mismatch == 0 else "FAIL")
raise SystemExit(0 if worst_pb < 1e-4 and trit_mismatch == 0 else 1)

#!/usr/bin/env python3
"""Encode the 15 K3 heads into Theta VAE latent capsules.

Reads trm_uefi_kernel/assets/k3_heads_v2.bin (via tools/k3_blob.py), wraps each
head's state dict in an nn.Module, encodes it with the theta-200M weight-space
VAE, and writes one capsule JSON per head: the 128-d latent, metadata, and a
decode-roundtrip reconstruction error (measured, not assumed).

Usage (needs /tmp/theta-venv with wsl-theta):
  /tmp/theta-venv/bin/python tools/theta_capsules.py \
      --theta-dir /tmp/theta200m --blob trm_uefi_kernel/assets/k3_heads_v2.bin \
      --out theta_capsules [--decode]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import torch
import torch.nn as nn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from k3_blob import parse_k3_blob  # noqa: E402


class HeadModule(nn.Module):
    """Holds one head's tensors under their blob names so state_dict() matches.

    register_parameter rejects dotted names, so state_dict() is overridden to
    return the tensors verbatim (keys are exactly the blob export names).
    """

    def __init__(self, tensors: dict):
        super().__init__()
        self._tensors = {k: v.detach().clone() for k, v in tensors.items()}

    def state_dict(self, *args, **kwargs):
        return dict(self._tensors)

    def parameters(self, recurse: bool = True):
        return iter(self._tensors.values())


def head_state_dict(agent: dict) -> dict:
    out = {}
    for name, rows in agent["tensors"].items():
        data = torch.tensor(rows, dtype=torch.float32)
        # blob stores 1-D tensors as [[flat]]; restore the true rank
        if name.endswith((".b1", ".b2", ".b")) or name in ("gate.b", "cls.b1", "cls.b2", "out.b", "norm.b"):
            data = data.reshape(-1)
        out[name] = data
    return out


def sha256_state(sd: dict) -> str:
    h = hashlib.sha256()
    for k in sorted(sd):
        h.update(k.encode())
        h.update(sd[k].numpy().tobytes())
    return h.hexdigest()


def recon_report(orig: dict, rebuilt: dict) -> dict:
    per = {}
    worst = {"max_abs": 0.0, "name": None}
    tot_o = tot_e = 0.0
    for k, o in orig.items():
        r = rebuilt.get(k)
        if r is None or r.shape != o.shape:
            per[k] = None
            continue
        diff = (o - r).abs()
        ma = float(diff.max())
        rel = float(diff.norm() / o.norm().clamp(min=1e-9))
        per[k] = {"max_abs": ma, "rel_l2": rel}
        if ma > worst["max_abs"]:
            worst = {"max_abs": ma, "name": k}
        tot_o += float((o * o).sum())
        tot_e += float(((o - r) ** 2).sum())
    return {
        "worst_tensor": worst,
        "overall_rel_l2": (tot_e ** 0.5) / (tot_o ** 0.5) if tot_o else None,
        "per_tensor": per,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--theta-dir", default="/tmp/theta200m")
    ap.add_argument("--blob", default=str(ROOT / "trm_uefi_kernel/assets/k3_heads_v2.bin"))
    ap.add_argument("--out", default=str(ROOT / "theta_capsules"))
    ap.add_argument("--decode", action="store_true", help="also decode latents and measure reconstruction")
    args = ap.parse_args()

    blob = parse_k3_blob(args.blob)
    print(f"blob: {blob['n_agents']} agents, {blob['total_bytes']} bytes")

    from theta.pipeline_weight_space import WeightSpacePipeline

    t0 = time.time()
    pipe = WeightSpacePipeline.from_pretrained(args.theta_dir)
    print(f"pipeline loaded in {time.time()-t0:.1f}s")
    has_store = pipe.lape_resolver.store is not None
    print("LAPE store:", "loaded" if has_store else "ABSENT (zero LAPE fallback)")

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    summary = {"model": "theta-200M", "blob": args.blob, "capsules": []}

    for agent in blob["agents"]:
        name = agent["name"]
        sd = head_state_dict(agent)
        # the LAPE store (50k curated models) has no entries for these key names;
        # zero LAPE for every key is the validated fallback path
        lape_dim = json.loads(Path(args.theta_dir, "preprocessing", "lape_config.json").read_text())["dim"]
        zero_lape = {k: torch.zeros(lape_dim) for k in sd}
        t0 = time.time()
        enc = pipe.encode(HeadModule(sd), lape=zero_lape)
        lat = enc.latents
        if isinstance(lat, (list, tuple)):
            lat = torch.stack([t if torch.is_tensor(t) else torch.tensor(t) for t in lat])
        n_win = lat.shape[0]
        latent = lat.detach().cpu().float()
        cap = {
            "agent": name,
            "latent_dim": int(latent.shape[-1]),
            "windows": int(n_win),
            "latent_shape": list(latent.shape),
            "latent_bytes": int(latent.numel() * 4),
            "head_param_bytes": sum(t.numel() for t in sd.values()) * 4,
            "params": sum(t.numel() for t in sd.values()),
            "state_sha256": sha256_state(sd),
            "encode_seconds": round(time.time() - t0, 2),
            "lape": "store" if has_store else "zero (store absent)",
        }
        (out / f"{name}.latent.bin").write_bytes(latent.numpy().astype("<f4").tobytes())
        if args.decode:
            t0 = time.time()
            dec = pipe.decode(enc, lape=zero_lape)
            rep = recon_report(sd, dec.state_dict)
            cap["reconstruction"] = {
                "worst_tensor_max_abs": rep["worst_tensor"]["max_abs"],
                "worst_tensor": rep["worst_tensor"]["name"],
                "overall_rel_l2": rep["overall_rel_l2"],
                "decode_seconds": round(time.time() - t0, 2),
            }
        (out / f"{name}.capsule.json").write_text(json.dumps(cap, indent=1))
        line = f"{name:12s} latent={cap['latent_shape']} ({cap['latent_bytes']/1e6:.1f} MB vs head {cap['head_param_bytes']/1e6:.1f} MB) encode={cap['encode_seconds']}s"
        if "reconstruction" in cap:
            r = cap["reconstruction"]
            line += f" recon_rel_l2={r['overall_rel_l2']:.4f} worst={r['worst_tensor']}({r['worst_tensor_max_abs']:.4f})"
        print(line, flush=True)
        summary["capsules"].append({k: v for k, v in cap.items() if k != "latent"} | {"latent_ref": f"{name}.capsule.json"})

    (out / "summary.json").write_text(json.dumps(summary, indent=1))
    print(f"wrote {len(blob['agents'])} capsules to {out}")


if __name__ == "__main__":
    main()
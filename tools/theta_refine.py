#!/usr/bin/env python3
"""Theta latent refinement — gradient recovery of capsule latents.

The theta-200M VAE roundtrips a head at rel L2 ~0.23 (zero LAPE). Theta's own
recovery is a 10-step gradient search over the latents against the decoder
(theta_ws/REVERSE_ENGINEERING.md option (b)/(c): wsl-theta has no refine API,
so the search is implemented here with torch autograd through the decoder).

For each capsule: load the latent, freeze the decoder, optimise the latent
(Adam) to minimise MSE between the decoded state dict and the original head
weights. Reports before/after rel L2 per head. Writes refined latents + report.

Usage:
  /tmp/theta-venv/bin/python tools/theta_refine.py [--steps 10] [--heads Shield]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from k3_blob import parse_k3_blob  # noqa: E402
from theta_capsules import head_state_dict, recon_report  # noqa: E402
from theta.windowing import to_state_dict  # noqa: E402

THETA_DIR = str(Path.home() / "theta200m")
CAPS = ROOT / "theta_capsules"
BLOB = ROOT / "trm_uefi_kernel" / "assets" / "k3_heads_v2.bin"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--steps", type=int, default=10)
    ap.add_argument("--heads", nargs="*", default=None)
    ap.add_argument("--lr", type=float, default=0.05)
    ap.add_argument("--theta-dir", default=THETA_DIR)
    args = ap.parse_args()

    from theta.pipeline_weight_space import WeightSpacePipeline
    pipe = WeightSpacePipeline.from_pretrained(args.theta_dir)
    for p in pipe.model.parameters():
        p.requires_grad_(False)
    has_store = pipe.lape_resolver.store is not None

    # merge with any previous chunk's report (runs are chunked to stay under RAM)
    rep_path = CAPS / "refine_report.json"
    if rep_path.is_file():
        try:
            prev = json.loads(rep_path.read_text())
            done = {h["agent"] for h in prev.get("heads", [])}
            names = [n for n in names if n not in done]
            report["heads"] = prev.get("heads", [])
        except Exception:
            pass

    blob = parse_k3_blob(BLOB)
    agents = {a["name"]: a for a in blob["agents"]}
    names = args.heads or list(agents)
    report = {"steps": args.steps, "lr": args.lr, "lape": "zero (store has no entries for these keys)", "heads": []}

    for name in names:
        agent = agents[name]
        sd = head_state_dict(agent)
        # the store (50k curated models) has no entries for these key names;
        # zero LAPE for every key is the validated fallback path
        lape_dim = json.loads(Path(args.theta_dir, "preprocessing", "lape_config.json").read_text())["dim"]
        lape = {k: torch.zeros(lape_dim) for k in sd}
        windows = pipe.prepare_state(sd, lape)
        pos = torch.stack([w.pos for w in windows])
        signals = {
            "description": torch.stack([w.signals["description"] for w in windows]),
            "lape": torch.stack([w.signals["lape"] for w in windows]),
        }

        cap = json.loads((CAPS / f"{name}.capsule.json").read_text())
        import numpy as np
        raw = np.fromfile(str(CAPS / f"{name}.latent.bin"), dtype="<f4")
        lat = torch.from_numpy(raw).view(cap["latent_shape"])
        assert lat.shape[0] == len(windows), (lat.shape, len(windows))
        latents = [lat[i].clone().requires_grad_(True) for i in range(lat.shape[0])]

        # baseline (unrefined) reconstruction — one window at a time to stay in RAM
        def recon(lats):
            for i, w in enumerate(windows):
                li = lats[i] if isinstance(lats, (list, tuple)) else lats[i]
                dec = pipe.model.decode(li.unsqueeze(0), pos[i:i+1], batch_size=1,
                                        signals={k: v[i:i+1] for k, v in signals.items()})
                w.tokens = dec[0]
            return to_state_dict(windows, sd, pipe.tokenizer)

        with torch.no_grad():
            base = recon(latents)
        base_rel = recon_report(sd, base)["overall_rel_l2"]

        opt = torch.optim.Adam(latents, lr=args.lr)
        t0 = time.time()
        for step in range(args.steps):
            opt.zero_grad()
            rec = recon(latents)
            loss = sum(((rec[k] - sd[k]) ** 2).sum() for k in sd) / sum(sd[k].numel() for k in sd)
            loss.backward()
            opt.step()
            # dec[0] carries the autograd graph; windows[] would hold it alive
            # across steps and memory grows each step (OOM at 7.8 GB, measured)
            for w in windows:
                w.tokens = w.tokens.detach()
            if step == 0 or step == args.steps - 1:
                print(f"  {name} step {step}: mse={loss.item():.6f} "
                      f"({time.time()-t0:.0f}s)", flush=True)

        with torch.no_grad():
            final = recon(latents)
        rel = recon_report(sd, final)["overall_rel_l2"]
        report["heads"].append({"agent": name, "rel_l2_before": base_rel,
                                "rel_l2_after": rel, "steps": args.steps})
        out_bin = CAPS / f"{name}.latent.refined.bin"
        torch.stack(latents).detach().numpy().astype("<f4").tofile(str(out_bin))
        print(f"{name:12s} rel_l2 {base_rel:.4f} -> {rel:.4f}  ({time.time()-t0:.0f}s)", flush=True)

    (CAPS / "refine_report.json").write_text(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
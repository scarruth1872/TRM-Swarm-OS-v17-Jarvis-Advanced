#!/usr/bin/env python3
"""3B CPU fp32 encode+refine canary for one head.

Measured context: GPU (DirectML) is locked to fp16 for theta-3B because
bf16 is unsupported on this DML device and fp32 (13 GB) exceeds 12 GB VRAM.
fp16 destroys recon quality (rel L2 ~0.87-0.99 vs 0.26 fp32). So 3B refine
must run on CPU in fp32. This canary checks whether 3B refine can beat the
200M refined result (0.1772 Shield) before committing to a full ~3h run.
"""
from __future__ import annotations
import argparse, sys, time
from pathlib import Path
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from k3_blob import parse_k3_blob
from theta_capsules import head_state_dict, recon_report
from theta.windowing import to_state_dict
from theta.pipeline_weight_space import WeightSpacePipeline


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--steps", type=int, default=3)
    ap.add_argument("--lr", type=float, default=0.05)
    ap.add_argument("--head", default="Shield")
    ap.add_argument("--theta-dir", default="F:/theta3b")
    args = ap.parse_args()

    t0 = time.time()
    pipe = WeightSpacePipeline.from_pretrained(args.theta_dir)
    for p in pipe.model.parameters():
        p.requires_grad_(False)
    print(f"load: {time.time()-t0:.0f}s", flush=True)

    blob = parse_k3_blob(ROOT / "trm_uefi_kernel" / "assets" / "k3_heads_v2.bin")
    agents = {a["name"]: a for a in blob["agents"]}
    sd = head_state_dict(agents[args.head])
    lape_dim = 512
    lape = {k: torch.zeros(lape_dim) for k in sd}
    windows = pipe.prepare_state(sd, lape)
    pos = torch.stack([w.pos for w in windows])
    signals = {
        "description": torch.stack([w.signals["description"] for w in windows]),
        "lape": torch.stack([w.signals["lape"] for w in windows]),
    }
    print(f"windows: {len(windows)}", flush=True)

    # encode once (no grad)
    ae = pipe.model.autoencoder
    t1 = time.time()
    with torch.no_grad():
        lats = ae.batch_encode([w.tokens for w in windows], [w.pos for w in windows],
                               batch_size=1, signals=[w.signals for w in windows])
    print(f"encode: {time.time()-t1:.0f}s", flush=True)
    latents = [z.clone().requires_grad_(True) for z in lats]

    def recon(lats_):
        for i, w in enumerate(windows):
            dec = pipe.model.decode(lats_[i].unsqueeze(0), pos[i:i+1], batch_size=1,
                                    signals={k: v[i:i+1] for k, v in signals.items()})
            w.tokens = dec[0]
        return to_state_dict(windows, sd, pipe.tokenizer)

    with torch.no_grad():
        base = recon(latents)
    base_rel = recon_report(sd, base)["overall_rel_l2"]
    print(f"baseline rel_l2: {base_rel:.4f}", flush=True)

    opt = torch.optim.Adam(latents, lr=args.lr)
    t2 = time.time()
    for step in range(args.steps):
        opt.zero_grad()
        rec = recon(latents)
        loss = sum(((rec[k] - sd[k]) ** 2).sum() for k in sd) / sum(sd[k].numel() for k in sd)
        loss.backward()
        opt.step()
        for w in windows:
            w.tokens = w.tokens.detach()
        print(f"  step {step}: mse={loss.item():.6f} ({time.time()-t2:.0f}s)", flush=True)

    with torch.no_grad():
        final = recon(latents)
    rel = recon_report(sd, final)["overall_rel_l2"]
    print(f"\n{args.head}: rel_l2 {base_rel:.4f} -> {rel:.4f}  "
          f"(200M refined reference: 0.1772)", flush=True)


if __name__ == "__main__":
    main()
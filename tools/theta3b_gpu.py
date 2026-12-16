#!/usr/bin/env python3
"""theta-3B on GPU (torch-directml): encode K3 heads, measure recon,
refine latents through the decoder. Works around three measured
torch-directml quirks:
  1. fp32 module reconstruction -> cast to fp16 during .to(device)
  2. batch_encode is @inference_mode -> call __wrapped__ with pre-converted inputs
  3. VRAM leak per forward -> gc.collect() + empty_cache() between calls
  4. window 1024 SDPA alloc fails on DML (50 MB); window 512 works (measured)
  5. DML tiled-resource allocator is nondeterministic mid-run ->
     torch_directml.disable_tiled_resources(True) makes encode+decode stable
     (measured: 12/12 encodes and 12/12 decodes pass).

Usage: theta-gpu-venv python tools/theta3b_gpu.py [--steps 10] [--heads ...]
"""
from __future__ import annotations
import argparse, gc, json, sys, time
from pathlib import Path

import numpy as np
import torch
import torch_directml

import theta.pipeline_weight_space as PWS
PWS.PIPELINE_CONFIG["window_config"] = {"window_size": 512, "pad_windows": True}
torch_directml.disable_tiled_resources(True)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from k3_blob import parse_k3_blob  # noqa: E402
from theta_capsules import head_state_dict, recon_report  # noqa: E402
from theta.windowing import to_state_dict  # noqa: E402
from theta.pipeline_weight_space import WeightSpacePipeline  # noqa: E402

THETA_DIR = "F:/theta3b_fp16"
OUT = ROOT / "theta_capsules_3b"


def free():
    gc.collect()
    try:
        torch.cuda.empty_cache()
    except Exception:
        pass


def gpu_call(fn, *a, retries=2, **kw):
    """Run a GPU call; on allocation failure, free and retry (DML heap is
    finicky mid-forward; measured)."""
    for attempt in range(retries + 1):
        try:
            return fn(*a, **kw)
        except RuntimeError as e:
            if "allocate" not in str(e).lower() or attempt == retries:
                raise
            free()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--steps", type=int, default=10)
    ap.add_argument("--lr", type=float, default=0.05)
    ap.add_argument("--heads", nargs="*", default=None)
    ap.add_argument("--encode-only", action="store_true")
    args = ap.parse_args()

    OUT.mkdir(exist_ok=True)
    dev = torch_directml.device()
    t0 = time.time()
    pipe = WeightSpacePipeline.from_pretrained(THETA_DIR)
    pipe.model.to(dev, torch.float16)
    free()
    print(f"model on GPU fp16: {time.time()-t0:.0f}s", flush=True)

    blob = parse_k3_blob(ROOT / "trm_uefi_kernel" / "assets" / "k3_heads_v2.bin")
    agents = {a["name"]: a for a in blob["agents"]}
    names = args.heads or list(agents)
    ae = pipe.model.autoencoder

    report = {"model": "theta-3B fp16", "device": "directml",
              "window_size": 512, "steps": args.steps, "lr": args.lr,
              "lape": "zero", "heads": []}

    for name in names:
        agent = agents[name]
        sd = head_state_dict(agent)
        lape = {k: torch.zeros(512) for k in sd}
        windows = pipe.prepare_state(sd, lape)
        pos = torch.stack([w.pos for w in windows])

        # ---- encode every window on GPU ----
        lats = []
        for w in windows:
            tok = w.tokens.to(dev, torch.float16)
            p = w.pos.to(dev)
            sig = {k: v.to(dev) for k, v in w.signals.items()}
            with torch.no_grad():
                z = gpu_call(ae.batch_encode.__wrapped__, ae, [tok], [p], batch_size=1,
                             signals=[sig])[0]
            lats.append(z.float().cpu())
            del z, tok
            free()
        lat = torch.stack(lats)
        lat.detach().cpu().numpy().astype("<f4").tofile(str(OUT / f"{name}.latent.bin"))
        (OUT / f"{name}.capsule.json").write_text(json.dumps(
            {"agent": name, "latent_shape": list(lat.shape),
             "model": "theta-3B", "window_size": 512}, indent=1))

        if args.encode_only:
            print(f"{name}: encoded {lat.shape}", flush=True)
            continue

        # ---- recon baseline + refine ----
        latents = [lat[i].clone().to(dev).requires_grad_(True)
                   for i in range(lat.shape[0])]
        sig_stacked = {
            "description": torch.stack([w.signals["description"] for w in windows]).to(dev),
            "lape": torch.stack([w.signals["lape"] for w in windows]).to(dev),
        }
        pos_dev = pos.to(dev)

        def recon(lats_):
            for i, w in enumerate(windows):
                li = lats_[i]
                dec = gpu_call(pipe.model.decode, li.unsqueeze(0), pos_dev[i:i+1],
                               batch_size=1,
                               signals={k: v[i:i+1] for k, v in sig_stacked.items()})
                # keep tokens on CPU: per-window GPU tokens accumulate and
                # exhaust VRAM after ~4 windows (measured)
                w.tokens = dec[0].cpu()
                del dec
                free()
            return to_state_dict(windows, sd, pipe.tokenizer)

        with torch.no_grad():
            base = recon(latents)
        base_rel = recon_report(sd, base)["overall_rel_l2"]

        opt = torch.optim.Adam(latents, lr=args.lr)
        t1 = time.time()
        for step in range(args.steps):
            opt.zero_grad()
            rec = recon(latents)
            loss = sum(((rec[k] - sd[k]) ** 2).sum() for k in sd) / sum(sd[k].numel() for k in sd)
            loss.backward()
            opt.step()
            for w in windows:
                w.tokens = w.tokens.detach()
            free()
            if step == 0 or step == args.steps - 1:
                print(f"  {name} step {step}: mse={loss.item():.6f} "
                      f"({time.time()-t1:.0f}s)", flush=True)

        with torch.no_grad():
            final = recon(latents)
        rel = recon_report(sd, final)["overall_rel_l2"]
        torch.stack([l.detach() for l in latents]).cpu().numpy().astype("<f4").tofile(
            str(OUT / f"{name}.latent.refined.bin"))
        report["heads"].append({"agent": name, "rel_l2_before": base_rel,
                                "rel_l2_after": rel, "steps": args.steps})
        print(f"{name:12s} rel_l2 {base_rel:.4f} -> {rel:.4f}  "
              f"({time.time()-t1:.0f}s)", flush=True)

        (OUT / "refine_report.json").write_text(json.dumps(report, indent=1))

    if report["heads"]:
        vals_b = [h["rel_l2_before"] for h in report["heads"]]
        vals_a = [h["rel_l2_after"] for h in report["heads"]]
        print(f"\nmean rel L2: {sum(vals_b)/len(vals_b):.4f} -> "
              f"{sum(vals_a)/len(vals_a):.4f}  ({len(vals_a)} heads)")


if __name__ == "__main__":
    main()
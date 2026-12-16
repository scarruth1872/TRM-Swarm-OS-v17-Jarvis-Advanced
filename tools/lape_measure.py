#!/usr/bin/env python3
"""Generate qwen3-embedding-8b LAPE stores for the K3 head key names and
measure recon error: zero-LAPE vs instructed vs plain prompts.

Protocol (from theta/lape.py): key string = "name: {key}, shape: {shape}";
vectors truncated to first 512 dims and L2-normalized (prepare_lape).

Usage: python tools/lape_measure.py [--ollama http://127.0.0.1:11434]
"""
from __future__ import annotations
import argparse, json, sys, urllib.request
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from k3_blob import parse_k3_blob  # noqa: E402
from theta_capsules import head_state_dict, recon_report  # noqa: E402
from theta.windowing import to_state_dict  # noqa: E402
from theta.lape import LAYER_PROMPT, LAPE_CONFIG, LAPEStore  # noqa: E402

DIM = LAPE_CONFIG["dim"]  # 512
THETA_DIR = str(Path.home() / "theta200m")


def shape_of(x):
    s = []
    while isinstance(x, list):
        s.append(len(x))
        x = x[0] if x else None
    return tuple(s)


def layer_string(name, shape):
    return f"name: {name}, shape: {shape}"


def embed_all(prompts, ollama, model):
    out = []
    for i in range(0, len(prompts), 16):
        batch = prompts[i:i + 16]
        req = urllib.request.Request(
            f"{ollama}/api/embed",
            data=json.dumps({"model": model, "input": batch}).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=300) as r:
            out.extend(json.load(r)["embeddings"])
        print(f"  embedded {min(i+16, len(prompts))}/{len(prompts)}", flush=True)
    return out


def build_store(vecs, strings, outdir):
    mat = torch.zeros(len(vecs), DIM, dtype=torch.float16)
    for i, v in enumerate(vecs):
        t = torch.tensor(v[:DIM], dtype=torch.float32)
        n = t.norm()
        if n > 0:
            t = t / n
        mat[i] = t.half()
    outdir.mkdir(parents=True, exist_ok=True)
    from safetensors.torch import save_file
    save_file({"embeddings": mat}, outdir / "lape.safetensors")
    (outdir / "lape_index.json").write_text(json.dumps(strings) + "\n")
    (outdir / "lape_config.json").write_text(json.dumps(LAPE_CONFIG, indent=2))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ollama", default="http://127.0.0.1:11434")
    ap.add_argument("--model", default="qwen3-embed")
    args = ap.parse_args()

    blob = parse_k3_blob(ROOT / "trm_uefi_kernel" / "assets" / "k3_heads_v2.bin")
    shapes = {}
    for ag in blob["agents"]:
        for name, data in ag["tensors"].items():
            shapes.setdefault(name, shape_of(data))
    strings = sorted(layer_string(n, s) for n, s in shapes.items())
    print(f"{len(strings)} key strings")

    vecs_a = embed_all([LAYER_PROMPT + s for s in strings], args.ollama, args.model)
    vecs_b = embed_all(strings, args.ollama, args.model)

    dir_a = ROOT / "theta_lape_qwen3_instruct"
    dir_b = ROOT / "theta_lape_qwen3_plain"
    build_store(vecs_a, strings, dir_a)
    build_store(vecs_b, strings, dir_b)
    print("stores written:", dir_a.name, dir_b.name)

    # ---- measure: decode 15 heads under each conditioning ----
    from theta.pipeline_weight_space import WeightSpacePipeline
    pipe = WeightSpacePipeline.from_pretrained(THETA_DIR)

    results = {"zero": [], "instruct": [], "plain": []}
    stores = {"instruct": LAPEStore(dir_a), "plain": LAPEStore(dir_b)}

    for agent in blob["agents"]:
        name = agent["name"]
        sd = head_state_dict(agent)
        key_names = sorted(sd.keys())
        lape_maps = {}
        for mode, store in stores.items():
            kstr = [layer_string(k, shapes[k]) for k in key_names]
            found = store.lookup(kstr)
            # map layer-string back to state-dict key
            lape_maps[mode] = {k: found[layer_string(k, shapes[k])]
                               for k in key_names if layer_string(k, shapes[k]) in found}

        for mode in ("zero", "instruct", "plain"):
            lape = ({k: torch.zeros(DIM) for k in sd} if mode == "zero"
                    else lape_maps[mode])
            windows = pipe.prepare_state(sd, lape)
            pos = torch.stack([w.pos for w in windows])
            signals = {
                "description": torch.stack([w.signals["description"] for w in windows]),
                "lape": torch.stack([w.signals["lape"] for w in windows]),
            }
            cap = json.loads((ROOT / "theta_capsules" / f"{name}.capsule.json").read_text())
            import numpy as np
            raw = np.fromfile(str(ROOT / "theta_capsules" / f"{name}.latent.bin"), dtype="<f4")
            lat = torch.from_numpy(raw).view(cap["latent_shape"])
            with torch.no_grad():
                for i, w in enumerate(windows):
                    dec = pipe.model.decode(lat[i].unsqueeze(0), pos[i:i+1], batch_size=1,
                                            signals={k: v[i:i+1] for k, v in signals.items()})
                    w.tokens = dec[0]
                rec = to_state_dict(windows, sd, pipe.tokenizer)
            results[mode].append(recon_report(sd, rec)["overall_rel_l2"])
        print(f"{name:12s} zero={results['zero'][-1]:.4f} "
              f"instruct={results['instruct'][-1]:.4f} plain={results['plain'][-1]:.4f}",
              flush=True)

    print("\nmean rel L2:")
    for mode, vals in results.items():
        print(f"  {mode:9s} {sum(vals)/len(vals):.4f}")


if __name__ == "__main__":
    main()
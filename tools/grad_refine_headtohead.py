#!/usr/bin/env python3
"""Gradient-based latent refinement head-to-head vs the Rust derivative-free refine.

Regenerates /tmp/theta200m/ref_out.json (deterministic tokens + latents), then runs
gradient descent on the SAME cycle objective the Rust refine.rs optimizes:
    cycle_loss(z) = mean((encode(decode(z)) - z)^2)
starting from the SAME deterministic LCG perturbation as examples/refine_200m.rs.

NOTE (2026-12-14): this script writes a 2-key fixture (tokens_in + latents) using
PER-TOKEN window encoding. That is valid for the cycle-loss objective (which operates
per latent) but INCOMPATIBLE with examples/validate_200m, which needs the 3-key
WINDOW-semantics fixture. After running this script, restore the canonical fixture
with:  python3 tools/make_ref_out.py /tmp/theta200m
"""
import json, sys
import numpy as np
import torch

MODEL_DIR = "/tmp/theta200m"

# ---- 1. load model (config + safetensors, no hub path quirks) ----
from theta import ThetaConfig, ThetaModel
from safetensors.torch import load_file

cfg_dict = json.load(open(f"{MODEL_DIR}/model/config.json"))
cfg = ThetaConfig(cfg_dict["d_model"], cfg_dict["num_layers"])
model = ThetaModel(cfg)
sd = load_file(f"{MODEL_DIR}/model.safetensors")
missing, unexpected = model.load_state_dict(sd, strict=False)
print(f"loaded: missing={len(missing)} unexpected={len(unexpected)}", file=sys.stderr)
if unexpected:
    print("  unexpected sample:", list(unexpected)[:5], file=sys.stderr)
model.eval()
for p in model.parameters():
    p.requires_grad_(False)

# batch_encode is @torch.inference_mode() (blocks autograd); batch_decode is not.
# The undecorated original lives on __wrapped__ — grad flows through it.
ae = model.autoencoder
batch_encode = ae.batch_encode.__wrapped__.__get__(ae, type(ae))
batch_decode = ae.batch_decode

# ---- 2. deterministic reference tokens (fixed seed, documented) ----
torch.manual_seed(20261212)
T = 4                      # tokens (same as a small batch; enough for reference)
TOKEN_DIM = 256            # theta token size
LATENT_DIM = 128
tokens = torch.randn(T, TOKEN_DIM, dtype=torch.float32)
positions = torch.tensor([[0, 0, 0]] * T, dtype=torch.long)

# ---- 3. encode -> reference latents; save ref_out.json (f32 precision) ----
# Canonical window format (windowing.py): tokens item = (T, 256), positions item
# = (T, 3); encoder lape signal is per-token (T, 512); decoder signals are
# per-batch-item (B, 512). Zero signals == Rust cycle_loss(None, None) fallback
# (description zeros -> learned null; lape has no null, zeros pass through).
# Single-token windows: T = 1.
enc_signals = [{"lape": torch.zeros(1, 512)} for _ in range(T)]
token_items = [tokens[i].unsqueeze(0) for i in range(T)]      # (1, 256)
pos_items = [positions[i].unsqueeze(0) for i in range(T)]      # (1, 3)
with torch.no_grad():
    latents = batch_encode(token_items, pos_items, signals=enc_signals)
lat = torch.stack(latents).squeeze(1).detach().cpu().numpy().astype(np.float32)  # (T, 128)
print("latents shape:", lat.shape, file=sys.stderr)
out = {
    "tokens_in": tokens.cpu().numpy().astype(np.float32).tolist(),
    "latents": lat.tolist(),
}
json.dump(out, open(f"{MODEL_DIR}/ref_out.json", "w"))
print("wrote ref_out.json", file=sys.stderr)

# ---- 4. reproduce the Rust LCG perturbation on z_ref = latents[0] ----
def lcg_perturb(z_ref: np.ndarray) -> np.ndarray:
    rms = float(np.sqrt(np.mean(z_ref.astype(np.float64) ** 2)))
    seed = 0x4131223344556677
    MASK = (1 << 64) - 1
    z = z_ref.copy()
    for i in range(len(z)):
        seed = (seed * 6364136223846793005 + 1442695040888963407) & MASK
        u = np.float32(np.float32(np.float64(seed >> 33) / np.float64(1 << 31)) - np.float32(0.5))
        z[i] = np.float32(z_ref[i] + u * np.float32(1.0 * rms))
    return z

z_ref = lat[0]
z_pert = lcg_perturb(z_ref)

# ---- 5. cycle loss in torch (differentiable through the frozen model) ----
pos1 = torch.tensor([[0, 0, 0]], dtype=torch.long)

def cycle_loss(z: torch.Tensor) -> torch.Tensor:
    """mean((encode(decode(z)) - z)^2) — same objective as Rust refine.rs.
    Zero lape/description signals == the Rust None/None learned-null fallback."""
    B = z.shape[0]
    dec_signals = {"lape": torch.zeros(B, 512), "description": torch.zeros(B, 512)}
    decoded = batch_decode(z, pos1, signals=dec_signals)   # (B, T=1, TOKEN_DIM)
    enc_items = [decoded[i] for i in range(B)]             # (1, 256) each — already windowed
    pos_items = [pos1] * B                                # (1, 3) each
    re_encoded = torch.stack(batch_encode(enc_items, pos_items,
                                          signals=[{"lape": torch.zeros(1, 512)}] * B)).squeeze(1)
    return ((re_encoded - z) ** 2).mean()

z0 = torch.tensor(z_pert, dtype=torch.float32).unsqueeze(0)   # (1, LATENT_DIM)
with torch.no_grad():
    floor_t = cycle_loss(torch.tensor(z_ref, dtype=torch.float32).unsqueeze(0))
    base_t = cycle_loss(z0)
print(f"torch floor (z_ref) : {floor_t.item():.6f}")
print(f"torch base  (perturbed): {base_t.item():.6f}")

# ---- 6. gradient descent: 10 steps, Adam (documented choice) ----
z_opt = z0.clone().requires_grad_(True)
opt = torch.optim.Adam([z_opt], lr=0.05)
hist = []
for step in range(10):
    opt.zero_grad()
    loss = cycle_loss(z_opt)
    loss.backward()
    opt.step()
    with torch.no_grad():
        z_opt.data.clamp_(-10, 10)  # sanity guard, documented
    hist.append(loss.item())
    print(f"step {step+1:2d}: loss {loss.item():.6f}")

final = hist[-1]
# NOTE: the loss at z_ref is NOT a global minimum of the objective — it is just
# the objective's value at one particular latent (verified 2026-12-12: gradient
# descent reaches ~0.235 from a z_ref loss of ~0.588). Percentages below are
# relative to the z_ref loss, as in the Rust refine_200m example.
excess = base_t.item() - floor_t.item()
removed = (base_t.item() - final) / max(excess, 1e-9)
print(f"\ngradient verdict: {base_t.item():.6f} -> {final:.6f} (loss at z_ref {floor_t.item():.6f})")
print(f"reduction vs z_ref-loss excess: {removed*100:.1f}% in 10 Adam steps")
print("Rust derivative-free on the same start (8 steps x 32 probes): 0.618791 -> 0.582857")
print("(2026-12-12 head-to-head; see theta_ws/REVERSE_ENGINEERING.md)")
json.dump({"floor": floor_t.item(), "base": base_t.item(), "history": hist,
           "excess_removed_pct": removed * 100},
          open(f"{MODEL_DIR}/grad_refine_result.json", "w"), indent=1)
print("wrote grad_refine_result.json")
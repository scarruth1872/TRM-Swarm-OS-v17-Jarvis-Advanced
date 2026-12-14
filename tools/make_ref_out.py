#!/usr/bin/env python3
"""Generate the 3-key reference fixture that examples/validate_200m.rs compares against.

validate_200m needs ref_out.json with THREE keys: tokens_in (T,256), latents (T,128),
decoded (T,256). The head-to-head script (grad_refine_headtohead.py) only writes the
first two, which makes validate_200m panic with "key decoded not found".

Pipeline (as documented in validate_200m.rs): fixed-seed tokens (seed 20261212, T=4),
zero positions, zero LAPE, zero description (learned null). Deterministic.

If ref_out.json already exists with tokens_in+latents, those values are reused verbatim
(they were cross-validated Rust-vs-torch to 1e-6 in the head-to-head) and only `decoded`
is computed — this keeps the fixture stable across regenerations.

Usage: python3 tools/make_ref_out.py [MODEL_DIR]   (default /tmp/theta200m)
"""
import json, os, sys
import numpy as np
import torch

MODEL_DIR = sys.argv[1] if len(sys.argv) > 1 else "/tmp/theta200m"
OUT = os.path.join(MODEL_DIR, "ref_out.json")

from theta import ThetaConfig, ThetaModel
from safetensors.torch import load_file

cfg_dict = json.load(open(f"{MODEL_DIR}/model/config.json"))
model = ThetaModel(ThetaConfig(cfg_dict["d_model"], cfg_dict["num_layers"]))
model.load_state_dict(load_file(f"{MODEL_DIR}/model.safetensors"), strict=False)
model.eval()
for p in model.parameters():
    p.requires_grad_(False)

ae = model.autoencoder
batch_decode = ae.batch_decode  # NOT inference_mode-decorated; plain values needed
pos1 = torch.tensor([[0, 0, 0]], dtype=torch.long)

SEED = 20261212
T = 4
TOKEN_DIM = 256
LATENT_DIM = 128

# Reuse an existing fixture's tokens_in/latents verbatim if present and well-shaped.
tokens_np = lat_np = None
if os.path.exists(OUT):
    try:
        old = json.load(open(OUT))
        t = np.array(old["tokens_in"], dtype=np.float32)
        l = np.array(old["latents"], dtype=np.float32)
        if t.shape == (T, TOKEN_DIM) and l.shape == (T, LATENT_DIM):
            tokens_np, lat_np = t, l
            print(f"reusing tokens_in {t.shape} + latents {l.shape} from existing fixture",
                  file=sys.stderr)
    except Exception as e:
        print(f"existing fixture unusable ({e}); regenerating from seed", file=sys.stderr)

if tokens_np is None:
    torch.manual_seed(SEED)
    tokens_np = torch.randn(T, TOKEN_DIM, dtype=torch.float32).numpy()

if lat_np is None:
    torch.manual_seed(SEED)
    tokens_t = torch.tensor(tokens_np)
    positions = torch.tensor([[0, 0, 0]] * T, dtype=torch.long)
    # Window semantics: ALL T tokens as ONE window item (T,256) — the encoder
    # attends across tokens in the window, matching Rust's encode() sequence
    # semantics. (Single-token-window encoding gives different latents: verified
    # max diff 2.91 / cosine 0.714 vs Rust — do NOT use per-token items here.)
    enc_signals = [{"lape": torch.zeros(T, 512)}]
    with torch.no_grad():
        lat = ae.batch_encode([tokens_t], [positions], signals=enc_signals)[0]
    lat_np = lat.reshape(T, LATENT_DIM).detach().cpu().numpy().astype(np.float32)

# decoded = window decode of the T latents: ONE item (1,T,128) so the decoder's
# attention runs across the T latents — matching Rust's decode() sequence semantics.
# (batch_decode with (T,128) and B>1 hits a broadcasting quirk: x (B,d) + pos_emb
# (B,1,·) -> (B,B,·); per-latent B=1 calls skip cross-latent attention. The (1,T,128)
# form is the verified-correct expression; output (1,T,256) -> (T,256).)
pos1 = torch.tensor([[0, 0, 0]], dtype=torch.long)
dec_signals = {"lape": torch.zeros(1, 512), "description": torch.zeros(1, 512)}
with torch.no_grad():
    decoded = batch_decode(torch.tensor(lat_np).view(1, T, LATENT_DIM), pos1,
                           signals=dec_signals)          # (1, T, 256)
dec_np = decoded.squeeze(0).detach().cpu().numpy().astype(np.float32)  # (T, 256)

assert tokens_np.shape == (T, TOKEN_DIM), tokens_np.shape
assert lat_np.shape == (T, LATENT_DIM), lat_np.shape
assert dec_np.shape == (T, TOKEN_DIM), dec_np.shape

json.dump({"tokens_in": tokens_np.tolist(),
           "latents": lat_np.tolist(),
           "decoded": dec_np.tolist()}, open(OUT, "w"))
print(f"wrote {OUT}: tokens_in {tokens_np.shape}, latents {lat_np.shape}, "
      f"decoded {dec_np.shape}", file=sys.stderr)

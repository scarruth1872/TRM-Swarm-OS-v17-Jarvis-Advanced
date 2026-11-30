#!/usr/bin/env python3
"""Measure LittleBit's decomposition on REAL Instella-MoE expert weights (CPU).

Clean-room reimplementation of the published algorithm, written from reading
quantization/modules/littlebit.py (CC BY-NC 4.0 reference; this file is not that code):

  W (out x in)
  -> svd_lowrank(W, q=r)          U (out x r), V (r x in), sqrt(S) split across both
  -> optional joint ITQ rotation  minimise ||sign(XR) - XR|| on X = cat([U, V^T])
  -> sign(U), sign(V)             1 bit per element  <- the compression
  -> rank-1 factorisation of |U|, |V|   u1(out), u2(r), v1(r), v2(in) at 16 bits each

  eff_bits = [r*(out + in + 16) + 16*(out + in)] / (out * in)

Question this answers: does the sub-1-bit scheme hold on MoE EXPERT matrices, which are the
91% of Instella that actually needs compressing?
"""
import json, sys, time
import numpy as np
import torch
from safetensors.torch import safe_open  # numpy cannot read bfloat16; torch can

MODEL = "F:/models/instella-moe-think"


def itq_rotation(X, n_iter=20, seed=0):
    """min ||B - X R||_F s.t. B = sign(X R); orthogonal Procrustes iterated."""
    d = X.shape[1]
    rng = np.random.default_rng(seed)
    Q, _ = np.linalg.qr(rng.standard_normal((d, d)))
    R = Q
    for _ in range(n_iter):
        B = np.sign(X @ R)
        M = B.T @ X
        Up, _, Vtp = np.linalg.svd(M, full_matrices=False)
        R = Vtp.T @ Up.T
    return R


def rank_one_abs(M):
    """|M| ~= outer(u1, u2) via the leading singular triple; returns (u1, u2)."""
    Up, S, Vtp = np.linalg.svd(np.abs(M), full_matrices=False)
    s = np.sqrt(S[0])
    return (Up[:, 0] * s).astype(np.float32), (Vtp[0] * s).astype(np.float32)


def _one_term(W, r, use_itq, _svd, residual):
    """One LittleBit term at rank r. Returns (W_hat, eff_bits)."""
    out_f, in_f = W.shape
    r = min(r, min(W.shape))
    Uf, S, Vtp = _svd
    Uf, S, Vtp = Uf[:, :r], S[:r], Vtp[:r]
    sq = np.sqrt(S).astype(np.float32)
    U = (Uf * sq).astype(np.float32)          # out x r
    V = (sq[:, None] * Vtp).astype(np.float32)  # r x in
    if use_itq:
        Xc = np.concatenate([U, V.T], axis=0)   # (out+in) x r
        R = itq_rotation(Xc.astype(np.float64))
        U = (U @ R).astype(np.float32)
        V = (R.T @ V).astype(np.float32)
    u1, u2 = rank_one_abs(U)
    v1, v2 = rank_one_abs(V)
    Uq = np.sign(U)
    Vq = np.sign(V)
    # ((((x * v2) @ Vq^T) * (v1*u2)) @ Uq^T) * u1
    What = (Uq * (u1[:, None] * u2[None, :])) @ (Vq * (v1[:, None] * v2[None, :]))
    # reference _compute_eff_bits: a second term doubles the binary part and the scale count
    if residual:
        eff = (r * 2 * (out_f + in_f + 16) + 32 * (out_f + in_f)) / (out_f * in_f)
    else:
        eff = (r * (out_f + in_f + 16) + 16 * (out_f + in_f)) / (out_f * in_f)
    return What, eff


def littlebit(W, r, use_itq=True, _svd=None, residual=False):
    """Main term, plus an optional term fitted to the residual (the reference's --residual)."""
    What, eff = _one_term(W, r, use_itq, _svd, residual)
    if not residual:
        return What, eff
    R = W - What
    Rhat, _ = _one_term(R, r, use_itq, np.linalg.svd(R, full_matrices=False), residual)
    return What + Rhat, eff


def sign_only(W):
    """Baseline: plain 1-bit sign with a single per-output-row scale (1.0 bpw + scales)."""
    s = np.abs(W).mean(axis=1, keepdims=True)
    return np.sign(W) * s, 1.0 + 16.0 / W.shape[1]


def rel_err(W, What):
    return float(np.linalg.norm(W - What) / np.linalg.norm(W))


def main():
    idx = json.load(open(f"{MODEL}/model.safetensors.index.json"))["weight_map"]
    results = []
    targets = []
    for e in (0, 7, 13, 29, 41, 63):
        for proj in ("gate_proj", "up_proj", "down_proj"):
            k = f"model.layers.1.mlp.experts.{e}.{proj}.weight"
            if k in idx:
                targets.append((k, idx[k]))
    print(f"sampling {len(targets)} expert matrices from layer 1 (64 experts, deepseek_v3 layout)")

    for name, shard in targets:
        with safe_open(f"{MODEL}/{shard}", framework="pt") as f:
            W = f.get_tensor(name).float().numpy()  # bf16 -> fp32
        svd = np.linalg.svd(W, full_matrices=False)  # once per matrix, reused for every rank
        row = {"tensor": name.replace("model.layers.1.mlp.experts.", "e"), "shape": list(W.shape),
               "sign_only": round(rel_err(W, sign_only(W)[0]), 4),
               "sign_bpw": round(sign_only(W)[1], 3)}
        for label, r, res in (("lb05", 392, False), ("lb05res", 260, True),
                              ("lb10", 812, False), ("lb10res", 560, True)):
            t0 = time.perf_counter()
            What, eff = littlebit(W, r, _svd=svd, residual=res)
            row[label] = round(rel_err(W, What), 4)
            row[label + "_bpw"] = round(eff, 3)
            row[label + "_s"] = round(time.perf_counter() - t0, 1)
        results.append(row)
        print(f"  {row['tensor']:<30} sign1bit={row['sign_only']:.3f}  " +
              f"lb@0.50={row['lb05']:.3f}  lb@0.50+res={row['lb05res']:.3f}  "
              f"lb@1.00={row['lb10']:.3f}  lb@1.00+res={row['lb10res']:.3f}  (eff {row['lb10res_bpw']:.2f})")

    json.dump(results, open("F:/Development sites/TRM-Swarm-OS-v2/evidence/LITTLEBIT_INSTELLA_EXPERTS.json", "w"), indent=1)
    print("\nwrote evidence/LITTLEBIT_INSTELLA_EXPERTS.json")


if __name__ == "__main__":
    main()

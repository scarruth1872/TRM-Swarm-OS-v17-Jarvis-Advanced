#!/usr/bin/env python3
"""Build an LBIT2 fixture from a REAL Instella-MoE expert matrix, for the Rust kernel to verify against.

The oracle y_ref is computed from the PACKED SIGNS (bit=1 -> +1, bit=0 -> -1) and the f32 scales, in float64, in the
reference's exact forward order. That way the Rust arms are compared against the artifact they actually read, not
against a continuous tensor they cannot see.
"""
import json, struct, sys
import numpy as np
sys.path.insert(0, "C:/Users/shawn/AppData/Local/hermes/cache/scratch")
import lb_measure_moe as L
from safetensors.torch import safe_open

OUT_BIN = "F:/Development sites/TRM-Swarm-OS-v2/evidence/LITTLEBIT_FIXTURE_gate_l1e0.lbit2"
OUT_JSON = "F:/Development sites/TRM-Swarm-OS-v2/evidence/LITTLEBIT_FIXTURE_gate_l1e0.json"
TENSOR = "model.layers.1.mlp.experts.0.gate_proj.weight"
RANK = 812
SEED = 20261130


def pack_bits(sign_matrix):
    """±1 matrix -> u32 words, bit set = +1 (format §3).

    EVERY ROW IS PADDED TO A WHOLE u32: rank 812 is not a multiple of 32, so contiguous packing would place row r+1's
    first element inside row r's last word and no per-row kernel could index it. Word-per-row alignment is part of the
    format, not an implementation detail.
    """
    rows, cols = sign_matrix.shape
    wpr = (cols + 31) // 32
    flat = np.zeros(rows * wpr * 32, np.uint32)
    pos = 0
    bits = (sign_matrix > 0).astype(np.uint32)
    for r in range(rows):
        flat[pos:pos + cols] = bits[r]
        pos += wpr * 32
    words = (flat[0::32] | (flat[1::32] << 1) | (flat[2::32] << 2) | (flat[3::32] << 3) |
             (flat[4::32] << 4) | (flat[5::32] << 5) | (flat[6::32] << 6) | (flat[7::32] << 7) |
             (flat[8::32] << 8) | (flat[9::32] << 9) | (flat[10::32] << 10) | (flat[11::32] << 11) |
             (flat[12::32] << 12) | (flat[13::32] << 13) | (flat[14::32] << 14) | (flat[15::32] << 15) |
             (flat[16::32] << 16) | (flat[17::32] << 17) | (flat[18::32] << 18) | (flat[19::32] << 19) |
             (flat[20::32] << 20) | (flat[21::32] << 21) | (flat[22::32] << 22) | (flat[23::32] << 23) |
             (flat[24::32] << 24) | (flat[25::32] << 25) | (flat[26::32] << 26) | (flat[27::32] << 27) |
             (flat[28::32] << 28) | (flat[29::32] << 29) | (flat[30::32] << 30) | (flat[31::32] << 31))
    return words.astype(np.uint32), flat.size


def unpack_bits(words, rows, cols):
    """Inverse of pack_bits: row-aligned."""
    wpr = (cols + 31) // 32
    out = np.empty((rows, cols), np.float64)
    ws = np.asarray(words, dtype=np.uint32).reshape(rows, wpr)
    for r in range(rows):
        bits = np.unpackbits(ws[r].view(np.uint8), bitorder="little")[:cols]
        out[r] = np.where(bits == 1, 1.0, -1.0)
    return out


def main():
    idx = json.load(open(f"{L.MODEL}/model.safetensors.index.json"))["weight_map"]
    with safe_open(f"{L.MODEL}/{idx[TENSOR]}", framework="pt") as f:
        W = f.get_tensor(TENSOR).float().numpy()
    out_f, in_f = W.shape
    print(f"{TENSOR}: {W.shape}")

    svd = np.linalg.svd(W, full_matrices=False)
    # recover the factors exactly as the decomposition produced them
    What, eff = L.littlebit(W, RANK, True, svd, False)   # ITQ, no residual (flags bit2)
    # _one_term returns only (What, eff), so the factors are rebuilt here exactly as it built them
    r = RANK
    Uf, S, Vtp = svd
    Uf, S, Vtp = Uf[:, :r], S[:r], Vtp[:r]
    sq = np.sqrt(S).astype(np.float32)
    U = (Uf * sq).astype(np.float32)
    V = (sq[:, None] * Vtp).astype(np.float32)
    Xc = np.concatenate([U, V.T], axis=0).astype(np.float64)
    R = L.itq_rotation(Xc)
    U = (U @ R).astype(np.float32)
    V = (R.T @ V).astype(np.float32)
    u1, u2 = L.rank_one_abs(U)
    v1, v2 = L.rank_one_abs(V)
    Uq, Vq = np.sign(U), np.sign(V)

    Uw, U_n = pack_bits(Uq)
    Vw, V_n = pack_bits(Vq)
    assert U_n >= out_f * r and V_n >= r * in_f

    # THE ORACLE MUST DESCRIBE THE ARTIFACT, NOT THE CONTINUOUS FACTORS.
    # Scales are stored as f16 (16 bits each, per the eff-bits formula), so round them here BEFORE computing y_ref;
    # otherwise the oracle encodes f32 scales that no reader can recover and every arm looks 4e-4 wrong.
    u1 = u1.astype(np.float16).astype(np.float32)
    u2 = u2.astype(np.float16).astype(np.float32)
    v1 = v1.astype(np.float16).astype(np.float32)
    v2 = v2.astype(np.float16).astype(np.float32)

    x = np.random.default_rng(SEED).standard_normal(in_f).astype(np.float32)
    # oracle, float64, reference forward order, FROM THE PACKED BITS
    Uq_p = unpack_bits(Uw, out_f, r)
    Vq_p = unpack_bits(Vw, r, in_f)
    z = x.astype(np.float64) * v2.astype(np.float64)
    h = Vq_p @ z
    g = h * (v1.astype(np.float64) * u2.astype(np.float64))
    y_ref = u1.astype(np.float64) * (Uq_p @ g)

    # reconstruction error FROM THE PACKED BITS — must reproduce the continuous result
    What_p = (Uq_p * (u1[:, None].astype(np.float64) * u2[None, :])) @ (Vq_p * (v1[:, None] * v2[None, :]).astype(np.float64))
    rel = float(np.linalg.norm(W.astype(np.float64) - What_p) / np.linalg.norm(W.astype(np.float64)))

    header = struct.pack("<8sIIIIIIIIQ16s", b"LBIT0002", out_f, in_f, r, 1 << 2, Uw.size, Vw.size,
                         Uw.size * 4 + Vw.size * 4 + (out_f + r + r + in_f) * 2, 0, 0, b"\0" * 16)
    with open(OUT_BIN, "wb") as f:
        f.write(header)
        f.write(Uw.tobytes())
        f.write(Vw.tobytes())
        for vec in (u1, u2, v1, v2):
            f.write(vec.astype(np.float16).tobytes())
        f.write(x.tobytes())

    meta = {"tensor": TENSOR, "out": out_f, "in": in_f, "rank": r, "flags": 4, "eff_bits": round(eff, 4),
            "rel_err_from_packed_bits": round(rel, 4), "x_sha256": __import__("hashlib").sha256(x.tobytes()).hexdigest()[:16],
            "y_ref": y_ref.astype(np.float64).tolist(), "y_norm": float(np.linalg.norm(y_ref)),
            "x_len": in_f, "payload_alignment": 4}
    json.dump(meta, open(OUT_JSON, "w"))

    print(f"eff_bits {eff:.3f}  rel_err(from packed bits) {rel:.4f}  |y| {np.linalg.norm(y_ref):.3f}")
    print(f"wrote {OUT_BIN} and {OUT_JSON}")
    print(f"  u_words {Uw.size}  v_words {Vw.size}  x {x.shape}")


if __name__ == "__main__":
    main()

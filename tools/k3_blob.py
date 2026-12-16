"""Parse trm_uefi_kernel/assets/k3_heads_v2.bin (blob version 3) into tensors.

Layout (from tools/export_k3_heads_v2.py, little-endian):
  magic "K3HD" | version u32 | n_agents u32
  per agent:
    name_len u16, name
    dim u32, state_dim u32, n_experts u32, buckets u32, feat_version u32
    emb [buckets*dim] when buckets>0
    A [state_dim*state_dim], B [state_dim*dim], C [dim*state_dim], D [dim*dim]
    per expert e: w1 [64*dim], b1 [64], w2 [dim*64], b2 [dim]
    gate_w [n_experts*dim], gate_b [n_experts]
    cls_w1 [64*dim], cls_b1 [64], cls_w2 [3*64], cls_b2 [3]
    out_w [dim*dim], out_b [dim]
    norm_w [dim], norm_b [dim]

No dependencies: returns plain lists-of-lists (and flat lists for vectors).
"""
import struct
from pathlib import Path

MAGIC = b"K3HD"


class BlobError(ValueError):
    pass


def parse_k3_blob(path):
    buf = Path(path).read_bytes()
    if buf[:4] != MAGIC:
        raise BlobError(f"{path}: bad magic {buf[:4]!r}")
    version, n_agents = struct.unpack_from("<II", buf, 4)
    if version != 3:
        raise BlobError(f"{path}: expected blob version 3, got {version}")
    off = 12
    agents = []
    for _ in range(n_agents):
        (nlen,) = struct.unpack_from("<H", buf, off); off += 2
        name = buf[off:off + nlen].decode("utf-8"); off += nlen
        dim, state_dim, n_experts, buckets, feat_version = struct.unpack_from("<IIIII", buf, off)
        off += 20
        a = {"name": name, "dim": dim, "state_dim": state_dim,
             "n_experts": n_experts, "buckets": buckets, "feat_version": feat_version,
             "tensors": {}}
        if buckets > 0:
            flat = struct.unpack_from(f"<{buckets*dim}f", buf, off); off += 4 * buckets * dim
            a["tensors"]["emb"] = [list(flat[i*dim:(i+1)*dim]) for i in range(buckets)]
        for key, shape in (("A", (state_dim, state_dim)), ("B", (state_dim, dim)),
                           ("C", (dim, state_dim)), ("D", (dim, dim))):
            n = shape[0] * shape[1]
            flat = struct.unpack_from(f"<{n}f", buf, off); off += 4 * n
            a["tensors"][key] = [list(flat[i*shape[1]:(i+1)*shape[1]]) for i in range(shape[0])]
        for e in range(n_experts):
            for key, shape in ((f"experts.{e}.w1", (64, dim)), (f"experts.{e}.w2", (dim, 64))):
                n = shape[0] * shape[1]
                flat = struct.unpack_from(f"<{n}f", buf, off); off += 4 * n
                a["tensors"][key] = [list(flat[i*shape[1]:(i+1)*shape[1]]) for i in range(shape[0])]
            for key, n in ((f"experts.{e}.b1", 64), (f"experts.{e}.b2", dim)):
                flat = struct.unpack_from(f"<{n}f", buf, off); off += 4 * n
                a["tensors"][key] = [list(flat)]
        for key, shape in (("gate.w", (n_experts, dim)), ("cls.w1", (64, dim)),
                           ("cls.w2", (3, 64)), ("out.w", (dim, dim)),
                           ("norm.w", (1, dim))):
            n = shape[0] * shape[1]
            flat = struct.unpack_from(f"<{n}f", buf, off); off += 4 * n
            a["tensors"][key] = [list(flat[i*shape[1]:(i+1)*shape[1]]) for i in range(shape[0])]
        for key, n in (("gate.b", n_experts), ("cls.b1", 64), ("cls.b2", 3),
                       ("out.b", dim), ("norm.b", dim)):
            flat = struct.unpack_from(f"<{n}f", buf, off); off += 4 * n
            a["tensors"][key] = [list(flat)]
        a["end_off"] = off
        agents.append(a)
    return {"version": version, "n_agents": n_agents, "agents": agents, "total_bytes": len(buf)}


if __name__ == "__main__":
    import json, sys
    path = sys.argv[1] if len(sys.argv) > 1 else "trm_uefi_kernel/assets/k3_heads_v2.bin"
    blob = parse_k3_blob(path)
    man_path = Path(path).with_suffix(".json")
    man = json.loads(man_path.read_text(encoding="utf-8"))
    ok = True
    for ag, mg in zip(blob["agents"], man["agents"]):
        nparams = sum(len(r) for t in ag["tensors"].values() for r in t)
        match = (ag["name"] == mg["agent"] and ag["dim"] == mg["dim"]
                 and ag["state_dim"] == mg["state_dim"] and ag["n_experts"] == mg["n_experts"]
                 and ag["buckets"] == mg["buckets"])
        ok &= match
        print(f"{ag['name']:12s} dim={ag['dim']} state={ag['state_dim']} experts={ag['n_experts']} "
              f"buckets={ag['buckets']} feat_v={ag['feat_version']} params={nparams} "
              f"manifest_match={match}")
    print("total_bytes parsed:", blob["total_bytes"], "agents:", blob["n_agents"], "ALL OK" if ok else "MISMATCH")
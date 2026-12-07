"""store_audit.py - measure every fabric store on this host against the others, read-only.

Three formats, each decoded from its OWN writer's definition rather than guessed:

  .turbovec   128-byte header "TURBOVEC": u32 version@8, dim@20, vectors@24, bits@28, u64 keys_off@32, u32 keys_len@40.
              Rows are `8 + (dim*bits+7)/8` bytes with an f32 scale + f32 vmin prefix; codes are min..max quantized,
              so code 3 is a real level. keys JSON {"keys":[...]} at keys_off.
  .tercode    128-byte header "TRITCODE": dim@12, vectors@16, bits@20, stride@24, keys_off@32, keys_len@40, FNV-1a-64
              of the payload@48. Written FROM THE ENGINE'S OWN TRITS: trit -1 -> code 0, 0 -> code 1, +1 -> code 2,
              code 3 never written. 2 bits per trit.
  .k3         no header, no keys: flat array, 4 bits per trit (one nibble each), 0b00=-1, 0b01=0, 0b11=+1, else illegal.

The comparisons that matter, in order of how much they can settle:

  1. KEY SETS. .tercode and .turbovec both carry doc ids, so their key sets can be joined for real - that is the
     question `/k3/overlap` was refusing, and it is answerable for these two without any guessing.
  2. KEY-MATCHED CONTENT. For keys in both, compare trits: does the packed store carry the same vectors as the
     engine-trit store, or only similar ones?
  3. POSITIONAL CONTENT .k3 vs .tercode. Both are trits, so this is an apples-to-apples comparison (unlike .k3 vs
     .turbovec, which maps two different quantizers together). If the .k3 is the same corpus rendered at 4 bits per
     trit, this lands at ~1.0 and the "only copy" worry dies. If it lands at chance, they are different eras.

Every rate is reported against a chance baseline computed from the two marginals involved, because on ternary data a
bare percentage is unreadable: 35% can mean "no agreement" and 90% can mean "chance".
"""
import json
import struct
import sys
from pathlib import Path

TRIT_OF_NIBBLE = {0: -1, 1: 0, 3: 1}


def _marginals(a, b, ca, cb):
    for t in (-1, 0, 1):
        ca[t] += sum(1 for x in a if x == t)
        cb[t] += sum(1 for x in b if x == t)


def _chance(ca, cb, total):
    if not total:
        return None
    return sum((ca[t] / total) * (cb[t] / total) for t in (-1, 0, 1))


class Turbovec:
    def __init__(self, path):
        self.path = path
        self.fh = path.open("rb")
        h = self.fh.read(128)
        assert h[:8] == b"TURBOVEC", h[:8]
        self.version = struct.unpack_from("<I", h, 8)[0]
        self.dim = struct.unpack_from("<I", h, 20)[0]
        self.vectors = struct.unpack_from("<I", h, 24)[0]
        self.bits = struct.unpack_from("<I", h, 28)[0]
        self.keys_off = struct.unpack_from("<Q", h, 32)[0]
        self.keys_len = struct.unpack_from("<I", h, 40)[0]
        self.per_vec = 8 + (self.dim * self.bits + 7) // 8
        self.header = 128
        self.fh.seek(self.keys_off)
        self.keys = json.loads(self.fh.read(self.keys_len).decode("utf-8", "replace")).get("keys") or []
        self.key_index = {k: i for i, k in enumerate(self.keys)}

    def row(self, i):
        self.fh.seek(self.header + i * self.per_vec)
        row = self.fh.read(self.per_vec)
        blob = row[8:]
        out = []
        mask = (1 << self.bits) - 1
        for j in range(self.dim):
            c = (blob[(j * self.bits) // 8] >> ((j * self.bits) % 8)) & mask
            out.append(-1 if c == 0 else (0 if c == 1 else 1))
        return out


class Tercode:
    def __init__(self, path):
        self.path = path
        self.fh = path.open("rb")
        h = self.fh.read(128)
        assert h[:8] == b"TRITCODE", h[:8]
        self.version = struct.unpack_from("<I", h, 8)[0]
        self.dim = struct.unpack_from("<I", h, 12)[0]
        self.vectors = struct.unpack_from("<I", h, 16)[0]
        self.bits = struct.unpack_from("<I", h, 20)[0]
        self.stride = struct.unpack_from("<I", h, 24)[0]
        self.keys_off = struct.unpack_from("<Q", h, 32)[0]
        self.keys_len = struct.unpack_from("<I", h, 40)[0]
        self.fnv = struct.unpack_from("<Q", h, 48)[0]
        self.header = 128
        self.fh.seek(self.keys_off)
        obj = json.loads(self.fh.read(self.keys_len).decode("utf-8", "replace"))
        self.keys = obj.get("keys") if isinstance(obj, dict) else None
        self.keys = self.keys or []
        self.key_index = {k: i for i, k in enumerate(self.keys)}

    def row(self, i):
        self.fh.seek(self.header + i * self.stride)
        blob = self.fh.read(self.stride)
        out = []
        mask = (1 << self.bits) - 1
        for j in range(self.dim):
            c = (blob[(j * self.bits) // 8] >> ((j * self.bits) % 8)) & mask
            # writer: -1 -> 0, 0 -> 1, +1 -> 2, code 3 never written
            out.append(-1 if c == 0 else (0 if c == 1 else 1))
        return out


class K3:
    def __init__(self, path, dim):
        self.path = path
        self.size = path.stat().st_size
        self.dim = dim
        self.stride = (dim + 1) // 2          # 4 bits per trit
        self.fh = path.open("rb")

    def scan(self, block=4 << 20):
        nz = 0
        last = -1
        off = 0
        spans = 0
        in_span = False
        self.fh.seek(0)
        while True:
            b = self.fh.read(block)
            if not b:
                break
            if b.count(0) != len(b):
                idx = len(b) - b.rstrip(b"\x00").__len__()
                for i, c in enumerate(b):
                    if c:
                        nz += 1
                        last = off + i
            off += len(b)
        return dict(size=self.size, nonzero=nz, last_nonzero=last,
                    rows=(last + 1) // self.stride if last > 0 else 0,
                    written_unused_pct=round(100.0 * (self.size - (last + 1)) / self.size, 1))

    def row(self, i):
        self.fh.seek(i * self.stride)
        raw = self.fh.read(self.stride)
        out, illegal = [], 0
        for b in raw:
            for nib in (b & 0x0F, b >> 4):
                if len(out) >= self.dim:
                    break
                if nib in TRIT_OF_NIBBLE:
                    out.append(TRIT_OF_NIBBLE[nib])
                else:
                    illegal += 1
                    out.append(0)
        return out, illegal


def compare(name_a, get_a, n_a, name_b, get_b, n_b, sample=1500):
    """Compare two row getters at matched indices; report agreement against chance."""
    n = min(n_a, n_b)
    if n <= 0:
        return {"error": "no overlapping rows"}
    step = max(1, n // sample)
    ca, cb = {-1: 0, 0: 0, 1: 0}, {-1: 0, 0: 0, 1: 0}
    agree = total = 0
    illegal_total = 0
    for i in range(0, n, step):
        a = get_a(i)
        b = get_b(i)
        # a getter may return (trits, illegal_nibbles) - the .k3 does, because it has to report both. Unwrap BOTH
        # sides: the first version only unwrapped b, zipped the tuple (trits, count) against a row, and reported
        # "3,028 trits" for 1,514 rows of 768 plus a marginal of 193.4 - a measurement of the bug, not of the store.
        if isinstance(a, tuple):
            a, ill_a = a
            illegal_total += ill_a
        if isinstance(b, tuple):
            b, ill_b = b
            illegal_total += ill_b
        if a is None or b is None or len(a) != len(b):
            continue
        agree += sum(1 for x, y in zip(a, b) if x == y)
        total += len(a)
        _marginals(a, b, ca, cb)
    ch = _chance(ca, cb, total)
    return {
        "a": name_a, "b": name_b, "rows_sampled": (n + step - 1) // step,
        "trits": total,
        "agreement": round(agree / total, 4) if total else None,
        "chance": round(ch, 4) if ch is not None else None,
        "minus_chance": round(agree / total - ch, 4) if total and ch is not None else None,
        "marginals_a": {str(k): round(v / total, 4) for k, v in ca.items()} if total else None,
        "marginals_b": {str(k): round(v / total, 4) for k, v in cb.items()} if total else None,
        "illegal_in_b": illegal_total,
    }


def keysets(name_a, a, name_b, b, report):
    sa, sb = set(a), set(b)
    inter = sa & sb
    report["key_sets"] = report.get("key_sets", {})
    report["key_sets"][f"{name_a} vs {name_b}"] = {
        "unique_a": len(sa), "unique_b": len(sb), "shared": len(inter),
        "only_a": len(sa - sb), "only_b": len(sb - sa),
        "jaccard": round(len(inter) / len(sa | sb), 4) if sa | sb else None,
        "a_covers_b": (sb - sa) == set(),
        "sample_only_b": sorted(sb - sa)[:5],
    }
    return inter


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    report = {"root": str(root), "stores": {}}
    tv = tvf = tc = tcf = k3 = None
    p_tv = root / "swarm_v2_nand_fabric.turbovec"
    p_tc = root / "swarm_v2_nand_fabric.tercode"
    p_k3 = root / "swarm_v2_nand_fabric.k3"
    if p_tv.exists():
        tv = Turbovec(p_tv); tvf = True
        report["stores"]["turbovec"] = {
            "bytes": p_tv.stat().st_size, "version": tv.version, "dim": tv.dim, "vectors": tv.vectors,
            "bits": tv.bits, "per_vec": tv.per_vec, "keys": len(tv.keys),
            "rows_end_equals_keys_off": 128 + tv.vectors * tv.per_vec == tv.keys_off,
        }
    if p_tc.exists():
        tc = Tercode(p_tc); tcf = True
        report["stores"]["tercode"] = {
            "bytes": p_tc.stat().st_size, "version": tc.version, "dim": tc.dim, "vectors": tc.vectors,
            "bits": tc.bits, "stride": tc.stride, "keys": len(tc.keys), "fnv": hex(tc.fnv),
            "rows_end_equals_keys_off": 128 + tc.vectors * tc.stride == tc.keys_off,
        }
    dim = (tv.dim if tv else (tc.dim if tc else 768))
    k3scan = None
    if p_k3.exists():
        k3 = K3(p_k3, dim)
        k3scan = k3.scan()          # one pass over 767 MB, reused by every comparison below
        report["stores"]["k3"] = k3scan

    if tv and tc:
        inter = keysets("tercode", tc.keys, "turbovec", tv.keys, report)
        # key-matched content: pull the turbovec row by key, not by position
        rows = [k for k in list(inter)[:1200]]
        ca, cb = {-1: 0, 0: 0, 1: 0}, {-1: 0, 0: 0, 1: 0}
        agree = total = 0
        for k in rows:
            a = tc.row(tc.key_index[k])
            b = tv.row(tv.key_index[k])
            if len(a) != len(b):
                continue
            agree += sum(1 for x, y in zip(a, b) if x == y)
            total += len(a)
            _marginals(a, b, ca, cb)
        ch = _chance(ca, cb, total)
        report["key_matched_content"] = {
            "keys_compared": len(rows), "trits": total,
            "agreement": round(agree / total, 4) if total else None,
            "chance": round(ch, 4) if ch is not None else None,
            "minus_chance": round(agree / total - ch, 4) if total and ch is not None else None,
            "marginals_tercode": {str(k): round(v / total, 4) for k, v in ca.items()} if total else None,
            "marginals_turbovec": {str(k): round(v / total, 4) for k, v in cb.items()} if total else None,
        }
    if tc and k3:
        # both are trits, so this is apples to apples: no quantizer bridge is needed or assumed
        report["k3_vs_tercode_positional"] = compare(
            "k3", lambda i: k3.row(i), k3scan["rows"],
            "tercode", lambda i: tc.row(i), tc.vectors)
    if tv and k3:
        report["k3_vs_turbovec_positional"] = compare(
            "k3", lambda i: k3.row(i), k3scan["rows"],
            "turbovec", lambda i: tv.row(i), tv.vectors)

    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()

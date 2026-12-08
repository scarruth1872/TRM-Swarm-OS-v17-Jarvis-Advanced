"""dedupe_store_rebuild.py - rebuild a keyed ternary store with duplicate ids collapsed. NEVER edits in place.

Measured reason this exists: on NODE-004 both keyed stores hold **207,364 rows for 206,739 unique ids** - 196 ids stored
up to four times (`src/.../k3_shard.rs#0` appears x4), 625 surplus rows. A query whose best match is one of those chunks
fills up to four top-k slots with identical text while every score still looks correct.

Safety rules, in order of importance:

1. DRY RUN IS THE DEFAULT. Without `--out` and `--approve NAME` it only reports what it would do.
2. IT NEVER TOUCHES THE SOURCE. It writes a NEW file and prints the swap as a plan for the owner to run.
3. IT REFUSES TO COLLAPSE A CONFLICT. Duplicate ids whose row bytes differ mean the key is not a key; collapsing them
   would silently pick one of two different vectors. The tool reports the count and stops.
4. IT VERIFIES ITS OWN OUTPUT by re-parsing it: row count == key count == unique ids, `rows_end == keys_off`, the
   payload FNV recomputed, and sampled rows byte-identical to the source rows they came from.

Written for the `.tercode` store (TRITCODE: 128-byte header, dim@12, vectors@16, bits@20, stride@24, keys_off@32,
keys_len@40, payload FNV-1a-64@48) and the `.turbovec` store (TURBOVEC: dim@20, vectors@24, bits@28, keys_off@32,
keys_len@40). Both carry a keys JSON at keys_off.
"""
import argparse
import collections
import json
import struct
import sys
from pathlib import Path

MAGIC_TERCODE = b"TRITCODE"
MAGIC_TURBOVEC = b"TURBOVEC"


def fnv1a64(b):
    h = 0xCBF29CE484222325
    for x in b:
        h ^= x
        h = (h * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


class Store:
    """Read-only view of either keyed format; rows are raw bytes so nothing is re-encoded."""

    def __init__(self, path):
        self.path = Path(path)
        with self.path.open("rb") as f:
            h = f.read(128)
        if h[:8] == MAGIC_TERCODE:
            self.kind = "tercode"
            self.version = struct.unpack_from("<I", h, 8)[0]
            self.dim = struct.unpack_from("<I", h, 12)[0]
            self.vectors = struct.unpack_from("<I", h, 16)[0]
            self.bits = struct.unpack_from("<I", h, 20)[0]
            self.stride = struct.unpack_from("<I", h, 24)[0]
            self.keys_off = struct.unpack_from("<Q", h, 32)[0]
            self.keys_len = struct.unpack_from("<I", h, 40)[0]
            self.fnv = struct.unpack_from("<Q", h, 48)[0]
        elif h[:8] == MAGIC_TURBOVEC:
            self.kind = "turbovec"
            self.version = struct.unpack_from("<I", h, 8)[0]
            self.dim = struct.unpack_from("<I", h, 20)[0]
            self.vectors = struct.unpack_from("<I", h, 24)[0]
            self.bits = struct.unpack_from("<I", h, 28)[0]
            self.stride = 8 + (self.dim * self.bits + 7) // 8
            self.keys_off = struct.unpack_from("<Q", h, 32)[0]
            self.keys_len = struct.unpack_from("<I", h, 40)[0]
            self.fnv = None
        else:
            raise SystemExit(f"{self.path}: unknown magic {h[:8]!r}")
        self.header = bytearray(h)
        with self.path.open("rb") as f:
            f.seek(self.keys_off)
            obj = json.loads(f.read(self.keys_len).decode("utf-8", "replace"))
        self.keys = obj.get("keys") or []
        if len(self.keys) != self.vectors:
            raise SystemExit(f"{self.path}: {len(self.keys)} keys for {self.vectors} vectors - refusing to rebuild "
                             "a store that does not agree with itself")
        self.size = self.path.stat().st_size
        self.rows_end = 128 + self.vectors * self.stride
        self.self_consistent = self.rows_end == self.keys_off

    def row(self, i):
        with self.path.open("rb") as f:
            f.seek(128 + i * self.stride)
            return f.read(self.stride)

    def payload_fnv(self):
        h = 0xCBF29CE484222325
        with self.path.open("rb") as f:
            f.seek(128)
            left = self.vectors * self.stride
            while left > 0:
                b = f.read(min(4 << 20, left))
                if not b:
                    break
                left -= len(b)
                for x in b:
                    h ^= x
                    h = (h * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
        return h


def plan(store, policy="refuse", sample_conflicts=8):
    """Which rows to keep, what the duplicates look like, and whether collapsing would be lossy.

    A duplicate id whose copies differ in BYTES is not a duplicate row - it is the same document id naming two
    different vectors, which happens when a chunk is re-embedded (measured on NODE-004: 193 ids, median agreement
    between copies 0.755, +0.25 over chance - related text, different vector). The policy therefore has to be named
    by the owner; "refuse" is the default and the tool will not choose one silently.
    """
    positions = {}
    for i, key in enumerate(store.keys):
        positions.setdefault(key, []).append(i)
    keep = []
    chosen = {}
    extra = 0
    identical = 0
    conflicts = []
    for key, idxs in positions.items():
        if len(idxs) == 1:
            keep.append(idxs[0])
            chosen[key] = idxs[0]
            continue
        extra += len(idxs) - 1
        first = idxs[0]
        rows = [store.row(i) for i in idxs]
        if all(r == rows[0] for r in rows[1:]):
            identical += len(idxs) - 1
        elif len(conflicts) < sample_conflicts:
            conflicts.append({"id": key, "copies": len(idxs), "rows": idxs[:6]})
        pick = idxs[-1] if policy == "last" else idxs[0]
        keep.append(pick)
        chosen[key] = pick
    keep.sort()
    counts = collections.Counter(store.keys)
    return {
        "store": str(store.path), "kind": store.kind, "rows": store.vectors, "unique": len(keep),
        "duplicate_ids": sum(1 for n in counts.values() if n > 1),
        "max_copies_of_one_id": max(counts.values()) if counts else 0,
        "extra_rows": extra,
        "duplicate_rows_identical": identical,
        "duplicate_rows_conflicting": extra - identical,
        "conflict_examples": conflicts,
        "policy": policy,
        "keep_rows": len(keep),
        "self_consistent_source": store.self_consistent,
        "source_fnv_matches_payload": (store.fnv == store.payload_fnv()) if store.fnv is not None else None,
        "_keep": keep, "_chosen": chosen,
    }


def rebuild(store, keep, out_path, approve):
    out = Path(out_path)
    if out.exists():
        raise SystemExit(f"refusing: {out} already exists - this tool never overwrites")
    if out.resolve() == store.path.resolve():
        raise SystemExit("refusing: output path is the source store")
    header = bytearray(store.header)
    keys = []
    h = 0xCBF29CE484222325
    with store.path.open("rb") as src, out.open("wb") as dst:
        dst.write(header)                       # placeholder, patched below
        src.seek(128)
        for i in keep:
            src.seek(128 + i * store.stride)
            row = src.read(store.stride)
            if len(row) != store.stride:
                raise SystemExit(f"short read at row {i}")
            dst.write(row)
            keys.append(store.keys[i])
            if store.kind == "tercode":
                for x in row:
                    h ^= x
                    h = (h * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
        keys_off = 128 + len(keep) * store.stride
        keys_blob = json.dumps({"keys": keys}, separators=(",", ":")).encode()
        dst.write(keys_blob)
        if store.kind == "tercode":
            struct.pack_into("<I", header, 16, len(keep))
            struct.pack_into("<Q", header, 32, keys_off)
            struct.pack_into("<I", header, 40, len(keys_blob))
            struct.pack_into("<Q", header, 48, h)
        else:
            struct.pack_into("<I", header, 24, len(keep))
            struct.pack_into("<Q", header, 32, keys_off)
            struct.pack_into("<I", header, 40, len(keys_blob))
        dst.seek(0)
        dst.write(header)
        dst.flush()
    return out, {"rows_written": len(keep), "keys_off": keys_off, "keys_len": len(keys_blob),
                 "fnv": hex(h) if store.kind == "tercode" else None, "approved_by": approve}


def verify(store, out_path, chosen, sample=300):
    """Re-parse the output and prove it is the source minus the duplicates - not a different store."""
    new = Store(out_path)
    problems = []
    if new.vectors != len(set(new.keys)):
        problems.append(f"vectors {new.vectors} != unique keys {len(set(new.keys))}")
    if not new.self_consistent:
        problems.append(f"rows_end {new.rows_end} != keys_off {new.keys_off}")
    if new.kind == "tercode" and new.fnv != new.payload_fnv():
        problems.append(f"payload FNV {hex(new.fnv)} != recomputed {hex(new.payload_fnv())}")
    if new.dim != store.dim or new.bits != store.bits or new.stride != store.stride:
        problems.append("geometry changed (dim/bits/stride)")
    # every kept id must carry the bytes of the copy the policy selected - not merely "a" copy
    src_index = chosen
    checked = 0
    step = max(1, len(new.keys) // sample)
    same = 0
    with new.path.open("rb") as f:
        for j in range(0, len(new.keys), step):
            key = new.keys[j]
            si = src_index.get(key)
            if si is None:
                problems.append(f"id {key[:60]} exists in output but not source")
                break
            f.seek(128 + j * new.stride)
            a = f.read(new.stride)
            if store.row(si) == a:
                same += 1
            checked += 1
    return {"output": str(out_path), "rows": new.vectors, "unique_keys": len(set(new.keys)),
            "self_consistent": new.self_consistent, "rows_sampled": checked, "rows_identical_to_source": same,
            "problems": problems, "ok": not problems and same == checked}


def main():
    ap = argparse.ArgumentParser(description="Rebuild a keyed ternary store without duplicate ids (never in place).")
    ap.add_argument("store")
    ap.add_argument("--out", help="path for the NEW store; omit for a dry run")
    ap.add_argument("--approve", help="name of the owner approving this rebuild; required to write")
    ap.add_argument("--conflict-policy", choices=["refuse", "first", "last"], default="refuse",
                    help="what to do when one id has copies with DIFFERENT bytes: refuse (default), keep the first "
                         "write, or keep the last append. 'last' is only correct if the store is an append-only log "
                         "and the newest write is the current truth - that is the owner's call, so it must be named.")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    store = Store(a.store)
    p = plan(store, a.conflict_policy)
    keep = p.pop("_keep")
    chosen = p.pop("_chosen")
    report = {"source": {k: v for k, v in p.items()}, "dry_run": not a.out}
    if a.out and not a.approve:
        raise SystemExit("refusing: --out requires --approve OWNER. This store belongs to another host; the owner "
                         "must be named in the rebuild record.")
    if a.out:
        if p["duplicate_rows_conflicting"] and a.conflict_policy == "refuse":
            raise SystemExit(
                f"refusing: {p['duplicate_rows_conflicting']} duplicate rows carry DIFFERENT bytes than their first "
                "copy, i.e. one document id names more than one vector. Collapsing those silently picks a vector. "
                "Name a policy (--conflict-policy first|last) in the rebuild record, or resolve those ids first. "
                "Examples: " + json.dumps(p["conflict_examples"])[:400])
        out, wrote = rebuild(store, keep, a.out, a.approve)
        report["write"] = wrote
        report["verify"] = verify(store, out, chosen)
        report["swap_plan"] = [
            f"1. quiesce the kernel that serves {store.path.name}",
            f"2. keep the original: renv {store.path.name} {store.path.name}.pre-dedupe",
            f"3. mv {out.name} {store.path.name}   (same directory, no copy)",
            "4. start the kernel, then re-run tools/store_audit.py and confirm duplicate ids == 0",
        ]
        report["NOT_DONE"] = "the swap was NOT performed: it is the store owner's call"
    if a.json:
        print(json.dumps(report, indent=1, default=str))
    else:
        s = report["source"]
        print(f"{s['kind']}  {s['store']}")
        print(f"  rows {s['rows']:,}  unique {s['unique']:,}  duplicate ids {s['duplicate_ids']}  "
              f"extra rows {s['extra_rows']}")
        print(f"  duplicate rows identical {s['duplicate_rows_identical']}  conflicting "
              f"{s['duplicate_rows_conflicting']}")
        print(f"  source self-consistent {s['self_consistent_source']}  fnv matches payload "
              f"{s['source_fnv_matches_payload']}")
        if report["dry_run"]:
            print("  DRY RUN - pass --out <new path> --approve <owner> to write a candidate")
        else:
            v = report["verify"]
            print(f"  wrote {report['write']['rows_written']:,} rows -> {v['output']}")
            print(f"  verify: self_consistent {v['self_consistent']}  sampled {v['rows_sampled']}  "
                  f"identical {v['rows_identical_to_source']}  problems {v['problems']}  OK {v['ok']}")
            print("  " + "\n  ".join(report["swap_plan"]))
            print(f"  {report['NOT_DONE']}")
    sys.exit(0 if (report["dry_run"] or report.get("verify", {}).get("ok")) else 1)


if __name__ == "__main__":
    main()

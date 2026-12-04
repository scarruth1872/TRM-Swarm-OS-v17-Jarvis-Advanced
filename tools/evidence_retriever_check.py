"""Prove the Python retriever now reads the newest index and parses it once.

Before the fix: build_index() read ONLY data/council_evidence_index.json (the legacy 4 MB v1 artifact) and re-parsed
it on every call, because retrieve() calls build_index() each time. Measured 2026-12-04: 372 ms per retrieve on a
57 MB index, and the chunk count was whatever v1 held rather than the kernel's current corpus.
"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from swarm_v2.core import evidence_retriever as er  # noqa: E402

path = er._newest_index()
print("resolved index:", path.relative_to(ROOT), "| exists:", path.exists())

t0 = time.perf_counter()
first = er.build_index()
t1 = time.perf_counter()
second = er.build_index()
t2 = time.perf_counter()

n = len(first.get("chunks") or [])
print(f"chunks {n} | first load {1000*(t1-t0):.1f} ms | second load {1000*(t2-t1):.3f} ms")
print("serves the newest versioned index:", path.name.startswith("council_evidence_index_v"))
print("parsed once (second call is cache):", (t2 - t1) < (t1 - t0) / 20)

ok = (
    path.name.startswith("council_evidence_index_v")
    and n > 3000
    and (t2 - t1) < (t1 - t0) / 20
)
print("RESULT:", "PASS" if ok else "FAIL")
raise SystemExit(0 if ok else 1)

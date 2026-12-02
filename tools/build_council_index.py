#!/usr/bin/env python3
"""Build the council's v2 evidence index: canonical facts + documents, one embedder, one manifest.

WHY v2 (measured 2026-11-24, docs/TRM_MoE_Inventory_Probe_2026-11-24.md)
------------------------------------------------------------------------
The shipped index (`data/council_evidence_index.json`, 558 chunks from 105 narrative files) could not
answer a single question about the platform: every top-1 was semantically unrelated (cosine 0.60-0.65),
and both resident MoE models answered the same questions WRONG and confidently (council port "443",
A2 as a set-theoretic relation). The facts those questions asked about — ports, axioms, module counts,
routes — were never in the corpus at all. They live in constants and in the module scan.

So v2 adds a first block of chunks generated from `GET /platform/facts` and `GET /council/axioms`:
one short, self-contained, checkable sentence per fact, each carrying its key string verbatim. The
document corpus follows, chunked the same way as v1 so the two remain comparable.

Rules kept:
  * fail-closed — if the embedder does not answer, write nothing and exit 2. A stale index that looks
    authoritative is worse than no index (same rule as build_memory_index.py);
  * never overwrite v1 (`council_evidence_index.json`); v2 goes to its own file so a bad build cannot
    cost the platform its working retriever;
  * the manifest records model, dim, counts, sha256 and timings, so a later measurement can prove which
    index produced which verdict.

Usage:
  python tools/build_council_index.py                 # facts + docs + evidence
  python tools/build_council_index.py --no-corpus     # facts only (fast smoke build)
  python tools/build_council_index.py --max-docs 20   # bounded trial run
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.request

# Self-citation exclusion, applied by DEFAULT (2026-11-24).
#
# The relevance gate failed 6/24 and three of the six were the corpus citing itself: reports ABOUT an
# evaluation sat inside the index, so the retriever could return the exam paper as evidence. The first fix
# was an `--exclude` flag passed by hand for one round — which means the next plain rebuild silently puts
# the exam papers back and the failure returns without anyone noticing. A guard that has to be remembered is
# not a guard, so these are applied unless `--allow-self-citation` is passed explicitly to REPRODUCE the old
# failure. Council output is excluded on the same rule: a document the platform wrote about itself is not
# independent evidence of what the platform does.
SELF_CITATION_GLOBS = (
    # evaluation reports that quote the questions verbatim
    "docs/TRM_Phase1_*",
    "docs/phase1_*",
    "docs/TRM_Blind_Run_*",
    # council-written findings and falsification records
    "docs/FINDING-council-*",
    "evidence/COUNCIL_*",
    "evidence/article-191-council-*",
)

COUNCIL = "http://127.0.0.1:8022"
EMBED = "http://127.0.0.1:8593"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "council_evidence_index_v2.json")
META = os.path.join(ROOT, "data", "council_evidence_index_v2_meta.json")
# overwritten in main() from --out so a rebuild cannot silently replace the artifact a gate already scored
CHUNK_CHARS = 900
BATCH = 16


def get_json(url, timeout=60):
    return json.loads(urllib.request.urlopen(url, timeout=timeout).read())


def embed_batch(texts):
    body = json.dumps({"model": "nomic-embed-text", "input": texts}).encode()
    req = urllib.request.Request(f"{EMBED}/v1/embeddings", data=body,
                                 headers={"Content-Type": "application/json"})
    d = json.loads(urllib.request.urlopen(req, timeout=180).read())
    vecs = [row["embedding"] for row in d["data"]]
    if len(vecs) != len(texts):
        raise RuntimeError(f"embedder returned {len(vecs)} vectors for {len(texts)} texts")
    return vecs


def facts_chunks():
    """One checkable sentence per fact, phrased the way a question would ask it."""
    out = []
    f = get_json(f"{COUNCIL}/platform/facts")
    svc, ports = f["service"], f["ports"]
    out.append(("platform/facts", 0,
                f"The {svc['binary']} (the TRM council server) listens on TCP port {ports['council']}, "
                f"http://127.0.0.1:{ports['council']}. Its build reports version {svc['version']}."))
    # MEASURED 2026-11-24 (gate A, 3/4): the "port assignments" chunk ranked 3rd behind route chunks
    # because 26 route lines each repeat "on port 8022" while nothing said "embedding server = 8593" as
    # its own subject. Each service now gets a sentence whose subject IS the service.
    out.append(("platform/facts", 1,
                f"The embedding server (the embedder that turns text into 768-dimension vectors, "
                f"nomic-embed-text) listens on TCP port {ports['embedder']}, "
                f"http://127.0.0.1:{ports['embedder']}."))
    out.append(("platform/facts", 2,
                f"The LLM vote model server listens on TCP port {ports['vote_model']}, "
                f"http://127.0.0.1:{ports['vote_model']}; the council asks it for one vote per agent."))
    out.append(("platform/facts", 3,
                f"Port assignments, summarised: council server {ports['council']}, LLM vote model "
                f"{ports['vote_model']}, embedder {ports['embedder']}. The council does not listen on 443; "
                f"443 is the default HTTPS port and is unrelated to this platform."))
    km = f["kernel_modules"]
    out.append(("platform/facts", 2,
                f"The TRM kernel has {km['total']} modules from the live scan: {km['real']} hand-written "
                f"intelligence (REAL) and {km['ported']} mechanical ports (PORTED); source {km['source']}."))
    ax = f["axioms"]
    for i, a in enumerate(ax["axioms"]):
        out.append(("council/axioms", i,
                    f"Axiom {a['id']} — {a['name']}: {a['test']}"))
    n = len(ax["axioms"])
    out.append(("council/axioms", n,
                "The council's axiom set is A1 oneness ('I am because we are'), A2 free will (whose consent "
                "authorises this), A3 service, A4 reversibility, A5 truth, A6 restraint is also a choice. "
                f"Two-sided rule: {ax['two_sided_rule']}"))
    out.append(("council/axioms", n + 1,
                "The council's decision ladder, in order: " + " | ".join(ax["ladder"])))
    # MEASURED 2026-11-24: 26 separately-embedded route lines formed a dense cluster around every
    # port/route question and pushed the correct answer to rank 3 (229 chunks mention 8022 vs 68 for 8593).
    # One grouped chunk keeps the information and removes the dilution.
    route_list = "; ".join(f"{r['signature']}" for r in f["routes"])
    out.append(("platform/routes", 0,
                f"host_council_server on port {ports['council']} serves these {len(f['routes'])} canonical "
                f"routes: {route_list}."))
    for i, note in enumerate(f.get("known_absences", [])):
        out.append(("platform/absences", i, "Known limitation: " + note))
    return out


def pack_sentences(para: str, budget: int) -> list:
    """Split an oversized paragraph WITHOUT cutting through a sentence.

    A sentence longer than the whole budget still has to be cut (no chunk may exceed the embedder's limit), but it is
    cut on a word boundary and its remainder is carried forward, so no more than one sentence per oversized paragraph
    is ever broken.
    """
    import re as _re
    sents = [x for x in _re.split(r"(?<=[.!?])\s+", para.strip()) if x.strip()]
    out, cur = [], ""
    for s in sents:
        if len(s) > budget:
            if cur:
                out.append(cur); cur = ""
            while len(s) > budget:
                cut = s.rfind(" ", 0, budget)
                cut = budget if cut <= 0 else cut
                out.append(s[:cut]); s = s[cut:].lstrip()
            cur = s
            continue
        if len(cur) + len(s) + 1 <= budget:
            cur = (cur + " " + s).strip()
        else:
            out.append(cur); cur = s
    if cur:
        out.append(cur)
    return out


def corpus_chunks(max_docs=None, exclude=()):
    """exclude: fnmatch globs matched against "<sub>/<name>". MEASURED 2026-11-24 (relevance gate FAIL 6/24):
    the corpus contained the evaluation questions verbatim - 22 chunk hits - because reports ABOUT the
    evaluation sat inside it, so the retriever could cite the exam paper. Those globs are now excluded
    explicitly rather than ranked down: a document that quotes the questions is not evidence."""
    import fnmatch
    out = []
    files = []
    for sub in ("docs", "evidence"):
        d = os.path.join(ROOT, sub)
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            p = os.path.join(d, name)
            # Prose only. MEASURED 2026-11-24: the 94 .json + 20 .jsonl evidence dumps chunk into
            # thousands of 900-char slices of machine output, which cost embed time and dilute the
            # index with text nobody asks a question about. Docs and .txt/.md evidence are the corpus.
            if not name.lower().endswith((".md", ".txt")):
                continue
            if any(fnmatch.fnmatch(f"{sub}/{name}", g) for g in exclude):
                continue
            if os.path.isfile(p) and 200 < os.path.getsize(p) < 3_000_000:
                files.append(p)
    if max_docs:
        files = files[:max_docs]
    for p in files:
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError:
            continue
        rel = os.path.relpath(p, ROOT).replace("\\", "/")
        # paragraph chunks, merged up to CHUNK_CHARS so a fact is not split from its subject
        cur, idx = "", 0
        for para in text.split("\n\n"):
            para = para.strip()
            if not para:
                continue
            # MEASURED 2026-11-24: a single paragraph longer than the chunk budget (17 MB of evidence
            # JSON has multi-hundred-KB "paragraphs") was sent whole and the embedder answered HTTP 500,
            # killing the build at chunk 1488. Split anything oversized instead of trusting input.
            #
            # MEASURED 2026-12-02: splitting at arbitrary character offsets cut SENTENCES in half, so a claim
            # that quotes one sentence of the corpus had no single chunk containing it - 3 of 12 verbatim-true
            # claims were then abstained on with coverage 0.0 because each half held only part of the claim's
            # content words. Split on sentence boundaries and pack sentences up to the budget instead.
            if len(para) > CHUNK_CHARS:
                if cur:
                    out.append((rel, idx, cur)); idx += 1; cur = ""
                for piece in pack_sentences(para, CHUNK_CHARS):
                    out.append((rel, idx, piece)); idx += 1
                continue
            if len(cur) + len(para) + 2 <= CHUNK_CHARS:
                cur = (cur + "\n\n" + para).strip()
                continue
            if cur:
                out.append((rel, idx, cur)); idx += 1
            cur = para
        if cur:
            out.append((rel, idx, cur))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-corpus", action="store_true")
    ap.add_argument("--max-docs", type=int, default=None)
    ap.add_argument("--out", default="v2", help="suffix: writes data/council_evidence_index_<out>.json")
    ap.add_argument("--exclude", action="append", default=[], metavar="GLOB",
                    help="fnmatch glob on '<sub>/<name>'; repeatable. Excluded files are NOT indexed.")
    ap.add_argument("--allow-self-citation", action="store_true",
                    help="index the evaluation reports and council output that SELF_CITATION_GLOBS excludes "
                         "by default. Only for reproducing the 6/24 failure.")
    a = ap.parse_args()

    global OUT, META
    OUT = os.path.join(ROOT, "data", f"council_evidence_index_{a.out}.json")
    META = os.path.join(ROOT, "data", f"council_evidence_index_{a.out}_meta.json")
    t0 = time.time()
    try:
        chunks = facts_chunks()
    except Exception as e:
        print(f"  FAIL: /platform/facts unreachable ({e}) — nothing written", file=sys.stderr)
        return 2
    n_facts = len(chunks)
    if not a.no_corpus:
        exclude = tuple(a.exclude) if a.allow_self_citation else tuple(a.exclude) + SELF_CITATION_GLOBS
        if not a.allow_self_citation:
            print(f"  excluding {len(SELF_CITATION_GLOBS)} self-citation globs (exam papers + council output)")
        chunks += corpus_chunks(a.max_docs, exclude)

    texts = [c[2] for c in chunks]
    vecs = []
    skipped = []
    t_embed = time.time()
    for i in range(0, len(texts), BATCH):
        batch = texts[i:i + BATCH]
        try:
            vecs.extend(embed_batch(batch))
        except Exception:
            # One unembeddable text must not silently kill the build, and must not be silently
            # dropped either: retry each item alone, and record every casualty in the manifest.
            for t in batch:
                try:
                    vecs.extend(embed_batch([t]))
                except Exception as e:
                    skipped.append({"chars": len(t), "err": str(e)[:60], "head": t[:120]})
                    vecs.append(None)
        print(f"  embedded {min(i+BATCH, len(texts))}/{len(texts)}", end="\r", flush=True)
    if skipped:
        print(f"  {len(skipped)} chunks could not be embedded and will be excluded")
    keep = [(c, v) for c, v in zip(chunks, vecs) if v is not None]
    chunks = [c for c, _ in keep]
    vecs = [v for _, v in keep]
    dim = len(vecs[0])
    print(f"  embedded {len(texts)} chunks in {time.time()-t_embed:.1f}s, dim={dim}")

    payload = {
        "built_from": ["platform/facts", "council/axioms", "docs/", "evidence/"],
        "n_files": len({c[0] for c in chunks}),
        "n_chunks": len(chunks),
        "n_fact_chunks": n_facts,
        "dim": dim,
        "chunks": [{"source": s, "chunk": i, "text": t, "vec": v} for (s, i, t), v in zip(chunks, vecs)],
    }
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh)
    os.replace(tmp, OUT)
    sha = hashlib.sha256(open(OUT, "rb").read()).hexdigest()
    json.dump({
        "file": os.path.basename(OUT), "sha256": sha,        "n_chunks": len(chunks), "n_fact_chunks": n_facts, "n_embedded": len(vecs),
        "n_files": payload["n_files"], "dim": dim, "embed_model": "nomic-embed-text on :8593",
        "skipped_unembeddable": skipped[:20], "n_skipped": len(skipped),
        "corpus_included": not a.no_corpus, "max_docs": a.max_docs,
        "elapsed_s": round(time.time() - t0, 1),
        "note": "v1 (council_evidence_index.json) is untouched; evidence_index.rs prefers v2 when present",
    }, open(META, "w"), indent=1)
    print(f"  wrote {OUT} ({os.path.getsize(OUT)/1e6:.2f} MB) sha256={sha[:16]}…")
    return 0


if __name__ == "__main__":
    sys.exit(main())

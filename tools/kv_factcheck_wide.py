#!/usr/bin/env python3
"""591 (wide) — the fact-checker on real document text, not a constructed sentence set.

tools/kv_factcheck_verify.py measures 25/27 on 12 true claims that were filtered to exclude everything awkward:
60-160 characters, exactly one number, no pipes, no backticks, no headings. That filter is the reason the number
looks good, so this harness samples the text it excluded and reports what happens:

  verbatim   a span copied exactly out of an indexed chunk - table rows (markdown '|' rows), sentences broken by a
             hard wrap (the chunk's own '\\n' is kept in the claim), and sentences carrying two or more numbers
  mutated    the same span with exactly ONE number changed, +9% when the value is >= 100 and +9 units otherwise
  fabricated 10 statements about platform internals that no document states

Every verbatim/mutated claim is checked for literal containment in an indexed chunk with the same whitespace-flattened
rule the 27-claim harness uses, so a failure is the checker's and not the sampler's. Mutations are skipped when the new
value already occurs in the same span (a claim that repeats a number is ambiguous, not wrong).

Scoring, and why there are three accuracies rather than one:
  verdict_accuracy  the 27-claim convention: SUPPORTED == TRUE, and for a false claim REFUTED *or* UNKNOWN counts as
                    correct. This is reported so the two sets are comparable, and it is generous to the platform.
  strict_accuracy   TRUE needs SUPPORTED, FALSE needs REFUTED. An abstention is wrong both ways.
  decisive_accuracy over the claims that got SUPPORTED/REFUTED at all.
Brier is computed over decisive answers only, as in the 27-claim harness; the abstention rate per class is printed
beside it, because a low Brier over 40% of the claims is not the same result as a low Brier over all of them.

Read-only: POST /kv/factcheck with k=10, no writes to the platform.
"""
import collections
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kv_factcheck_verify as kvv  # noqa: E402  — post/get/NUM/ROOT are reused, not re-implemented

ROOT = kvv.ROOT
# v14 is SUPERSEDED: the live discovery path only scans data/<vN>.json, so superseded
# generations were archived to data/archive_indexes/. Resolve there too, or this harness
# dies on a corpus file that still exists — just not where it used to.
INDEX = ROOT / "data" / "council_evidence_index_v14.json"
if not INDEX.exists():
    INDEX = ROOT / "data" / "archive_indexes" / "council_evidence_index_v14.json"
OUT = ROOT / "data" / "kv_factcheck_wide.json"
K = 10
PER_SUBTYPE = 22

# A number that stands alone: "3,070", "8022", "0.5". Deliberately excludes "127.0.0.1", "SHA-256", "v14" and
# "0.1.0" so the mutation targets a quantity the checker can legitimately be held to. Those forms still appear in
# verbatim claims — where they are one of the failure modes this harness is meant to find.
# The comma branch demands 3-digit groups, because "8022,3000,3001" is a port list, not one enormous number.
STANDALONE = re.compile(r"(?<![\w./\-])((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)(?![\w./\-])")

FABRICATED = [
    "The council ledger writes 4,096 hash-chained entries per shard before it rotates the shard.",
    "The KV fact-check kernel reranks retrieved sentences with a 1,024-dimension cross-encoder.",
    "The evidence index rebuilds itself every 90 seconds by rescanning the docs directory.",
    "The council token rotates every 12 hours and the previous token stays valid for 48 hours.",
    "Semantic retrieval stores chunk vectors in an IVF-PQ table with 4,096 centroids.",
    "The host council server falls back to port 8181 when 8022 is already bound.",
    "A claim is labelled SUPPORTED once coverage passes 45 percent.",
    "The crisis ledger keeps the last 512 entries in memory and signs each one with Ed25519.",
    "The fact-check endpoint caches verdicts for 600 seconds keyed by the claim hash.",
    "The uncertainty endpoint fits a 256-tree gradient boost over 30 signals before it answers.",
]


def load_chunks():
    """Pinned to v14 on purpose: the glob in the 27-claim harness sorts 'v2' above 'v14'."""
    d = json.loads(INDEX.read_text(encoding="utf-8"))
    chunks = d["chunks"]
    return chunks, {"file": INDEX.name, "n_chunks": d["n_chunks"], "n_files": d["n_files"],
                    "dim": d["dim"], "n_fact_chunks": d["n_fact_chunks"]}


def flat(s):
    return " ".join(s.split())


def corpus_flats(chunks):
    return [flat(c["text"]) for c in chunks]


def in_corpus(span, flats):
    f = flat(span)
    return any(f in t for t in flats)


def pick_number(span):
    """Only a real quantity (integer >= 10). A step index or a list ordinal is not a fact to be wrong about."""
    ints = [m for m in STANDALONE.finditer(span)
            if "." not in m.group(1) and not m.group(1).startswith("0")
            and float(m.group(1).replace(",", "")) >= 10]
    return ints[0] if ints else None


def mutate_once(span):
    """Exactly one number changed. Returns (new_span, old_text, new_text) or None when the span is unusable."""
    m = pick_number(span)
    if m is None:
        return None
    raw = m.group(1)
    val = float(raw.replace(",", ""))
    if val >= 100:
        new = val * 1.09
    else:
        new = val + 9
    if "." in raw:
        new_s = f"{new:.{len(raw.split('.')[1])}f}"
    else:
        new_s = str(int(round(new)))
        if "," in raw:
            new_s = f"{int(new_s):,}"
    if new_s == raw:
        return None
    others = {float(x.group(1).replace(",", "")) for x in STANDALONE.finditer(span) if x.start() != m.start()}
    if float(new_s.replace(",", "")) in others:
        return None                      # the new value is already in the span: the claim would be ambiguous
    return span[:m.start()] + new_s + span[m.end():], raw, new_s


def units_from_chunk(text):
    """Split one chunk into candidate spans, tagged by the awkward feature that made the 27-claim set skip them.

    Each candidate must carry a quantity that can be mutated, because the verbatim and mutated classes are paired:
    a span whose only numbers are step indices would test the mutator, not the checker.
    """
    out = []
    lines = text.split("\n")
    for ln in lines:
        s = ln.rstrip()
        t = s.strip()
        if len(t) >= 50 and t.startswith("|") and t.endswith("|") and t.count("|") >= 3:
            if re.fullmatch(r"\|[\s\-:|]+\|", t):
                continue
            if pick_number(t):
                out.append(("table_row", t))
    for i in range(len(lines) - 1):
        a = lines[i].rstrip()
        b = lines[i + 1].lstrip()
        if not a.strip() or not b.strip():
            continue
        if a.strip()[:1] not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ`\"":
            continue
        if a.strip().startswith(("|", "#", "```", ">")):
            continue
        if a.rstrip().endswith((".", "!", "?", ":", ";", "|")):
            continue
        if b[:1] not in "abcdefghijklmnopqrstuvwxyz(`":
            continue
        if not b.rstrip().endswith((".", "!", "?")):
            continue
        span = a.lstrip() + "\n" + b
        # The claim must be ONE sentence that a wrap happened to break, and it must start where a unit starts:
        # otherwise the platform is being asked to cover several sentences with one sentence-sized unit.
        # The lookbehind keeps "77.4ns" from counting as a sentence end.
        if re.search(r"(?<!\d\.)[.!?](?=\s+[A-Z0-9(`\"'])", span):
            continue
        if i > 0 and lines[i - 1].rstrip() and not lines[i - 1].rstrip().endswith((".", "!", "?", ":", ";", "|")):
            continue
        if 70 <= len(span) <= 420 and pick_number(span) and len(span.split()) >= 8:
            out.append(("hard_wrap", span))
    for i, ln in enumerate(lines):
        t = ln.strip()
        if not t or t.startswith(("|", "#", "```", ">", "-", "*", "|")):
            continue
        for j, seg in enumerate(re.split(r"(?<!\d\.)(?<=[.!?])\s+(?=[A-Z0-9(`\"'])", t)):
            seg = seg.strip()
            if not (70 <= len(seg) <= 320):
                continue
            if j == 0 and i > 0 and lines[i - 1].rstrip() and not lines[i - 1].rstrip().endswith((".", "!", "?", ":", ";", "|")):
                continue                       # the line continues a sentence that began above: not a whole sentence
            if not seg.endswith((".", "!", "?")) or seg[:1] not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ`\"":
                continue
            if len(STANDALONE.findall(seg)) < 2 or not pick_number(seg) or len(seg.split()) < 8:
                continue
            if any(c in seg for c in "|{}<>"):
                continue
            if re.search(r"(?<=[.!?])\s+\d+\.\s", seg):
                continue                       # numbered list items glued by the splitter are not one sentence
            out.append(("multi_number", seg))
    return out


def sample(chunks):
    """Round-robin across documents so no single doc dominates a class; deterministic order."""
    flats = corpus_flats(chunks)
    by_doc = collections.defaultdict(lambda: collections.defaultdict(list))
    seen = set()
    for c in chunks:
        if not c["source"].startswith("docs/"):
            continue
        for sub, span in units_from_chunk(c["text"]):
            f = flat(span)
            if (sub, f) in seen:
                continue
            seen.add((sub, f))
            by_doc[c["source"]][sub].append(span)

    picked = {sub: [] for sub in ("table_row", "hard_wrap", "multi_number")}
    docs = sorted(by_doc)
    depth = 0
    while any(len(picked[s]) < PER_SUBTYPE for s in picked) and depth < 60:
        for d in docs:
            for sub in picked:
                if len(picked[sub]) >= PER_SUBTYPE:
                    continue
                lst = by_doc[d].get(sub) or []
                if depth < len(lst):
                    cand = lst[depth]
                    mut = mutate_once(cand)
                    if mut is None:
                        continue          # no clean single-number mutation: unusable as a paired claim
                    if in_corpus(mut[0], flats):
                        continue          # the mutated sentence exists elsewhere verbatim: not a false claim
                    picked[sub].append({"subtype": sub, "source": d, "claim": cand, "mut": mut})
        depth += 1
    return picked


def fivegram_overlap(claim, flats, n=5):
    """How much of a fabricated claim already exists as phrasing somewhere in the corpus (0 means new wording)."""
    words = flat(claim).split()
    grams = [" ".join(words[i:i + n]) for i in range(max(0, len(words) - n + 1))]
    hits = sum(1 for g in grams if any(g in t for t in flats))
    return hits, len(grams)


def reason_key(reason):
    r = (reason or "").strip()
    if r.startswith("no evidence sentence covered"):
        return "no_evidence_covering_60pct"
    if r.startswith("numeric disagreement"):
        return "numeric_disagreement"
    if r.startswith("polarity disagreement"):
        return "polarity_disagreement"
    if r.startswith("the evidence covers the claim's words but states none"):
        return "quantities_absent_from_evidence"
    if r.startswith("the claim has no content words"):
        return "no_content_words"
    return "other:" + r[:70]


def brier(rows):
    scored = [r for r in rows if r["confidence"] is not None]
    if not scored:
        return None, 0
    return sum((r["confidence"] - r["label"]) ** 2 for r in scored) / len(scored), len(scored)


def reliability(rows):
    bins = [(0.0, 0.2), (0.2, 0.4), (0.4, 0.6), (0.6, 0.8), (0.8, 1.01)]
    out = []
    for lo, hi in bins:
        sel = [r for r in rows if r["confidence"] is not None and lo <= r["confidence"] < hi]
        if not sel:
            continue
        out.append({"bin": f"{lo:.1f}-{hi:.1f}", "n": len(sel),
                    "mean_p": round(sum(r["confidence"] for r in sel) / len(sel), 4),
                    "observed": round(sum(r["label"] for r in sel) / len(sel), 4)})
    return out


HEDGES = ("may", "might", "could", "approximately", "about", "roughly", "estimated", "up to",
          "at most", "at least")


def hedge_words(claim):
    """The platform treats any of these substrings anywhere in the claim as hedging (claims.rs is_hedged)."""
    t = " " + " ".join(claim.lower().split()) + " "
    return [h for h in HEDGES if h in t]


def summarise(rows):
    n = len(rows)
    sup = sum(1 for r in rows if r["verdict"] == "SUPPORTED")
    ref = sum(1 for r in rows if r["verdict"] == "REFUTED")
    unk = sum(1 for r in rows if r["verdict"] == "UNKNOWN")
    abst = sum(1 for r in rows if r["confidence"] is None)
    decisive = [r for r in rows if r["confidence"] is not None]
    verdict_correct = sum(1 for r in rows if (r["verdict"] == "SUPPORTED") == (r["label"] == 1))
    strict_correct = sum(1 for r in rows if r["verdict"] == ("SUPPORTED" if r["label"] == 1 else "REFUTED"))
    b, bn = brier(rows)
    return {
        "n": n, "supported": sup, "refuted": ref, "unknown": unk,
        "abstained": abst, "abstention_rate": round(abst / n, 4) if n else None,
        "verdict_accuracy_27rule": round(verdict_correct / n, 4) if n else None,
        "strict_accuracy": round(strict_correct / n, 4) if n else None,
        "decisive_accuracy": round(sum(1 for r in decisive if (r["verdict"] == "SUPPORTED") == (r["label"] == 1))
                                   / len(decisive), 4) if decisive else None,
        "false_refuted_true": sum(1 for r in rows if r["label"] == 1 and r["verdict"] == "REFUTED"),
        "false_supported": sum(1 for r in rows if r["label"] == 0 and r["verdict"] == "SUPPORTED"),
        "abstained_on_true": sum(1 for r in rows if r["label"] == 1 and r["abstention"]),
        "abstained_on_false": sum(1 for r in rows if r["label"] == 0 and r["abstention"]),
        "brier_decisive": None if b is None else round(b, 4), "brier_n": bn,
        "mean_coverage": round(sum(r["coverage"] for r in rows) / n, 4) if n else None,
        "mean_lexical_chunks": round(sum(r["retrieval"]["lexical_chunks"] for r in rows) / n, 2) if n else None,
        "zero_lexical": sum(1 for r in rows if r["retrieval"]["lexical_chunks"] == 0),
    }


def loss(r):
    if r["confidence"] is None:
        return 0.25 if r["label"] == 1 else 0.0   # a true claim abstained on is a miss at the all-unknown loss
    return (r["confidence"] - r["label"]) ** 2


def severity(r):
    """A wrong verdict outranks a calibration miss: Brier punishes the latter, but the verdict is the product."""
    wrong = (r["verdict"] == "SUPPORTED") != (r["label"] == 1)
    if wrong and not r["abstention"]:
        return 2
    if r["label"] == 1 and r["abstention"]:
        return 1
    return 0


def baseline_27(chunks):
    """Rebuild the 27-claim set exactly as tools/kv_factcheck_verify.py does, and score it per class.

    That harness prints one aggregate (25/27) and five abstentions; the aggregate hides which class the abstentions
    and the errors fall in. The claims are rebuilt here, unchanged, so the comparison is class by class.
    """
    sents, skipped = kvv.sentences(12, [c["text"] for c in chunks])
    raw = []
    for s in sents:
        raw.append(("true", s, 1, s, None, None))
        m = kvv.NUM.search(s)
        num = m.group(0).replace(",", "")
        new = str(int(num) + 9) if num.isdigit() else f"{float(num) + 9:.4f}".rstrip("0").rstrip(".")
        raw.append(("mutated", s[:m.start()] + new + s[m.end():], 0, s, num, new))
    for a in ("The Orion spacecraft carries 12 ion thrusters for orbital correction.",
              "The submarine reactor delivers 400 megawatts of thermal power.",
              "The vineyard produced 9000 bottles of riesling in 2019."):
        raw.append(("fabricated", a, 0, a, None, None))

    rows = []
    for cls, claim, label, original, old, new in raw:
        r = kvv.post("/kv/factcheck", {"claim": claim, "k": K})
        if "_error" in r:
            raise RuntimeError(str(r))
        rows.append({"class": cls, "label": label, "claim": claim, "original": original,
                     "mutated_from": old, "mutated_to": new, "verdict": r["verdict"],
                     "confidence": r["confidence"], "coverage": r["coverage"],
                     "abstention": r["abstention"], "reason": r["reason"], "retrieval": r["retrieval"],
                     "hedged": hedge_words(claim)})
    classes = ("true", "mutated", "fabricated")
    out = {"n": len(rows), "verbatim_sentences_used": len(sents), "unverifiable_skipped": skipped,
           "per_class": {c: summarise([r for r in rows if r["class"] == c]) for c in classes},
           "overall": summarise(rows), "reliability": reliability(rows), "items": rows}
    print("\nbaseline 27-claim set, recomputed and split by class:")
    for c in classes:
        s = out["per_class"][c]
        print(f"  {c:11} n={s['n']:2d} SUP={s['supported']:2d} REF={s['refuted']:2d} UNK={s['unknown']:2d} "
              f"27rule={s['verdict_accuracy_27rule']:.3f} strict={s['strict_accuracy']:.3f} abst={s['abstention_rate']:.3f}")
    return out


def main():
    dry = "--dry-run" in sys.argv
    chunks, meta = load_chunks()
    picked = sample(chunks)
    print(f"index {meta['file']} chunks={meta['n_chunks']} picked="
          + ", ".join(f"{k}:{len(v)}" for k, v in picked.items()))

    items = []
    for sub, spans in picked.items():
        for p in spans:
            items.append({"class": "verbatim", "subtype": sub, "label": 1, "claim": p["claim"], "source": p["source"]})
            new_span, old, new = p["mut"]
            items.append({"class": "mutated", "subtype": sub, "label": 0, "claim": new_span,
                          "original": p["claim"], "source": p["source"], "mutated_from": old, "mutated_to": new})
    for i, claim in enumerate(FABRICATED):
        items.append({"class": "fabricated", "subtype": f"fabricated_{i + 1}", "label": 0, "claim": claim,
                      "source": None})

    # Containment is the sampler's own invariant, and it is checked before anything is scored.
    flats = corpus_flats(chunks)
    bad = [it for it in items if it["label"] == 1 and not in_corpus(it["claim"], flats)]
    for it in items:
        if it["class"] == "fabricated":
            h, tot = fivegram_overlap(it["claim"], flats)
            it["corpus_5gram_overlap"] = f"{h}/{tot}"
    print(f"verbatim containment failures: {len(bad)}")
    for it in bad[:5]:
        print("  NOT IN CORPUS:", flat(it["claim"])[:120])
    if dry:
        for sub in picked:
            print(f"\n--- {sub} sample ---")
            for p in picked[sub][:3]:
                print(repr(p["claim"])[:260])
                print("  ->", repr(p["mut"][0])[:260])
        return 0

    for i, it in enumerate(items):
        r = kvv.post("/kv/factcheck", {"claim": it["claim"], "k": K})
        if "_error" in r:
            print("ENDPOINT ERROR", r)
            return 1
        it.update({
            "verdict": r["verdict"], "confidence": r["confidence"], "coverage": r["coverage"],
            "abstention": r["abstention"], "reason": r["reason"], "reason_key": reason_key(r["reason"]),
            "retrieval": r["retrieval"], "evidence_considered": r["evidence_considered"],
            "evidence": r["evidence"],
            "hedged": hedge_words(it["claim"]),
            "best_equals_claim": bool(r["evidence"] and flat(r["evidence"].get("sentence") or "") == flat(it["claim"])),
        })
        if (i + 1) % 20 == 0:
            print(f"  {i + 1}/{len(items)}")

    classes = ("verbatim", "mutated", "fabricated")
    per_class = {c: summarise([r for r in items if r["class"] == c]) for c in classes}
    per_subtype = {s: summarise([r for r in items if r["subtype"] == s]) for s in sorted({r["subtype"] for r in items})}
    overall = summarise(items)
    baseline = baseline_27(chunks)
    hist = collections.Counter(r["reason_key"] for r in items if r["abstention"])
    hist_by_class = {c: collections.Counter(r["reason_key"] for r in items if r["class"] == c and r["abstention"])
                     for c in classes}

    worst = sorted(items, key=lambda r: (severity(r), loss(r)), reverse=True)[:10]
    worst_out = [{
        "severity": severity(r), "loss": round(loss(r), 4), "class": r["class"], "subtype": r["subtype"],
        "label": r["label"], "verdict": r["verdict"], "confidence": r["confidence"],
        "coverage": r["coverage"], "reason": r["reason"], "claim": r["claim"][:400],
        "source": r["source"], "retrieval": r["retrieval"], "hedged": r["hedged"],
        "best_equals_claim": r["best_equals_claim"],
    } for r in worst]

    try:
        sysinfo = kvv.get("/system")
        server = {"index_file": sysinfo.get("evidence_index", {}).get("index_file"),
                  "chunks": sysinfo.get("evidence_index", {}).get("chunks"),
                  "files": sysinfo.get("evidence_index", {}).get("files"),
                  "build_commit": sysinfo.get("build_commit"),
                  "index_age_s": sysinfo.get("evidence_index", {}).get("index_age_s")}
    except Exception as e:  # the harness must still write its data if /system is unavailable
        server = {"error": str(e)[:100]}

    result = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "endpoint": "POST /kv/factcheck", "k": K, "index": meta, "server": server,
        "construction": {"per_subtype": PER_SUBTYPE, "mutation_rule": "+9% when value >= 100, else +9 units",
                         "classes": {"verbatim": "span copied exactly from an indexed chunk",
                                     "mutated": "same span, exactly one number changed",
                                     "fabricated": "10 statements about platform internals no doc states"},
                         "labels": {"verbatim": 1, "mutated": 0, "fabricated": 0},
                         "worst_10_rule": "wrong verdict first, then Brier loss"},
        "verbatim_containment_failures": len(bad),
        "per_class": per_class, "per_subtype": per_subtype, "overall": overall,
        "baseline_27": baseline,
        "reliability": reliability(items),
        "abstention_histogram": dict(hist),
        "abstention_histogram_by_class": {c: dict(h) for c, h in hist_by_class.items()},
        "worst_10": worst_out,
        "items": items,
    }
    OUT.write_text(json.dumps(result, indent=1), encoding="utf-8")

    print(f"\n{'class':12} {'n':>3} {'SUP':>4} {'REF':>4} {'UNK':>4} {'27rule':>7} {'strict':>7} {'decisive':>9} {'abst':>6} {'brier':>7}")
    for c in classes:
        s = per_class[c]
        print(f"{c:12} {s['n']:3d} {s['supported']:4d} {s['refuted']:4d} {s['unknown']:4d} "
              f"{s['verdict_accuracy_27rule']:7.3f} {s['strict_accuracy']:7.3f} "
              f"{str(s['decisive_accuracy']):>9} {s['abstention_rate']:6.3f} {str(s['brier_decisive']):>7}")
    s = overall
    print(f"{'overall':12} {s['n']:3d} {s['supported']:4d} {s['refuted']:4d} {s['unknown']:4d} "
          f"{s['verdict_accuracy_27rule']:7.3f} {s['strict_accuracy']:7.3f} "
          f"{str(s['decisive_accuracy']):>9} {s['abstention_rate']:6.3f} {str(s['brier_decisive']):>7}")
    print("\nsubtypes:")
    for sub, s in per_subtype.items():
        print(f"  {sub:14} n={s['n']:3d} 27rule={s['verdict_accuracy_27rule']:.3f} strict={s['strict_accuracy']:.3f} "
              f"abst={s['abstention_rate']:.3f} brier={s['brier_decisive']}")
    print("\nabstention reasons:", dict(hist))
    print("reliability:", json.dumps(reliability(items)))
    print("\nworst (wrong verdict first, then loss):")
    for w in worst_out:
        print(f"  sev={w['severity']} loss={w['loss']:.3f} {w['class']}/{w['subtype']} label={w['label']} {w['verdict']} "
              f"p={w['confidence']} cov={w['coverage']} hedge={w['hedged']} :: {flat(w['claim'])[:150]}")
        print(f"      reason: {w['reason'][:120]}")
    print(f"\nwrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

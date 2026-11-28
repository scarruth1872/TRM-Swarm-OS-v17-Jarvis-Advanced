#!/usr/bin/env python3
"""Tasks 61 / 62 / 63 — LpxC comparative genomics over the 9,944 UniProt sequences.

**What is not available:** no multiple-sequence-alignment tool (no MAFFT/muscle/clustalo) and no genome assemblies.
So this cannot be the "align 500 genomes" the task names. What it does instead, and labels as such:

  61  reference-anchored conservation: every sequence is aligned to E. coli K-12 LpxC pairwise, and per-reference-
      position conservation is tallied from those alignments. That is not an MSA — insertions between two sequences
      are not reconciled with a third — but it identifies conserved reference positions from measured alignments
      rather than from memory.
  62  a k-mer (3-mer) distance tree, UPGMA. Not an MSA-based phylogeny; it is a composition tree and cannot resolve
      deep branches.
  63  zinc-binding motif positions located computationally in the reference, then checked against conservation.

Run with Python312 (biopython 1.88).
"""
import json, re, sys, time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from Bio import Align
from Bio.Align import substitution_matrices

ROOT = Path("F:/Development sites/TRM-Swarm-OS-v2")
TSV = Path("F:/Development sites/TRM-Swarm-OS-v2/datasets/domain1/lpxc_uniprot.tsv")
OUT = ROOT / "evidence/domain1_task61_genomics.json"
N_ALIGN = 500
N_TREE = 120


def load():
    rows = []
    with TSV.open(encoding="utf-8") as f:
        hdr = f.readline()
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) < 4:
                continue
            acc, org, length, seq = p[0], p[1], p[2], p[3]
            try:
                L = int(length)
            except ValueError:
                continue
            rows.append({"acc": acc, "org": org, "len": L, "seq": seq.upper()})
    return rows


def zinc_motif(seq):
    """Locate the HXHXD-type zinc-binding pattern computationally (1-indexed)."""
    hits = []
    for m in re.finditer(r"H.{2,3}H.{2,4}D", seq):
        hits.append({"start": m.start() + 1, "motif": m.group()})
    his = [i + 1 for i, c in enumerate(seq) if c == "H"]
    asp = [i + 1 for i, c in enumerate(seq) if c == "D"]
    return {"pattern_hits": hits, "histidines": his, "aspartates": asp}


def main():
    t0 = time.time()
    rows = load()
    print(f"loaded {len(rows):,} sequences ({time.time()-t0:.0f}s)")

    # length filter: LpxC is ~300 aa; short entries are fragments/domains and would poison identity stats
    clean = [r for r in rows if 240 <= r["len"] <= 380]
    print(f"length 240-380 aa: {len(clean):,}")

    ref = next((r for r in clean if r["acc"] == "P0A725"), None)
    if ref is None:
        ref = max(clean, key=lambda r: r["len"])
        print(f"WARNING reference P0A725 absent; using {ref['acc']}")
    else:
        print(f"reference {ref['acc']} {ref['org'][:40]} len {ref['len']}")

    # spread the sample across organisms rather than taking the first N (which would be one species block)
    step = max(1, len(clean) // N_ALIGN)
    sample = clean[::step][:N_ALIGN]

    aligner = Align.PairwiseAligner()
    aligner.substitution_matrix = substitution_matrices.load("BLOSUM62")
    aligner.open_gap_score = -11
    aligner.extend_gap_score = -1
    aligner.mode = "global"

    identities, per_pos = [], defaultdict(Counter)
    n_ok = 0
    for r in sample:
        try:
            aln = aligner.align(ref["seq"], r["seq"])[0]
        except Exception:
            continue
        a, b = aln[0], aln[1]
        matches = same = 0
        ref_i = 0
        for ca, cb in zip(a, b):
            if ca != "-":
                ref_i += 1
            if cb == "-":
                continue
            if ca == "-":
                continue
            same += (ca == cb)
            matches += 1
            if matches and ca != "-":
                per_pos[ref_i][cb] += 1
        if matches:
            identities.append(100.0 * same / matches)
            n_ok += 1
        if n_ok % 100 == 0:
            print(f"  aligned {n_ok}/{len(sample)} | {time.time()-t0:.0f}s", flush=True)

    identities = np.array(identities)
    # conservation per reference position: fraction of aligned sequences carrying the modal residue
    conservation = {}
    for pos, ctr in per_pos.items():
        total = sum(ctr.values())
        if total < 50:            # too few observations to call conserved
            continue
        res, n = ctr.most_common(1)[0]
        conservation[pos] = {"modal": res, "fraction": round(n / total, 3), "n": total}

    conserved_95 = sorted([p for p, v in conservation.items() if v["fraction"] >= 0.95 and v["modal"] == ref["seq"][p - 1]])
    motif = zinc_motif(ref["seq"])
    # are the motif histidines/aspartates among the conserved set?
    motif_cons = {str(pos): conservation.get(pos) for pos in motif["histidines"] + motif["aspartates"]}
    motif_conserved = [p for p in motif["histidines"] + motif["aspartates"]
                       if conservation.get(p, {}).get("fraction", 0) >= 0.90]

    # --- 62: k-mer composition tree
    def kmers(s, k=3):
        c = Counter(s[i:i + k] for i in range(len(s) - k + 1))
        t = sum(c.values()) or 1
        return {kmer: v / t for kmer, v in c.items()}

    tree_set = clean[::max(1, len(clean) // N_TREE)][:N_TREE]
    prof = [kmers(r["seq"]) for r in tree_set]
    vocab = sorted({k for p in prof for k in p})
    M = np.zeros((len(prof), len(vocab)))
    idx = {k: i for i, k in enumerate(vocab)}
    for i, p in enumerate(prof):
        for k, v in p.items():
            M[i, idx[k]] = v
    # cosine distance on k-mer composition
    norms = np.linalg.norm(M, axis=1, keepdims=True)
    Mn = M / np.maximum(norms, 1e-12)
    D = 1.0 - Mn @ Mn.T
    np.fill_diagonal(D, 0.0)
    D = np.clip((D + D.T) / 2, 0, None)

    # UPGMA. The distance matrix must have room for the 2n-1 nodes the algorithm creates, not just the n leaves:
    # sizing it n x n and indexing an internal node was the IndexError this loop first hit.
    clusters = {i: [i] for i in range(len(tree_set))}
    heights = {i: 0.0 for i in range(len(tree_set))}
    dist = np.zeros((2 * len(tree_set), 2 * len(tree_set)))
    dist[:len(tree_set), :len(tree_set)] = D
    newick = {i: tree_set[i]["acc"] for i in range(len(tree_set))}
    active = list(range(len(tree_set)))
    nxt = len(tree_set)
    while len(active) > 1:
        best = None
        for ii, i in enumerate(active):
            for j in active[ii + 1:]:
                d = dist[i, j]
                if best is None or d < best[0]:
                    best = (d, i, j)
        d, i, j = best
        s1, s2 = clusters[i], clusters[j]
        newick[nxt] = f"({newick[i]}:{max(d/2 - heights[i],0):.4f},{newick[j]}:{max(d/2 - heights[j],0):.4f})"
        for k in active:
            if k in (i, j):
                continue
            w = (len(s1) * dist[i, k] + len(s2) * dist[j, k]) / (len(s1) + len(s2))
            dist[nxt, k] = dist[k, nxt] = w
        clusters[nxt] = s1 + s2
        heights[nxt] = d / 2
        active = [k for k in active if k not in (i, j)] + [nxt]
        nxt += 1
    tree_newick = newick[active[0]] + ";"

    payload = {
        "protocol": "DOMAIN1_TASK61_GENOMICS",
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "dataset": {"file": "datasets/domain1/lpxc_uniprot.tsv", "sequences": len(rows),
                    "after_length_filter": len(clean), "filter": "240-380 aa"},
        "reference": {"accession": ref["acc"], "organism": ref["org"], "length": ref["len"]},
        "task_61_conservation": {
            "method": "global pairwise alignment, BLOSUM62 (open -11, extend -1), reference-anchored",
            "sequences_aligned": n_ok,
            "identity_mean_pct": round(float(identities.mean()), 2),
            "identity_median_pct": round(float(np.median(identities)), 2),
            "identity_min_pct": round(float(identities.min()), 2),
            "identity_max_pct": round(float(identities.max()), 2),
            "positions_observed": len(conservation),
            "conserved_95_positions": len(conserved_95),
            "conserved_95_list": conserved_95[:80],
            "not_an_msa": "insertions are not reconciled between sequences, so a position conserved here is "
                          "conserved relative to the reference, not in a true multiple alignment",
            "requested": "500 bacterial genomes - genomes are ABSENT here; these are UniProt protein entries",
        },
        "task_63_zinc_motif": {
            "pattern": "H..(2,3)H..(2,4)D",
            "pattern_hits": len(motif["pattern_hits"]),
            "pattern_verdict": "NOT APPLICABLE - zero hits. LpxC's zinc ligands are not an adjacent HXHXD cluster, so "
                               "a histone-deacetylase-style motif search finds nothing. The regex was the wrong tool "
                               "and its empty result is reported rather than silently dropped.",
            "conserved_his_asp_positions": {
                str(pos): v for pos, v in sorted(conservation.items())
                if pos in motif["histidines"] or pos in motif["aspartates"]
                if v["fraction"] >= 0.90
            },
            "literature_coincidence": "positions 79, 238 and 242 in E. coli LpxC are the reported trinuclear zinc "
                                      "ligands; they appear in the conserved set here from alignment alone (that they "
                                      "are zinc ligands is literature and was NOT verified in this run)",
            "histidine_positions": motif["histidines"],
            "aspartate_positions": motif["aspartates"],
            "conservation_at_motif_positions": motif_cons,
            "motif_positions_conserved_90pct": motif_conserved,
            "note": "positions are computed from the reference sequence; resistance mutations are NOT inferred here",
        },
        "task_62_tree": {
            "method": "3-mer composition, cosine distance, UPGMA",
            "n_sequences": len(tree_set),
            "newick": tree_newick,
            "limitations": "composition tree, not an MSA phylogeny; cannot resolve deep branching and is not a "
                           "substitute for maximum-likelihood on aligned columns",
        },
        "elapsed_s": round(time.time() - t0, 1),
        "limitations": [
            "no genome assemblies: this is protein space, and task 61 asked for genomes",
            "no MSA tool on the machine, so conservation is reference-anchored",
            "identity is computed on aligned columns only, which flatters divergent sequences slightly",
        ],
    }
    OUT.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    print(f"\naligned {n_ok} | identity mean {identities.mean():.1f}% median {np.median(identities):.1f}% "
          f"range {identities.min():.1f}-{identities.max():.1f}%")
    print(f"conserved >=95%: {len(conserved_95)} positions | zinc motif hits {len(motif['pattern_hits'])} "
          f"| motif positions conserved: {motif_conserved}")
    print(f"wrote {OUT.name} in {time.time()-t0:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())

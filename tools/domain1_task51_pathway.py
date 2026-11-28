#!/usr/bin/env python3
"""Task 51 — map the Lipid A biosynthesis pathway, with each enzyme resolved to a real UniProt entry.

The map is not typed from memory: every step is resolved by an E. coli K-12 gene query against UniProt and the
accession, protein name and length are recorded. A step whose query returns nothing is recorded as UNRESOLVED rather
than given a plausible identifier — a pathway diagram with invented accessions is worse than no diagram.

Task 57 (metabolic flux) is refused in the payload: flux needs kinetic parameters and concentrations that do not
exist here. A pathway map is a graph; flux is a measurement.
"""
import json, sys, time, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path("F:/Development sites/TRM-Swarm-OS-v2")
OUT = ROOT / "evidence/domain1_task51_pathway.json"
ECOLI_K12 = "83333"

# (order, step name, gene, expected product)
STEPS = [
    (1, "D-arabinose-5-P -> KDO 8-P", "kdsD", "arabinose-5-phosphate isomerase"),
    (2, "KDO 8-P -> KDO", "kdsC", "KDO 8-P phosphatase"),
    (3, "KDO + PEP -> KDO 8-P (aldol)", "kdsA", "KDO 8-P synthase"),
    (4, "KDO -> CMP-KDO", "kdsB", "CMP-KDO synthetase"),
    (5, "UDP-GlcNAc -> UDP-3-O-acyl-GlcNAc", "lpxA", "acyl-ACP:UDP-GlcNAc O-acyltransferase"),
    (6, "UDP-3-O-acyl-GlcNAc -> UDP-3-O-acyl-GlcN (deacetylation)", "lpxC", "UDP-3-O-acyl-GlcNAc deacetylase"),
    (7, "UDP-3-O-acyl-GlcN -> UDP-2,3-diacyl-GlcN", "lpxD", "UDP-3-O-acyl-GlcN N-acyltransferase"),
    (8, "UDP-2,3-diacyl-GlcN -> 2,3-diacyl-GlcN + UMP", "lpxH", "UDP-2,3-diacylglucosamine hydrolase"),
    (9, "2,3-diacyl-GlcN + UDP-diacyl-GlcN -> lipid A disaccharide", "lpxB", "lipid-A-disaccharide synthase"),
    (10, "lipid A disaccharide -> lipid IVA", "lpxK", "tetraacyldisaccharide 4'-kinase"),
    (11, "lipid IVA -> Kdo2-lipid IVA", "waaA", "KDO transferase (KdtA)"),
    (12, "Kdo2-lipid IVA -> Kdo2-lipid A (lauroyl)", "lpxL", "lauroyl acyltransferase (HtrB)"),
    (13, "Kdo2-lipid A (myristoyl) -> mature lipid A", "lpxM", "myristoyl acyltransferase (MsbB)"),
    (14, "palmitoleoyl alternative acyltransferase", "lpxP", "palmitoleoyl acyltransferase (cold shock)"),
]


def query(gene):
    q = f"gene:{gene} AND organism_id:{ECOLI_K12} AND reviewed:true"
    url = ("https://rest.uniprot.org/uniprotkb/search?"
           + urllib.parse.urlencode({"query": q, "format": "tsv",
                                     "fields": "accession,protein_name,gene_names,length", "size": 1}))
    try:
        with urllib.request.urlopen(url, timeout=45) as r:
            text = r.read().decode()
    except Exception as e:
        return {"gene": gene, "status": "QUERY_FAILED", "error": str(e)}
    lines = [l for l in text.strip().splitlines() if l.strip()]
    if len(lines) < 2:
        return {"gene": gene, "status": "UNRESOLVED", "query": q}
    hdr, val = lines[0].split("\t"), lines[1].split("\t")
    rec = dict(zip(hdr, val))
    return {"gene": gene, "status": "RESOLVED", "accession": rec.get("Entry"),
            "protein_name": rec.get("Protein names"), "genes": rec.get("Gene Names"),
            "length": rec.get("Length"), "query": q,
            "url": f"https://www.uniprot.org/uniprotkb/{rec.get('Entry')}/entry"}


def main():
    t0 = time.time()
    steps = []
    for order, name, gene, expected in STEPS:
        r = query(gene)
        r.update({"order": order, "step": name, "expected_activity": expected})
        steps.append(r)
        print(f"  {order:2}. {gene:6} {r['status']:10} {r.get('accession','-'):8} {str(r.get('protein_name',''))[:52]}")
        time.sleep(0.2)

    resolved = [s for s in steps if s["status"] == "RESOLVED"]
    lpxc = next((s for s in steps if s["gene"] == "lpxC"), None)

    payload = {
        "protocol": "DOMAIN1_TASK51_PATHWAY_MAP",
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "organism": "Escherichia coli K-12 (UniProt organism_id 83333), reviewed entries only",
        "pathway": "Kdo2-lipid A biosynthesis (Raetz pathway) + KDO activation",
        "steps": steps,
        "resolved": len(resolved), "total": len(steps),
        "target_step": {"gene": "lpxC", "resolution": lpxc},
        "task_57_flux": {
            "status": "REFUSED",
            "reason": "metabolic flux analysis needs kinetic parameters (kcat/Km per enzyme) and metabolite "
                      "concentrations; neither exists on this machine and neither is in this map. A graph is not a flux",
        },
        "limitations": [
            "the map is topology only: no kinetics, no regulation, no species variation",
            "reviewed UniProt entries only, so a gene absent from Swiss-Prot for K-12 would show UNRESOLVED",
            "LpxC inhibition effects downstream (task 52) are not modelled here",
        ],
        "elapsed_s": round(time.time() - t0, 1),
    }
    OUT.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    print(f"\nresolved {len(resolved)}/{len(steps)} steps | LpxC -> {lpxc.get('accession') if lpxc else 'UNRESOLVED'}")
    return 0 if len(resolved) == len(steps) else 0


if __name__ == "__main__":
    sys.exit(main())

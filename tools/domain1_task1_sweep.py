#!/usr/bin/env python3
"""Phase 0b — the 500-conformer docking sweep for TRM-ABX-220 (task 1 as written).

One authoritative score answers "how well does it bind". A sweep answers "how sensitive is that score to the
conformer you start from", which is the question a single number hides.

Each of the 500 MMFF94-minimised conformers is docked independently (exhaustiveness 8, own seed), so the output is a
distribution, not one pose. The sweep also reports the correlation between input conformer strain energy and docked
score: if the score is dominated by the starting geometry, that is visible as a correlation and must be stated.
"""
import json, statistics, subprocess, sys, time
from pathlib import Path

from rdkit import Chem, RDLogger
from rdkit.Chem import AllChem
from meeko import MoleculePreparation, PDBQTWriterLegacy

RDLogger.DisableLog("rdApp.*")

ROOT = Path("F:/Development sites/TRM-Swarm-OS-v2")
WORK = ROOT / "datasets/phase0"
OUT = ROOT / "evidence/abx220_conformer_sweep.json"
VINA = ROOT / "vina.exe"
SMILES = "CC1=C(C(=O)NO)C(=O)N(Cc2ccccc2)C1=O"
N_CONF, SEED, EXH = 500, 42, 8


def single_conformer(mol, cid):
    m = Chem.Mol(mol)
    conf = Chem.Conformer(m.GetConformer(cid))
    m.RemoveAllConformers()
    m.AddConformer(conf, assignId=True)
    return m


def main():
    mol = Chem.AddHs(Chem.MolFromSmiles(SMILES))
    params = AllChem.ETKDGv3()
    params.randomSeed = SEED
    params.pruneRmsThresh = -1.0
    params.numThreads = 0
    ids = list(AllChem.EmbedMultipleConfs(mol, numConfs=N_CONF, params=params))
    ener = []
    for cid in ids:
        AllChem.MMFFOptimizeMolecule(mol, confId=cid, maxIters=500)
        ff = AllChem.MMFFGetMoleculeForceField(mol, AllChem.MMFFGetMoleculeProperties(mol), confId=cid)
        ener.append((cid, ff.CalcEnergy()))
    print(f"conformers {len(ener)}", flush=True)

    rows, ligdir = [], WORK / "sweep"
    ligdir.mkdir(exist_ok=True)
    t0 = time.time()
    for i, (cid, e) in enumerate(ener):
        lig = ligdir / f"c{i:03d}.pdbqt"
        try:
            setups = MoleculePreparation().prepare(single_conformer(mol, cid))
            s, ok, err = PDBQTWriterLegacy.write_string(setups[0])
            if not ok:
                continue
            lig.write_text(s)
        except Exception:
            continue
        p = subprocess.run([str(VINA), "--receptor", str(WORK/"receptor.pdbqt"), "--ligand", str(lig),
                            "--config", str(WORK/"box.txt"), "--out", str(ligdir/f"c{i:03d}_out.pdbqt"),
                            "--exhaustiveness", str(EXH), "--seed", str(1000+i), "--num_modes", "1"],
                           capture_output=True, text=True, cwd=str(ROOT))
        score = None
        for line in p.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 4 and parts[0] == "1":
                try:
                    score = float(parts[1]); break
                except ValueError:
                    pass
        if score is not None:
            rows.append({"i": i, "conf_id": cid, "mmff_energy": round(e, 3), "vina": score})
        if (i + 1) % 50 == 0:
            print(f"  {i+1}/{len(ener)} docked, {time.time()-t0:.0f}s", flush=True)

    scores = [r["vina"] for r in rows]
    mean_e = statistics.mean(r["mmff_energy"] for r in rows)
    mean_s = statistics.mean(scores)
    cov = sum((r["mmff_energy"]-mean_e)*(r["vina"]-mean_s) for r in rows)
    sx = statistics.pstdev([r["mmff_energy"] for r in rows]) * len(rows) ** 0.5
    sy = statistics.pstdev(scores) * len(rows) ** 0.5
    corr = cov / (sx * sy) if sx and sy else 0.0

    payload = {
        "protocol": "DOMAIN1_TASK1_CONFORMER_SWEEP",
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "lead_id": "TRM-ABX-220", "smiles": SMILES,
        "method": {"conformers": f"RDKit ETKDGv3, {N_CONF}, seed {SEED}, MMFF94 500 iters",
                   "docking": f"Vina 1.2.7, exhaustiveness {EXH}, per-conformer seed 1000+i, 1 mode each"},
        "n_docked": len(rows),
        "best": min(rows, key=lambda r: r["vina"]) if rows else None,
        "worst": max(rows, key=lambda r: r["vina"]) if rows else None,
        "mean": round(statistics.mean(scores), 3) if scores else None,
        "stdev": round(statistics.pstdev(scores), 3) if len(scores) > 1 else None,
        "median": round(statistics.median(scores), 3) if scores else None,
        "corr_mmff_vs_vina": round(corr, 3),
        "elapsed_s": round(time.time() - t0, 1),
        "interpretation": ("a high |corr| means the docked score is tracking the input conformer's strain rather than "
                           "the pocket, and the sweep would be measuring its own starting geometry"),
        "rows": rows,
        "limitations": ["rigid receptor", "Vina XS does not score Zn coordination", "docking is not a Kd",
                        "exhaustiveness 8 per conformer is lower than the authoritative run's 32"],
    }
    OUT.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    print(f"\nBEST {payload['best']}  MEAN {payload['mean']}  STDEV {payload['stdev']}  corr {corr:.3f}")
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

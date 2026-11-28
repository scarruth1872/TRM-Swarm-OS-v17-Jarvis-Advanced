#!/usr/bin/env python3
"""Phase 0 — one authoritative docking run for TRM-ABX-220 against LpxC.

Every number this produces carries its provenance: SMILES, conformer count, minimiser, receptor sha256, box source,
seed, exhaustiveness. The point is to replace the three conflicting affinities in circulation with one measured run.

Run with Python312 (RDKit + Meeko live there):
    C:/Users/shawn/AppData/Local/Programs/Python/Python312/python.exe tools/domain1_phase0_dock.py
"""
import hashlib, json, subprocess, sys, time
from pathlib import Path

from rdkit import Chem, RDLogger
from rdkit.Chem import AllChem, rdMolDescriptors
from meeko import MoleculePreparation, PDBQTWriterLegacy

RDLogger.DisableLog("rdApp.*")

ROOT = Path("F:/Development sites/TRM-Swarm-OS-v2")
WORK = ROOT / "datasets" / "phase0"
OUT = ROOT / "evidence" / "abx220_dock_authoritative.json"
VINA = ROOT / "vina.exe"

SMILES = "CC1=C(C(=O)NO)C(=O)N(Cc2ccccc2)C1=O"   # TRM-ABX-220, recovered in 1823ac1
N_CONF = 500
SEED = 42
EXHAUSTIVENESS = 32


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    h.update(p.read_bytes())
    return h.hexdigest()


def make_ensemble(smiles: str, n: int, seed: int):
    mol = Chem.AddHs(Chem.MolFromSmiles(smiles))
    params = AllChem.ETKDGv3()
    params.randomSeed = seed
    params.pruneRmsThresh = -1.0          # keep every conformer: this is an ensemble, not a diversity set
    params.numThreads = 0
    ids = list(AllChem.EmbedMultipleConfs(mol, numConfs=n, params=params))
    if not ids:
        raise SystemExit("RDKit generated no conformers")
    energies = []
    for cid in ids:
        r = AllChem.MMFFOptimizeMolecule(mol, confId=cid, maxIters=500)
        props = AllChem.MMFFGetMoleculeProperties(mol)
        ff = AllChem.MMFFGetMoleculeForceField(mol, props, confId=cid)
        energies.append((cid, ff.CalcEnergy(), r))
    energies.sort(key=lambda x: x[1])
    return mol, energies


def single_conformer(mol, cid: int):
    """Meeko reads only the first conformer, so each one is extracted into its own molecule.
    Its warning ("RDKit molecule has multiple conformers. Considering only the first one.") is exactly the trap:
    without this, all 500 runs would silently dock conformer 0."""
    m = Chem.Mol(mol)
    conf = Chem.Conformer(m.GetConformer(cid))
    m.RemoveAllConformers()
    m.AddConformer(conf, assignId=True)
    return m


def write_conformer_pdbqt(mol, cid: int, path: Path) -> None:
    """Meeko 0.8: prepare() returns setups and PDBQTWriterLegacy.write_string(setup) takes the setup itself."""
    setups = MoleculePreparation().prepare(single_conformer(mol, cid))
    if not setups:
        raise SystemExit(f"meeko produced no setup for conformer {cid}")
    pdbqt_string, ok, err = PDBQTWriterLegacy.write_string(setups[0])
    if not ok:
        raise SystemExit(f"meeko failed on conformer {cid}: {err}")
    path.write_text(pdbqt_string)


def dock(ligand: Path, out_pdbqt: Path, log: Path, exhaustiveness: int, seed: int) -> dict:
    cmd = [str(VINA), "--receptor", str(WORK / "receptor.pdbqt"), "--ligand", str(ligand),
           "--config", str(WORK / "box.txt"), "--out", str(out_pdbqt),
           "--exhaustiveness", str(exhaustiveness), "--seed", str(seed), "--num_modes", "20"]
    t0 = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True, cwd=str(ROOT))
    dur = time.time() - t0
    log.write_text(p.stdout + "\n" + p.stderr)
    modes = []
    for line in p.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 4 and parts[0].isdigit():
            try:
                modes.append({"mode": int(parts[0]), "affinity_kcal": float(parts[1]),
                              "rmsd_lb": float(parts[2]), "rmsd_ub": float(parts[3])})
            except ValueError:
                continue
    return {"modes": modes, "seconds": round(dur, 2), "returncode": p.returncode}


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    print(f"building {N_CONF} ETKDGv3 conformers, MMFF94 minimised (seed {SEED})")
    t0 = time.time()
    mol, energies = make_ensemble(SMILES, N_CONF, SEED)
    build_s = round(time.time() - t0, 1)
    es = [e for _, e, _ in energies]
    converged = sum(1 for _, _, r in energies if r == 0)
    print(f"  confomers {len(es)} | energy min {min(es):.2f} max {max(es):.2f} kcal/mol | "
          f"converged {converged}/{len(es)} | {build_s}s")

    best_cid, best_e, _ = energies[0]
    lig = WORK / "abx220_lig.pdbqt"
    write_conformer_pdbqt(mol, best_cid, lig)
    print(f"  ligand PDBQT written from lowest-energy conformer {best_cid} ({best_e:.2f} kcal/mol)")

    print(f"docking: exhaustiveness {EXHAUSTIVENESS}, seed {SEED}")
    res = dock(lig, WORK / "abx220_authoritative_out.pdbqt", WORK / "vina_authoritative.log", EXHAUSTIVENESS, SEED)
    if res["returncode"] != 0 or not res["modes"]:
        raise SystemExit(f"vina failed rc={res['returncode']} — see {WORK/'vina_authoritative.log'}")
    best = res["modes"][0]
    print(f"  best affinity {best['affinity_kcal']} kcal/mol in {res['seconds']}s ({len(res['modes'])} modes)")

    payload = {
        "protocol": "DOMAIN1_PHASE0_AUTHORITATIVE_DOCK",
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "lead_id": "TRM-ABX-220",
        "smiles": SMILES,
        "formula": rdMolDescriptors.CalcMolFormula(Chem.MolFromSmiles(SMILES)),
        "target": {"pdb": "5U39", "protein": "Pseudomonas aeruginosa LpxC", "receptor_sha256": sha256(WORK/"receptor.pdbqt")},
        "box": json.loads((WORK/"box.json").read_text()),
        "method": {
            "conformer_generation": f"RDKit ETKDGv3, {N_CONF} confs, seed {SEED}, MMFF94 500 iters",
            "docking": f"AutoDock Vina 1.2.7, exhaustiveness {EXHAUSTIVENESS}, seed {SEED}, 20 modes",
            "ligand_pdbqt": "Meeko 0.8.0",
        },
        "ensemble": {"n": len(es), "energy_min": round(min(es), 3), "energy_max": round(max(es), 3),
                     "converged": converged, "build_seconds": build_s},
        "result": {"best_affinity_kcal": best["affinity_kcal"], "modes": res["modes"], "vina_seconds": res["seconds"]},
        "supersedes": [
            {"source": "TRM-ABX-220_benchmark_docked.pdbqt", "value_kcal": -7.971, "note": "older 9-model ensemble"},
            {"source": "trm_abx_220_recalibration.json", "value_kcal": -14.06,
             "note": "calibrated rescoring (vina_base -10.85 + desolvation/electrostatic terms); a different model, not this docking result"},
        ],
        "limitations": [
            "rigid receptor: no protein flexibility is sampled",
            "Vina XS scoring does not model Zn coordination explicitly; the Zn is present as a receptor atom but its "
            "electronic contribution to hydroxamate binding is not scored",
            "docking is not binding evidence: on this platform a docking result once differed from experiment by "
            "13.82 A RMSD and 17.42 kcal/mol (frame mismatch), which is why this file reports a score and not a Kd",
            "no Kd or Ki is claimed from this number",
        ],
    }
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    print(f"\nwrote {OUT.relative_to(ROOT)}")
    print(f"BEST {best['affinity_kcal']} kcal/mol")
    return 0


if __name__ == "__main__":
    sys.exit(main())

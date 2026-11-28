import csv, sys
import numpy as np
from pathlib import Path
from rdkit import Chem, RDLogger
from rdkit.Chem import Descriptors, Crippen, rdMolDescriptors, rdPartialCharges

RDLogger.DisableLog("rdApp.*")
D = Path("F:/Development sites/TRM-Swarm-OS-v2/datasets/domain1")
FEATURES = ["MolWt", "MolLogP", "TPSA", "NumHDonors", "NumHAcceptors", "NumRotatableBonds", "RingCount",
            "NumAromaticRings", "FractionCSP3", "HeavyAtomCount", "NumHeteroatoms", "NumValenceElectrons",
            "MaxPartialCharge", "MinPartialCharge"]


def desc(m):
    rdPartialCharges.ComputeGasteigerCharges(m)
    ch = []
    for a in m.GetAtoms():
        try:
            v = float(a.GetProp("_GasteigerCharge"))
            if np.isfinite(v):
                ch.append(v)
        except Exception:
            pass
    return {"MolWt": Descriptors.MolWt(m), "MolLogP": Crippen.MolLogP(m), "TPSA": rdMolDescriptors.CalcTPSA(m),
            "NumHDonors": rdMolDescriptors.CalcNumHBD(m), "NumHAcceptors": rdMolDescriptors.CalcNumHBA(m),
            "NumRotatableBonds": rdMolDescriptors.CalcNumRotatableBonds(m), "RingCount": rdMolDescriptors.CalcNumRings(m),
            "NumAromaticRings": rdMolDescriptors.CalcNumAromaticRings(m), "FractionCSP3": rdMolDescriptors.CalcFractionCSP3(m),
            "HeavyAtomCount": m.GetNumHeavyAtoms(), "NumHeteroatoms": rdMolDescriptors.CalcNumHeteroatoms(m),
            "NumValenceElectrons": Descriptors.NumValenceElectrons(m),
            "MaxPartialCharge": max(ch) if ch else 0.0, "MinPartialCharge": min(ch) if ch else 0.0}


rows = []
with (D / "lpxc_chembl_activities.csv").open(encoding="utf-8") as f:
    for r in csv.DictReader(f):
        if not r["smiles"] or not r["pchembl"]:
            continue
        try:
            rows.append((r["smiles"], float(r["pchembl"])))
        except ValueError:
            pass
X, y = [], []
for smi, pc in rows:
    m = Chem.MolFromSmiles(smi)
    if m is None:
        continue
    d = desc(m)
    X.append([d[k] for k in FEATURES]); y.append(pc)
X = np.array(X, float); y = np.array(y, float)
print("X shape", X.shape, "| y range", round(y.min(), 2), round(y.max(), 2), "mean", round(y.mean(), 2))
print("non-finite in X:", int(np.sum(~np.isfinite(X))))
for i, k in enumerate(FEATURES):
    col = X[:, i]
    if not np.all(np.isfinite(col)) or col.std() == 0:
        print(f"  BAD {k}: finite={np.all(np.isfinite(col))} std={col.std():.3g} "
              f"min={np.nanmin(col):.3g} max={np.nanmax(col):.3g}")
print("stds:", {k: round(float(np.nanstd(X[:, i])), 2) for i, k in enumerate(FEATURES)})
print("ranges:", {k: (round(float(np.nanmin(X[:, i])), 1), round(float(np.nanmax(X[:, i])), 1))
                  for i, k in enumerate(FEATURES)})

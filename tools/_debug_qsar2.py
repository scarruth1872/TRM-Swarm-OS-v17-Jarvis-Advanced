import csv
import numpy as np
from pathlib import Path
from rdkit import Chem, RDLogger
from rdkit.Chem import Descriptors, Crippen, rdMolDescriptors, rdPartialCharges

RDLogger.DisableLog("rdApp.*")
D = Path("F:/Development sites/TRM-Swarm-OS-v2/datasets/domain1")
F = ["MolWt", "MolLogP", "TPSA", "NumHDonors", "NumHAcceptors", "NumRotatableBonds", "RingCount",
     "NumAromaticRings", "FractionCSP3", "HeavyAtomCount", "NumHeteroatoms", "NumValenceElectrons",
     "MaxPartialCharge", "MinPartialCharge"]


def desc(m):
    rdPartialCharges.ComputeGasteigerCharges(m)
    ch = [float(a.GetProp("_GasteigerCharge")) for a in m.GetAtoms()
          if a.HasProp("_GasteigerCharge") and np.isfinite(float(a.GetProp("_GasteigerCharge")))]
    return [Descriptors.MolWt(m), Crippen.MolLogP(m), rdMolDescriptors.CalcTPSA(m), rdMolDescriptors.CalcNumHBD(m),
            rdMolDescriptors.CalcNumHBA(m), rdMolDescriptors.CalcNumRotatableBonds(m), rdMolDescriptors.CalcNumRings(m),
            rdMolDescriptors.CalcNumAromaticRings(m), rdMolDescriptors.CalcFractionCSP3(m), m.GetNumHeavyAtoms(),
            rdMolDescriptors.CalcNumHeteroatoms(m), Descriptors.NumValenceElectrons(m),
            max(ch) if ch else 0.0, min(ch) if ch else 0.0]


X, y = [], []
for r in csv.DictReader((D / "lpxc_chembl_activities.csv").open(encoding="utf-8")):
    if not r["smiles"] or not r["pchembl"]:
        continue
    m = Chem.MolFromSmiles(r["smiles"])
    if m is None:
        continue
    try:
        X.append(desc(m)); y.append(float(r["pchembl"]))
    except Exception:
        pass
X = np.array(X, float); y = np.array(y, float)
mu, sd = X.mean(0), X.std(0); sd[sd == 0] = 1
Xs = (X - mu) / sd
print("cond of Xs:", f"{np.linalg.cond(Xs):.3e}", "| cond A'A:", f"{np.linalg.cond(Xs.T@Xs):.3e}")

rng = np.random.default_rng(7)
idx = rng.permutation(len(y))
for lam in (1.0, 10.0, 100.0):
    preds = np.zeros_like(y)
    for k in range(5):
        te = idx[k::5]; tr = np.setdiff1d(idx, te)
        A = np.vstack([Xs[tr], np.sqrt(lam) * np.eye(Xs.shape[1])])
        b = np.concatenate([y[tr], np.zeros(Xs.shape[1])])
        w, *_ = np.linalg.lstsq(A, b, rcond=None)
        preds[te] = Xs[te] @ w
    ss_res = ((y - preds) ** 2).sum(); ss_tot = ((y - y.mean()) ** 2).sum()
    print(f"lam {lam:6.1f}  R2 {1-ss_res/ss_tot:8.3f}  pred[min {preds.min():7.2f} max {preds.max():7.2f}]  y[min {y.min():.2f} max {y.max():.2f}]")

# how much does one extreme y cost?
print("\ntarget distribution:", np.percentile(y, [1, 5, 25, 50, 75, 95, 99]).round(2))
# a mean-only baseline for reference
print("baseline RMSE (predict mean):", round(float(np.sqrt(((y - y.mean())**2).mean())), 3))

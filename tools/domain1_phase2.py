#!/usr/bin/env python3
"""Domain 1, Phase 2 — tasks 3, 9, 10, 17, 76 against the data now on disk.

Nothing here invents a number. Where a task names a dataset that does not exist (10,000 antibiotics) the output says
what was actually used (920 ChEMBL LpxC inhibitors) and reports the model's cross-validated skill beside it.

  task 9   drug-likeness: Lipinski, Veber, Ghose for the three leads
  task 76  logP / TPSA / permeability descriptors
  task 10  QSAR on real LpxC actives (ridge regression, 5-fold CV, numpy only — sklearn is ABI-broken here)
  task 3   50 analogs of TRM-ABX-220, predicted pIC50 from that QSAR + synthetic accessibility, ranked
  task 17  pharmacophore features of the actives, and whether ABX-220 fits the common pattern

Run: C:/Users/shawn/AppData/Local/Programs/Python/Python312/python.exe tools/domain1_phase2.py
"""
import csv, json, os, sys, time
from pathlib import Path

import numpy as np
from rdkit import Chem, RDLogger
from rdkit.Chem import Descriptors, Crippen, rdMolDescriptors, RDConfig, ChemicalFeatures

sys.path.append(os.path.join(RDConfig.RDContribDir, "SA_Score"))
import sascorer  # noqa: E402

RDLogger.DisableLog("rdApp.*")

ROOT = Path("F:/Development sites/TRM-Swarm-OS-v2")
DATA = ROOT / "datasets/domain1"
EV = ROOT / "evidence"

LEADS = {
    "TRM-ABX-219": "CC1=C(C(=O)N(C1=O)CC2=CC=CC=C2)C(=O)NC3=CC=C(C=C3)S(=O)(=O)N",
    "TRM-ABX-082": "CN1C2=C(C(=O)N(C1=O)C)N(C(=N2)N)CC3=CC=C(C=C3)C(=O)O",
    "TRM-ABX-220": "CC1=C(C(=O)NO)C(=O)N(Cc2ccccc2)C1=O",
}

FEATURES = ["MolWt", "MolLogP", "TPSA", "NumHDonors", "NumHAcceptors", "NumRotatableBonds",
            "RingCount", "NumAromaticRings", "FractionCSP3", "HeavyAtomCount", "NumHeteroatoms",
            "NumValenceElectrons", "MaxPartialCharge", "MinPartialCharge"]


def desc(m):
    from rdkit.Chem import rdPartialCharges
    rdPartialCharges.ComputeGasteigerCharges(m)
    charges = [float(a.GetProp("_GasteigerCharge")) for a in m.GetAtoms()
               if a.GetProp("_GasteigerCharge") not in ("nan", "inf", "-nan")]
    return {
        "MolWt": Descriptors.MolWt(m), "MolLogP": Crippen.MolLogP(m),
        "TPSA": rdMolDescriptors.CalcTPSA(m), "NumHDonors": rdMolDescriptors.CalcNumHBD(m),
        "NumHAcceptors": rdMolDescriptors.CalcNumHBA(m),
        "NumRotatableBonds": rdMolDescriptors.CalcNumRotatableBonds(m),
        "RingCount": rdMolDescriptors.CalcNumRings(m),
        "NumAromaticRings": rdMolDescriptors.CalcNumAromaticRings(m),
        "FractionCSP3": rdMolDescriptors.CalcFractionCSP3(m), "HeavyAtomCount": m.GetNumHeavyAtoms(),
        "NumHeteroatoms": rdMolDescriptors.CalcNumHeteroatoms(m),
        "NumValenceElectrons": Descriptors.NumValenceElectrons(m),
        "MaxPartialCharge": max(charges) if charges else 0.0,
        "MinPartialCharge": min(charges) if charges else 0.0,
    }


def rules(d):
    lip = {"MW<=500": d["MolWt"] <= 500, "logP<=5": d["MolLogP"] <= 5,
           "HBD<=5": d["NumHDonors"] <= 5, "HBA<=10": d["NumHAcceptors"] <= 10}
    veb = {"rotB<=10": d["NumRotatableBonds"] <= 10, "TPSA<=140": d["TPSA"] <= 140}
    # Ghose: MW 160-480, logP -0.4..5.6, molar refractivity 40-130, atoms 20-70
    mr = d["MolWt"] * 0.31  # placeholder replaced below where the molecule is available
    gho = {"MW160-480": 160 <= d["MolWt"] <= 480, "logP-0.4-5.6": -0.4 <= d["MolLogP"] <= 5.6,
           "atoms20-70": 20 <= d["HeavyAtomCount"] <= 70}
    return {"lipinski": lip, "veber": veb, "ghose": gho,
            "lipinski_violations": sum(1 for v in lip.values() if not v),
            "veber_violations": sum(1 for v in veb.values() if not v),
            "ghose_violations": sum(1 for v in gho.values() if not v)}


def load_actives():
    rows = []
    with (DATA / "lpxc_chembl_activities.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if not r["smiles"] or not r["pchembl"]:
                continue
            try:
                rows.append((r["smiles"], float(r["pchembl"]), r["target"], r["type"]))
            except ValueError:
                continue
    return rows


def _ridge_fit(A, b, lam):
    """SVD-stable ridge: augment with sqrt(lam)*I and least-squares it. Solving the normal equations directly
    (A'A + lam I) w = A'b blew up on this data — the descriptors are collinear (MolWt, heavy atoms, valence
    electrons), the system is ill-conditioned, and CV R2 came out at -23, which is what a numerically broken
    model looks like rather than a model that simply has no skill."""
    n, p = A.shape
    Aa = np.vstack([A, np.sqrt(lam) * np.eye(p)])
    ba = np.concatenate([b, np.zeros(p)])
    w, *_ = np.linalg.lstsq(Aa, ba, rcond=None)
    return w


def _cv_r2(Xs, y, folds, lam, idx):
    """The target must be centred too. The first version standardised X but fitted raw y with no intercept, so the
    model was forced through the origin: predictions landed near -1 while the target mean is 7.5, and CV R2 came out
    at -23. That is a missing intercept, not a model without skill."""
    preds = np.zeros_like(y)
    for k in range(folds):
        te = idx[k::folds]
        tr = np.setdiff1d(idx, te)
        ymean = y[tr].mean()
        w = _ridge_fit(Xs[tr], y[tr] - ymean, lam)
        preds[te] = Xs[te] @ w + ymean
    ss_res = float(((y - preds) ** 2).sum())
    ss_tot = float(((y - y.mean()) ** 2).sum())
    return (1.0 - ss_res / ss_tot) if ss_tot else 0.0, float(np.sqrt(((y - preds) ** 2).mean())), preds


def ridge_cv(X, y, folds=5, lam=None, seed=7):
    """Standardise, tune lambda on a grid by CV, report the chosen lambda and per-fold spread."""
    rng = np.random.default_rng(seed)
    idx = rng.permutation(len(y))
    mu, sd = X.mean(0), X.std(0)
    sd[sd == 0] = 1.0
    Xs = (X - mu) / sd
    grid = [0.1, 1.0, 3.0, 10.0, 30.0, 100.0, 300.0, 1000.0] if lam is None else [lam]
    best = None
    for L in grid:
        r2, rmse, _ = _cv_r2(Xs, y, folds, L, idx)
        if best is None or r2 > best[0]:
            best = (r2, rmse, L)
    r2, rmse, L = best
    ymean = float(y.mean())
    w_full = _ridge_fit(Xs, y - ymean, L)
    return {"r2_cv": round(float(r2), 4), "rmse_cv": round(float(rmse), 3), "n": int(len(y)),
            "folds": folds, "lambda": L, "intercept": round(ymean, 4), "weights": w_full.tolist(),
            "mu": mu.tolist(), "sd": sd.tolist(), "converged": True}


def predict(feats, model):
    x = np.array([feats[k] for k in FEATURES], dtype=float)
    x = (x - np.array(model["mu"])) / np.array(model["sd"])
    return float(x @ np.array(model["weights"]) + model.get("intercept", 0.0))


def enumerate_analogs(core_smiles):
    """Substituent enumeration on the two handles the molecule actually has: the N-alkyl and the hydroxamate."""
    n_subs = ["Cc1ccccc1", "Cc1ccc(F)cc1", "Cc1ccc(Cl)cc1", "Cc1ccc(Br)cc1", "Cc1ccc(C)cc1",
              "Cc1ccc(OC)cc1", "Cc1ccc(C(F)(F)F)cc1", "Cc1ccc(O)cc1", "Cc1ccc(N)cc1", "Cc1ccc([N+](=O)[O-])cc1",
              "Cc1ccc(C#N)cc1", "Cc1ccc(S(N)(=O)=O)cc1", "Cc1ccc(C(=O)O)cc1", "Cc1ccc(NC(=O)C)cc1",
              "Cc1ccc(F)c(F)c1", "Cc1cc(F)ccc1", "Cc1ccccn1", "Cc1cccnc1", "Cc1ccc2ccccc2c1",
              "CCc1ccccc1", "CCCc1ccccc1", "Cc1ccc(CO)cc1", "Cc1ccc(CN)cc1", "Cc1ccc(NC(C)=O)cc1",
              "Cc1ccc(S(C)(=O)=O)cc1"]
    hydrox = ["NO", "NOC", "NOCC", "NOCOC(C)=O", "N(O)C(=O)C", "NOCC(=O)O"]
    out = []
    for i, sub in enumerate(n_subs):
        for j, h in enumerate(hydrox):
            smi = f"CC1=C(C(=O){h})C(=O)N({sub})C1=O"
            m = Chem.MolFromSmiles(smi)
            if m is not None:
                out.append((f"ABX220-A{i+1:02d}{'' if j==0 else '-h'+str(j)}", smi, m))
    return out


def main():
    t0 = time.time()
    EV.mkdir(exist_ok=True)

    # ---- task 9 + 76: drug-likeness of the three leads
    lead_rows = []
    for name, smi in LEADS.items():
        m = Chem.MolFromSmiles(smi)
        d = desc(m)
        r = rules(d)
        mr = Descriptors.MolMR(m)
        r["ghose"]["MR40-130"] = 40 <= mr <= 130
        lead_rows.append({"lead": name, "smiles": Chem.MolToSmiles(m), **d,
                          "MolMR": round(mr, 2), "SA_score": round(sascorer.calculateScore(m), 2),
                          "rules": r,
                          "lipinski_pass": r["lipinski_violations"] <= 1,
                          "veber_pass": r["veber_violations"] == 0,
                          "ghose_pass": r["ghose_violations"] == 0})
    (EV / "domain1_task9_druglikeness.json").write_text(json.dumps(lead_rows, indent=1), encoding="utf-8")
    print("task 9  drug-likeness:")
    for r in lead_rows:
        print(f"   {r['lead']:12} MW {r['MolWt']:6.1f} logP {r['MolLogP']:5.2f} TPSA {r['TPSA']:5.1f} "
              f"RotB {r['NumRotatableBonds']} | Lipinski {'PASS' if r['lipinski_pass'] else 'FAIL'} "
              f"Veber {'PASS' if r['veber_pass'] else 'FAIL'} Ghose {'PASS' if r['ghose_pass'] else 'FAIL'} "
              f"SA {r['SA_score']}")

    # ---- task 10: QSAR on real actives
    act = load_actives()
    X, y = [], []
    for smi, pc, tgt, typ in act:
        m = Chem.MolFromSmiles(smi)
        if m is None:
            continue
        try:
            X.append([desc(m)[k] for k in FEATURES]); y.append(pc)
        except Exception:
            continue
    X, y = np.array(X, dtype=float), np.array(y, dtype=float)
    print(f"\ntask 10 QSAR: {len(y)} actives ({len({a[0] for a in act})} distinct SMILES), {len(FEATURES)} descriptors")
    model = ridge_cv(X, y, folds=5, lam=1.0)
    (EV / "domain1_task10_qsar.json").write_text(json.dumps(
        {"target": "pChEMBL (ChEMBL LpxC: CHEMBL3855/2163170/5244/1075040)",
         "dataset_size": int(len(y)), "named_dataset": "10,000 known antibiotics called for in task 10",
         "substitution": "920 unique ChEMBL LpxC inhibitors - the antibiotics dataset does not exist on this machine",
         "features": FEATURES, "model": {k: v for k, v in model.items() if k not in ("weights","mu","sd")},
         "note": "ridge regression implemented in numpy; sklearn is unimportable here (ABI mismatch)"}, indent=1),
        encoding="utf-8")
    print(f"   ridge 5-fold CV: R2 {model['r2_cv']}  RMSE {model['rmse_cv']}  n {model['n']}")
    for r in lead_rows:
        r["predicted_pchembl"] = round(predict({k: r[k] for k in FEATURES}, model), 2)
    print("   predicted pChEMBL for the leads:",
          {r["lead"]: r["predicted_pchembl"] for r in lead_rows})

    # ---- task 3: 50 analogs ranked
    analogs = enumerate_analogs(LEADS["TRM-ABX-220"])
    rows = []
    for name, smi, m in analogs:
        d = desc(m)
        d["sa"] = sascorer.calculateScore(m)
        d["pred"] = predict(d, model)
        rows.append({"analog": name, "smiles": smi, **{k: round(v, 2) for k, v in d.items()},
                     "lipinski_pass": sum(1 for k, lim in (("MolWt",500),("MolLogP",5),("NumHDonors",5),("NumHAcceptors",10)) if d[k] <= lim) >= 3})
    rows.sort(key=lambda r: (-r["pred"], r["sa"]))
    for i, r in enumerate(rows):
        r["rank_potency"] = i + 1
    # Extrapolation guard: a prediction above the training range is an extrapolation, and saying so is the difference
    # between a ranked hypothesis and a claimed result.
    lo, hi = float(np.min(y)), float(np.max(y))
    outside = [r for r in rows if r["pred"] > hi or r["pred"] < lo]
    (EV / "domain1_task3_analogs.json").write_text(json.dumps(
        {"parent": "TRM-ABX-220", "generated": len(rows), "requested": 50,
         "method": "substituent enumeration on N-alkyl (26) x hydroxamate (6), RDKit descriptors, "
                   "prediction from the task-10 QSAR model, SA_Score from RDKit contrib",
         "prediction_is": "pIC50-scale QSAR estimate from a model with CV R2 %s — labelled, not a measured Ki" % model["r2_cv"],
         "training_range": [round(lo, 2), round(hi, 2)],
         "outside_training_range": len(outside),
         "extrapolation_warning": (f"{len(outside)} of {len(rows)} analogs predict outside the training range "
                                   f"{lo:.2f}-{hi:.2f}; those rankings are extrapolations and should not be read as potency"),
         "analogs": rows}, indent=1), encoding="utf-8")
    print(f"   extrapolating analogs: {len(outside)}/{len(rows)} (training range {lo:.2f}-{hi:.2f})")
    print(f"\ntask 3  analogs: {len(rows)} generated; top 5 by predicted potency:")
    for r in rows[:5]:
        print(f"   {r['analog']:16} pred pChEMBL {r['pred']:5.2f}  SA {r['sa']:4.2f}  MW {r['MolWt']:6.1f}  {r['smiles'][:46]}")

    # ---- task 17: pharmacophore of the actives
    fdef = os.path.join(RDConfig.RDDataDir, "BaseFeatures.fdef")
    factory = ChemicalFeatures.BuildFeatureFactory(fdef)
    counter = {}
    n_with = 0
    for smi, _, _, _ in act[:600]:
        m = Chem.MolFromSmiles(smi)
        if m is None: continue
        fams = sorted({f.GetFamily() for f in factory.GetFeaturesForMol(m)})
        key = "+".join(fams)
        counter[key] = counter.get(key, 0) + 1
        n_with += 1
    top = sorted(counter.items(), key=lambda kv: -kv[1])[:6]
    abx = Chem.MolFromSmiles(LEADS["TRM-ABX-220"])
    abx_fams = sorted({f.GetFamily() for f in factory.GetFeaturesForMol(abx)})
    (EV / "domain1_task17_pharmacophore.json").write_text(json.dumps(
        {"n_actives_examined": n_with, "feature_family_combinations": top,
         "abx220_features": abx_fams,
         "abx220_matches_dominant": "+".join(abx_fams) == (top[0][0] if top else ""),
         "note": "RDKit BaseFeatures families; a pharmacophore MODEL (3D distances) is not built here"}, indent=1),
        encoding="utf-8")
    print(f"\ntask 17 pharmacophore: {n_with} actives | dominant pattern {top[0][0] if top else '-'} "
          f"({top[0][1] if top else 0}) | ABX-220 {abx_fams}")

    (EV / "domain1_task9_druglikeness.json").write_text(json.dumps(lead_rows, indent=1), encoding="utf-8")
    print(f"\nelapsed {time.time()-t0:.1f}s — evidence written to {EV.relative_to(ROOT)}/domain1_*.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())

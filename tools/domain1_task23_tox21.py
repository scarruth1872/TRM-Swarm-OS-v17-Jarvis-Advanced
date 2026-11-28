#!/usr/bin/env python3
"""Task 23 / 27 — Tox21 endpoint models, and where TRM-ABX-220 sits.

Task 23 asks for mitochondrial toxicity from Tox21 assay data: that is the SR-MMP endpoint and it is present.
Task 27 asks for genotoxicity via Ames and micronucleus models: **Ames is not in Tox21** and no Ames dataset exists on
this machine, so that half is refused. SR-p53 and SR-ATAD5 are the genotoxicity-relevant endpoints that ARE present,
and they are reported as proxies with that stated, not as Ames.

Metric: this is a binary classification task, so the reported skill is **AUC** from 5-fold CV, not R2 — a regression
R2 on a 0/1 target is not interpretable as discrimination.
"""
import gzip, csv, json, sys, time
from pathlib import Path

import numpy as np
from rdkit import Chem, RDLogger
from rdkit.Chem import Descriptors, Crippen, rdMolDescriptors, rdPartialCharges

RDLogger.DisableLog("rdApp.*")

ROOT = Path("F:/Development sites/TRM-Swarm-OS-v2")
TOX = Path("F:/Development sites/datasets/tox21/tox21.csv.gz")
CACHE = ROOT / "datasets/domain1/tox21_features.npz"
OUT = ROOT / "evidence/domain1_task23_tox21.json"

ENDPOINTS = ["NR-AR", "NR-AR-LBD", "NR-AhR", "NR-Aromatase", "NR-ER", "NR-ER-LBD", "NR-PPAR-gamma",
             "SR-ARE", "SR-ATAD5", "SR-HSE", "SR-MMP", "SR-p53"]
FEATURES = ["MolWt", "MolLogP", "TPSA", "NumHDonors", "NumHAcceptors", "NumRotatableBonds", "RingCount",
            "NumAromaticRings", "FractionCSP3", "HeavyAtomCount", "NumHeteroatoms", "NumValenceElectrons",
            "MaxPartialCharge", "MinPartialCharge"]

LEADS = {
    "TRM-ABX-220": "CC1=C(C(=O)NO)C(=O)N(Cc2ccccc2)C1=O",
    "TRM-ABX-219": "CC1=C(C(=O)N(C1=O)CC2=CC=CC=C2)C(=O)NC3=CC=C(C=C3)S(=O)(=O)N",
    "TRM-ABX-082": "CN1C2=C(C(=O)N(C1=O)C)N(C(=N2)N)CC3=CC=C(C=C3)C(=O)O",
}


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
    return [Descriptors.MolWt(m), Crippen.MolLogP(m), rdMolDescriptors.CalcTPSA(m), rdMolDescriptors.CalcNumHBD(m),
            rdMolDescriptors.CalcNumHBA(m), rdMolDescriptors.CalcNumRotatableBonds(m), rdMolDescriptors.CalcNumRings(m),
            rdMolDescriptors.CalcNumAromaticRings(m), rdMolDescriptors.CalcFractionCSP3(m), m.GetNumHeavyAtoms(),
            rdMolDescriptors.CalcNumHeteroatoms(m), Descriptors.NumValenceElectrons(m),
            max(ch) if ch else 0.0, min(ch) if ch else 0.0]


def load():
    if CACHE.exists():
        z = np.load(CACHE, allow_pickle=True)
        return z["X"], z["Y"], list(z["smiles"])
    smiles, Y = [], []
    with gzip.open(TOX, "rt") as f:
        for row in csv.DictReader(f):
            smi = row.get("smiles")
            if not smi:
                continue
            labels = []
            for e in ENDPOINTS:
                v = row.get(e, "")
                labels.append(np.nan if v in ("", None) else float(v))
            smiles.append(smi); Y.append(labels)
    X = np.full((len(smiles), len(FEATURES)), np.nan)
    keep = []
    for i, smi in enumerate(smiles):
        m = Chem.MolFromSmiles(smi)
        if m is None:
            continue
        try:
            X[i] = desc(m); keep.append(i)
        except Exception:
            continue
    X, Y = X[keep], np.array(Y)[keep]
    smiles = [smiles[i] for i in keep]
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(CACHE, X=X, Y=Y, smiles=np.array(smiles, dtype=object))
    return X, Y, smiles


def ridge_fit(A, b, lam):
    Aa = np.vstack([A, np.sqrt(lam) * np.eye(A.shape[1])])
    ba = np.concatenate([b, np.zeros(A.shape[1])])
    w, *_ = np.linalg.lstsq(Aa, ba, rcond=None)
    return w


def auc(y, s):
    """Mann-Whitney AUC. A classifier on a 0/1 target needs discrimination, not a regression R2."""
    pos, neg = s[y == 1], s[y == 0]
    if len(pos) == 0 or len(neg) == 0:
        return float("nan")
    order = np.argsort(np.concatenate([pos, neg]))
    ranks = np.empty(len(order), float)
    ranks[order] = np.arange(1, len(order) + 1)
    r_pos = ranks[:len(pos)].sum()
    return float((r_pos - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def cv_model(X, y, folds=5, lam=10.0, seed=11):
    rng = np.random.default_rng(seed)
    idx = rng.permutation(len(y))
    mu, sd = X.mean(0), X.std(0)
    sd[sd == 0] = 1.0
    Xs = (X - mu) / sd
    preds = np.zeros_like(y, dtype=float)
    for k in range(folds):
        te = idx[k::folds]
        tr = np.setdiff1d(idx, te)
        ym = y[tr].mean()
        w = ridge_fit(Xs[tr], y[tr] - ym, lam)
        preds[te] = Xs[te] @ w + ym
    w_full = ridge_fit(Xs, y - y.mean(), lam)
    return {"auc_cv": round(auc(y, preds), 4), "n": int(len(y)), "positives": int(y.sum()),
            "pos_rate": round(float(y.mean()), 4), "weights": w_full.tolist(),
            "mu": mu.tolist(), "sd": sd.tolist(), "intercept": float(y.mean())}


def predict(feats, model):
    x = (np.array(feats, float) - np.array(model["mu"])) / np.array(model["sd"])
    return float(x @ np.array(model["weights"]) + model["intercept"])


def main():
    t0 = time.time()
    X, Y, smiles = load()
    print(f"tox21: {X.shape[0]} molecules x {len(ENDPOINTS)} endpoints ({time.time()-t0:.0f}s to load)")

    lead_feats = {}
    for name, smi in LEADS.items():
        lead_feats[name] = desc(Chem.MolFromSmiles(smi))

    per_endpoint = {}
    for j, ep in enumerate(ENDPOINTS):
        col = Y[:, j]
        mask = ~np.isnan(col)
        if mask.sum() < 100 or col[mask].sum() < 20:
            per_endpoint[ep] = {"skipped": f"only {int(mask.sum())} labelled, {int(col[mask].sum())} positives"}
            continue
        model = cv_model(X[mask], col[mask])
        per_endpoint[ep] = {
            "auc_cv": model["auc_cv"], "n": model["n"], "positives": model["positives"],
            "pos_rate": model["pos_rate"],
            "predictions": {name: round(predict(f, model), 4) for name, f in lead_feats.items()},
        }
        print(f"  {ep:14} n {model['n']:5} pos {model['positives']:4} AUC {model['auc_cv']:.3f} | "
              f"ABX-220 {per_endpoint[ep]['predictions']['TRM-ABX-220']:+.3f}")

    payload = {
        "protocol": "DOMAIN1_TASK23_TOX21",
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "dataset": {"source": "datasets/tox21/tox21.csv.gz", "molecules": int(X.shape[0]),
                    "endpoints": len(ENDPOINTS)},
        "metric": "AUC from 5-fold CV (binary target: discrimination, not R2)",
        "features": FEATURES,
        "per_endpoint": per_endpoint,
        "task_23_mitochondrial": {
            "endpoint": "SR-MMP (mitochondrial membrane potential)",
            "available": "SR-MMP" in per_endpoint and "auc_cv" in per_endpoint.get("SR-MMP", {}),
            "abx220": per_endpoint.get("SR-MMP", {}).get("predictions", {}).get("TRM-ABX-220"),
        },
        "task_27_genotoxicity": {
            "ames": "ABSENT - no Ames dataset exists on this machine",
            "micronucleus": "ABSENT",
            "proxies_available": ["SR-p53", "SR-ATAD5"],
            "proxy_scores": {k: per_endpoint.get(k, {}).get("predictions", {}).get("TRM-ABX-220")
                             for k in ("SR-p53", "SR-ATAD5")},
            "refusal": "these are p53-pathway and DNA-damage-repair assay signals, NOT Ames or micronucleus results; "
                       "task 27 is not satisfied by them and is recorded as PARTIAL",
        },
        "elapsed_s": round(time.time() - t0, 1),
        "limitations": [
            "14 physicochemical descriptors: mechanism-blind, so an alerting substructure absent from these numbers "
            "cannot be predicted by the model",
            "AUC near 0.5 means the endpoint is not predicted at all and the number should be ignored",
            "Tox21 labels are assay calls from specific cell lines and concentrations, not human hazard",
        ],
    }
    OUT.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    aucs = {k: v["auc_cv"] for k, v in per_endpoint.items() if "auc_cv" in v}
    print(f"\nmedian AUC {np.median(list(aucs.values())):.3f} over {len(aucs)} endpoints | wrote {OUT.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

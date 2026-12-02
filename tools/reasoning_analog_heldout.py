#!/usr/bin/env python3
"""Held-out evaluation of task 574's analogical gate — read-only, no kernel change.

The shipped harness (tools/reasoning_analogical_verify.py) scores leave-one-out on all 406 LXPC
compounds with `min_cosine=0.95`, and 0.95 is the best point of a sweep over those SAME 406 folds.
That number (+0.23% RMSE gain vs zero-delta) cannot distinguish capability from threshold selection
on the scored data. This script measures the gate under a protocol where the threshold never sees the
compounds it is scored on.

Protocol
--------
* Split: Murcko-scaffold groups from the SMILES in evidence/chembl_lpxc_actives.json, assigned whole
  to folds (greedy balancing, no scaffold straddles a boundary). Scaffold split is preferred over a
  random split because the descriptors are 2-D physicochemical summaries; near-duplicate analogues
  share a scaffold, and a random split would let the same chemotype sit in train and test.
* Threshold: for each fold, sweep min_cosine over 0.00..0.99 on TRAIN compounds only (leave-one-out
  inside train), pick the argmax of train RMSE gain vs zero-delta. Ties (within 1e-9) go to the
  LOWEST threshold, pre-registered: the least restrictive gate that explains the train data.
* Score: held-out compounds only, case base restricted to train compounds (stats, retrieval and
  transformations all train-only). Gated (fold threshold) vs ungated (0.0) vs zero-delta.
* CI: stratified percentile bootstrap over held-out compounds, 2000 resamples, seed 20261203.
* Control: outcomes shuffled with the kernel's own xorshift64 LCG (seed 42) and the whole pipeline
  re-run, exactly parallel to random_outcome_control_gated in trm_uefi_kernel/src/analogical_reasoning.rs.

The prediction function is a line-for-line reimplementation of predict_gated() in
trm_uefi_kernel/src/analogical_reasoning.rs; `--validate` checks it against the kernel's published
full-set LOO numbers before any held-out number is trusted.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
DESC = ROOT / "data" / "suite_lpxc_descriptors.json"
ACTS = ROOT / "evidence" / "chembl_lpxc_actives.json"
OUT_JSON = ROOT / "data" / "eval_574_heldout.json"

GRID = np.round(np.arange(0.0, 1.0, 0.01), 2)
N_BOOT = 2000
BOOT_SEED = 20261203

# Numbers asserted by the kernel comment in host_council_server/src/reason_routes.rs:458-462.
EXPECTED = {0.0: 1.1984, 0.95: 1.0212, 0.99: 1.0282}


def load():
    desc = json.loads(DESC.read_text())
    recs = json.loads(ACTS.read_text())
    X = np.asarray(desc["X"], dtype=float)
    y = np.asarray(desc["y"], dtype=float)
    assert len(X) == len(y) == len(recs) == 406
    # index alignment is load-bearing: chembl_lpxc_actives.json carries the SMILES the split needs.
    for i, rec in enumerate(recs):
        v = rec.get("pchembl")
        if v is None and rec.get("value_nM") is not None:
            v = 9.0 - math.log10(float(rec["value_nM"]))
        if v is not None:
            assert abs(float(v) - y[i]) < 0.05, f"row {i} ({rec['chembl_id']}) is not aligned with y"
    return X, y, [r["chembl_id"] for r in recs], [r["smiles"] for r in recs]


def standardise(X, idx):
    """Stats from rows `idx` (population std, zero-variance -> 1.0) applied to ALL rows, so the
    returned matrix stays indexed by global row number."""
    A = X[idx]
    mean = A.mean(axis=0)
    std = A.std(axis=0)
    std = np.where(std > 0, std, 1.0)
    return (X - mean) / std


def predict_all(Z, y, base_idx, query_rows, theta):
    """predict_gated over `base_idx` for each row in `query_rows` (a set of global row indices).

    base_idx/query_rows are disjoint for held-out work. Returns arrays: pred, zero (neighbour
    outcome), cosine, scale, gated, clamped.
    """
    n = len(base_idx)
    out = {k: np.empty(len(query_rows)) for k in ("pred", "zero", "cosine", "scale", "gated", "clamped")}
    yb = y[base_idx]
    for j, q in enumerate(query_rows):
        zq = Z[q]
        # 1. nearest source, excluding the query itself when it is in the base (leave-one-out)
        d2 = ((Z[base_idx] - zq) ** 2).sum(axis=1)
        if q in base_idx:
            d2[base_idx == q] = np.inf
        s = int(np.argmin(d2))
        zs = Z[base_idx[s]]
        d_ac = zq - zs
        nac = float(np.sqrt(d_ac @ d_ac))
        zero = float(yb[s])
        if nac < 1e-12:  # exact match: no transformation to transfer
            out["pred"][j], out["zero"][j] = zero, zero
            out["cosine"][j], out["scale"][j] = 0.0, 0.0
            out["gated"][j] = 0.0
            out["clamped"][j] = 0.0
            continue
        # 2. best-aligned observed transformation A-B vs C-A (orientation matters: d_ba = a - b)
        D = zs - Z[base_idx]                       # (A - B) for every candidate
        nba = np.sqrt((D * D).sum(axis=1))
        ok = nba >= 1e-12
        cos = np.full(n, -1.0)
        cos[ok] = (D[ok] @ d_ac) / (nba[ok] * nac)
        cos[s] = -1.0                              # candidate == source is skipped by the kernel
        if q in base_idx:
            cos[base_idx == q] = -1.0              # and so is the excluded query
        pos = np.where(cos > 0.0)[0]
        if pos.size == 0:                           # no transformation points toward the query
            out["pred"][j], out["zero"][j] = zero, zero
            out["cosine"][j], out["scale"][j] = 0.0, 0.0
            out["gated"][j] = 1.0
            out["clamped"][j] = 0.0
            continue
        # most aligned; exact ties -> nearest pair (the kernel's tie-break)
        best_c = cos[pos].max()
        tied = pos[np.abs(cos[pos] - best_c) <= 1e-12]
        b = int(tied[np.argmin(nba[tied])])
        c = float(cos[b])
        out["cosine"][j], out["zero"][j] = c, zero
        if c < theta:                                # gate: fall back to the neighbour's outcome
            out["pred"][j] = zero
            out["scale"][j] = 0.0
            out["gated"][j] = 1.0
            out["clamped"][j] = 0.0
            continue
        raw = nac / float(nba[b])
        scale = 1.0 if raw > 1.0 else raw
        out["pred"][j] = zero + (yb[s] - yb[b]) * scale   # y_A + (y_A - y_B) * scale
        out["scale"][j] = scale
        out["gated"][j] = 0.0
        out["clamped"][j] = 1.0 if raw > 1.0 else 0.0
    return out


def rmse(e):
    return float(np.sqrt(np.mean(np.square(e))))


def loo_curve(X, y, idx, grid=GRID):
    """Leave-one-out inside `idx`; returns per-threshold RMSE and gain vs zero-delta."""
    Z = standardise(X, idx)
    r = predict_all(Z, y, idx, idx, 0.0)
    err = r["pred"] - y[idx]
    zero_err = r["zero"] - y[idx]
    cos = r["cosine"]
    # prediction at any theta, without recomputing the search
    transfer = r["pred"]
    fallback = r["zero"]
    rmse_zero = rmse(zero_err)
    rows = []
    for t in grid:
        p = np.where(cos < t, fallback, transfer)
        m = rmse(p - y[idx])
        rows.append({"theta": float(t), "rmse": m, "gain": (rmse_zero - m) / rmse_zero})
    return rmse_zero, rows, {"cos": cos, "transfer": transfer, "fallback": fallback}


def pick_theta(rows):
    best = max(r["gain"] for r in rows)
    cands = [r for r in rows if best - r["gain"] <= 1e-9]
    th = min(c["theta"] for c in cands)  # pre-registered tie-break: least restrictive gate
    near = [r["theta"] for r in rows if best - r["gain"] <= 1e-3]
    return th, best, (float(min(near)), float(max(near)))


def scaffold_folds(smiles, k=5):
    from rdkit import Chem
    from rdkit.Chem.Scaffolds import MurckoScaffold

    groups = {}
    for i, smi in enumerate(smiles):
        m = Chem.MolFromSmiles(smi)
        sc = MurckoScaffold.MurckoScaffoldSmiles(mol=m, includeChirality=False) if m else f"__bad_{i}"
        groups.setdefault(sc, []).append(i)
    order = sorted(groups.values(), key=len, reverse=True)
    folds = [[] for _ in range(k)]
    for g in order:
        tgt = min(range(k), key=lambda f: (len(folds[f]), f))  # balance size, stable
        folds[tgt].extend(g)
    return [sorted(f) for f in folds], len(groups)


def shuffled_y(y, seed):
    """The kernel's xorshift64 Fisher-Yates (random_outcome_control_gated)."""
    out = list(y)
    n = len(out)
    state = seed | 1
    mask = (1 << 64) - 1
    for i in range(n - 1, 0, -1):
        state ^= (state << 13) & mask
        state ^= state >> 7
        state ^= (state << 17) & mask
        state &= mask
        j = state % (i + 1)
        out[i], out[j] = out[j], out[i]
    return np.asarray(out, dtype=float)


def run_protocol(X, y, folds):
    """Threshold from train, score on held-out. Returns per-compound records + fold table."""
    recs = []
    table = []
    for f, test in enumerate(folds):
        train = np.array(sorted(set(range(len(y))) - set(test)))
        rmse_zero_tr, rows, _ = loo_curve(X, y, train)
        theta, gain_tr, flat = pick_theta(rows)
        Ztr = standardise(X, train)
        r = predict_all(Ztr, y, train, np.asarray(test), theta)
        r0 = predict_all(Ztr, y, train, np.asarray(test), 0.0)
        nz = r["zero"] - y[test]
        ng = r["pred"] - y[test]
        nu = r0["pred"] - y[test]
        table.append({
            "fold": f,
            "n_train": int(len(train)),
            "n_test": int(len(test)),
            "theta": theta,
            "train_gain_at_theta": gain_tr,
            "train_rmse_zero_delta": rmse_zero_tr,
            "train_gain_flat_band": flat,
            "test_rmse_zero_delta": rmse(nz),
            "test_rmse_ungated": rmse(nu),
            "test_rmse_gated": rmse(ng),
            "test_gain_ungated": float((rmse(nz) - rmse(nu)) / rmse(nz)),
            "test_gain_gated": float((rmse(nz) - rmse(ng)) / rmse(nz)),
            "test_gate_fraction": float(r["gated"].mean()),
        })
        for j, gi in enumerate(test):
            recs.append({
                "row": int(gi), "fold": f,
                "y": float(y[gi]),
                "zero": float(r["zero"][j]),
                "ungated": float(r0["pred"][j]),
                "gated": float(r["pred"][j]),
                "cosine": float(r["cosine"][j]),
                "used_gate": bool(r["gated"][j]),
            })
    return recs, table


def pooled(recs, folds):
    y = np.array([r["y"] for r in recs])
    z = np.array([r["zero"] for r in recs])
    u = np.array([r["ungated"] for r in recs])
    g = np.array([r["gated"] for r in recs])
    rz, ru, rg = rmse(z - y), rmse(u - y), rmse(g - y)

    def compare(p):
        """Paired comparison against zero-delta. A tie (identical fallback) scores 0.5, not 0 —
        otherwise a model whose honest answer is 'copy the neighbour' reads as 0% accurate."""
        wins = np.abs(p - y) < np.abs(z - y)
        ties = np.abs(p - y) == np.abs(z - y)
        return {
            "wins": int(wins.sum()), "ties": int(ties.sum()), "losses": int((~wins & ~ties).sum()),
            "accuracy_ties_half": float((wins.sum() + 0.5 * ties.sum()) / len(y)),
            "win_rate_non_tied": float(wins.sum() / max(int((~ties).sum()), 1)),
        }

    return {
        "n": len(y),
        "rmse_zero_delta": rz,
        "rmse_ungated": ru,
        "rmse_gated": rg,
        "gain_ungated": (rz - ru) / rz,
        "gain_gated": (rz - rg) / rz,
        "delta_gain_gated_minus_ungated": ((rz - rg) - (rz - ru)) / rz,
        "ungated_vs_zero_delta": compare(u),
        "gated_vs_zero_delta": compare(g),
        "delta_acc_pp_ties_half": 100.0 * (
            compare(g)["accuracy_ties_half"] - compare(u)["accuracy_ties_half"]),
        "gate_fraction": float(np.mean([r["used_gate"] for r in recs])),
    }


def bootstrap(recs, folds, n_boot=N_BOOT, seed=BOOT_SEED):
    rng = np.random.default_rng(seed)
    by_fold = {f: [r for r in recs if r["fold"] == f] for f in range(len(folds))}
    stats = {"gain_gated": [], "gain_ungated": [], "delta_gain": [], "delta_acc_pp": []}
    for _ in range(n_boot):
        samp = []
        for f, rs in by_fold.items():
            pick = rng.integers(0, len(rs), len(rs))
            samp.extend(rs[i] for i in pick)
        y = np.array([r["y"] for r in samp])
        z = np.array([r["zero"] for r in samp])
        u = np.array([r["ungated"] for r in samp])
        g = np.array([r["gated"] for r in samp])
        rz, ru, rg = rmse(z - y), rmse(u - y), rmse(g - y)
        stats["gain_gated"].append((rz - rg) / rz)
        stats["gain_ungated"].append((rz - ru) / rz)
        stats["delta_gain"].append(((rz - rg) - (rz - ru)) / rz)
        zp = np.abs(z - y)
        au = np.mean(np.where(np.abs(u - y) == zp, 0.5, np.abs(u - y) < zp))
        ag = np.mean(np.where(np.abs(g - y) == zp, 0.5, np.abs(g - y) < zp))
        stats["delta_acc_pp"].append((ag - au) * 100.0)
    out = {}
    for k, v in stats.items():
        v = np.asarray(v)
        out[k] = {
            "mean": float(v.mean()),
            "ci95": [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))],
            "includes_zero": bool(np.percentile(v, 2.5) <= 0.0 <= np.percentile(v, 97.5)),
        }
    return out


def validate(X, y):
    """Reproduce the kernel's published full-set leave-one-out numbers."""
    idx = np.arange(len(y))
    res = {}
    ok = True
    for th, exp in EXPECTED.items():
        r = predict_all(standardise(X, idx), y, idx, idx, th)
        m = rmse(r["pred"] - y)
        res[f"loo_rmse_at_{th:.2f}"] = {"measured": m, "kernel_comment": exp,
                                        "abs_diff": abs(m - exp), "agrees_4dp": abs(m - exp) < 5e-5}
        ok &= abs(m - exp) < 5e-5
    ctrl = shuffled_y(y, 42)
    rc = predict_all(standardise(X, idx), ctrl, idx, idx, 0.95)
    mz, mg = rmse(rc["zero"] - ctrl), rmse(rc["pred"] - ctrl)
    gain = (mz - mg) / mz
    res["control_seed42_at_0.95"] = {"rmse_gated": mg, "rmse_zero_delta": mz,
                                     "gain": gain, "kernel_comment_gain": -0.0217,
                                     "abs_diff_pp": abs(gain - (-0.0217)) * 100}
    ok &= abs(gain - (-0.0217)) < 5e-4
    return ok, res


def random_folds(n, k=5, seed=7):
    """Random k-fold, included only to quantify what scaffold grouping is protecting against."""
    rng = np.random.default_rng(seed)
    perm = rng.permutation(n)
    return [sorted(perm[i::k].tolist()) for i in range(k)]


def score_fixed(X, y, folds, theta):
    """Held-out scoring at one fixed threshold — the configuration the platform actually ships."""
    recs, table = [], []
    for f, test in enumerate(folds):
        train = np.array(sorted(set(range(len(y))) - set(test)))
        Ztr = standardise(X, train)
        r = predict_all(Ztr, y, train, np.asarray(test), theta)
        r0 = predict_all(Ztr, y, train, np.asarray(test), 0.0)
        nz = r["zero"] - y[test]
        ng = r["pred"] - y[test]
        table.append({"fold": f, "n_test": int(len(test)),
                      "test_rmse_zero_delta": rmse(nz), "test_rmse_gated": rmse(ng),
                      "test_gain_gated": float((rmse(nz) - rmse(ng)) / rmse(nz)),
                      "test_gate_fraction": float(r["gated"].mean())})
        for j, gi in enumerate(test):
            recs.append({"row": int(gi), "fold": f, "y": float(y[gi]), "zero": float(r["zero"][j]),
                         "ungated": float(r0["pred"][j]), "gated": float(r["pred"][j]),
                         "cosine": float(r["cosine"][j]), "used_gate": bool(r["gated"][j])})
    return recs, table


def summarise(recs, folds, table):
    p = pooled(recs, folds)
    ci = bootstrap(recs, folds)
    return p, ci


def run_split(X, y, folds):
    recs, table = run_protocol(X, y, folds)
    p, ci = summarise(recs, folds, table)
    return {"n_folds": len(folds), "fold_sizes": [len(f) for f in folds],
            "thetas": [t["theta"] for t in table],
            "gate_fraction": p["gate_fraction"],
            "pooled": p, "bootstrap": ci, "folds": table}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--validate", action="store_true", help="only reproduce kernel LOO numbers")
    ap.add_argument("--k", type=int, default=5, help="number of scaffold folds")
    ap.add_argument("--out", default=str(OUT_JSON), help="output JSON path")
    args = ap.parse_args()

    X, y, ids, smiles = load()
    ok, val = validate(X, y)
    print("validation against kernel comment (reason_routes.rs:458-462):")
    print(json.dumps(val, indent=2))
    if not ok:
        print("REIMPLEMENTATION DOES NOT MATCH THE KERNEL — stopping.", file=sys.stderr)
        return 2
    if args.validate:
        return 0

    folds, n_scaf = scaffold_folds(smiles, args.k)
    print(f"\nscaffold split: {n_scaf} Murcko scaffolds -> {len(folds)} folds, "
          f"sizes {[len(f) for f in folds]}")

    recs, table = run_protocol(X, y, folds)
    p, ci = summarise(recs, folds, table)

    # negative control: shuffle outcomes, same pipeline, kernel seed 42 + spread over 5 seeds
    ctrl_runs = {}
    for seed in (42, 1, 2, 3, 4):
        ys = shuffled_y(y, seed)
        cr, ct = run_protocol(X, ys, folds)
        cp, cci = summarise(cr, folds, ct)
        ctrl_runs[str(seed)] = {
            "gain_gated": cp["gain_gated"], "gain_ungated": cp["gain_ungated"],
            "delta_gain": cp["delta_gain_gated_minus_ungated"],
            "gate_fraction": cp["gate_fraction"],
            "thetas": [t["theta"] for t in ct],
            "gain_gated_ci95": cci["gain_gated"]["ci95"],
        }

    # secondary: random split, only to show what the grouped split is protecting against
    rfolds = random_folds(len(y), args.k)
    rrecs, rtable = run_protocol(X, y, rfolds)
    rp, rci = summarise(rrecs, rfolds, rtable)

    # what the platform ships: fixed 0.95, no per-fold selection, scored on held-out compounds
    srecs, stable = score_fixed(X, y, folds, 0.95)
    sp, sci = summarise(srecs, folds, stable)

    # split sensitivity: same protocol at 4 and 10 scaffold folds
    sens = {}
    for k in (4, 5, 10):
        if k == args.k:
            continue
        fk, _ = scaffold_folds(smiles, k)
        r = run_split(X, y, fk)
        sens[f"scaffold_k{k}"] = {kk: r[kk] for kk in
                                  ("n_folds", "fold_sizes", "thetas", "gate_fraction", "pooled", "bootstrap")}

    out = {
        "task": 574,
        "generated_by": "tools/reasoning_analog_heldout.py",
        "data": {
            "compounds": int(len(y)),
            "features": json.loads(DESC.read_text())["features"],
            "source_descriptors": "data/suite_lpxc_descriptors.json",
            "source_actives": "evidence/chembl_lpxc_actives.json",
        },
        "protocol": {
            "primary_split": "Murcko scaffold groups, whole groups assigned to folds, greedy size balancing",
            "n_folds": len(folds),
            "n_scaffolds": n_scaf,
            "fold_sizes": [len(f) for f in folds],
            "threshold_grid": [float(GRID[0]), float(GRID[-1]), 0.01],
            "selection": "argmax train leave-one-out RMSE gain vs zero-delta; ties (1e-9) -> lowest theta",
            "scoring": "held-out compounds, case base restricted to train folds",
            "degenerate_reference": "always copying the neighbour scores exactly 0.0 gain by construction; "
                                    "a gate that abstains approaches it without measuring any capability",
            "bootstrap": {"n": N_BOOT, "seed": BOOT_SEED, "stratified_by_fold": True},
            "control": "outcomes shuffled with kernel xorshift64 LCG, whole pipeline re-run",
        },
        "validation": val,
        "folds": table,
        "pooled_heldout": p,
        "bootstrap": ci,
        "control": ctrl_runs,
        "shipped_default_0.95_heldout": {
            "note": "the deployed threshold, scored on the same held-out folds with no selection",
            "folds": stable,
            "pooled": sp,
            "bootstrap": sci,
        },
        "random_split_reference": {
            "note": "leakage-prone: analogues sharing a scaffold sit in both train and test",
            "fold_sizes": [len(f) for f in rfolds],
            "thetas": [t["theta"] for t in rtable],
            "pooled": rp,
            "bootstrap": rci,
        },
        "split_sensitivity": sens,
        "verdict": {
            "gated_gain_ci_includes_zero": ci["gain_gated"]["includes_zero"],
            "delta_vs_ungated_ci_includes_zero": ci["delta_gain"]["includes_zero"],
            "gated_beats_zero_delta": ci["gain_gated"]["ci95"][0] > 0,
            "thresholds": [t["theta"] for t in table],
            "threshold_stable": len({t["theta"] for t in table}) == 1,
            "control_gated_gain_seed42": ctrl_runs["42"]["gain_gated"],
            "real_vs_control_gated_gap": p["gain_gated"] - ctrl_runs["42"]["gain_gated"],
            "gated_gain_pct": 100.0 * p["gain_gated"],
            "gated_gain_ci95_pct": [100.0 * v for v in ci["gain_gated"]["ci95"]],
            "ungated_gain_pct": 100.0 * p["gain_ungated"],
            "delta_vs_ungated_pct": 100.0 * p["delta_gain_gated_minus_ungated"],
            "delta_vs_ungated_ci95_pct": [100.0 * v for v in ci["delta_gain"]["ci95"]],
            "control_delta_vs_ungated_pct": 100.0 * ctrl_runs["42"]["delta_gain"],
            "cross_split_gated_gain_pct": {
                "k5_primary": 100.0 * p["gain_gated"],
                **{name: 100.0 * v["pooled"]["gain_gated"] for name, v in sens.items()},
            },
            "finding": "parity, not capability",
        },
    }
    Path(args.out).write_text(json.dumps(out, indent=2) + "\n")
    print(f"\nwrote {Path(args.out)}")
    print(json.dumps({"pooled": p, "bootstrap": ci, "thetas": [t["theta"] for t in table],
                      "control": ctrl_runs, "verdict": out["verdict"],
                      "random_split": {"pooled": rp, "thetas": [t["theta"] for t in rtable]}},
                     indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Task 2 / 49 — conformer dynamics of TRM-ABX-220.

Task 2 as written asks for 100 ns of the ligand in the LpxC active site. That needs a protein force field, explicit
solvent and GPU MD; none of those exist here (the in-tree kernel engine is Lennard-Jones only). Rather than report a
number for work that was not done, this script does the part that is real: **the ligand's own conformational
dynamics** in MMFF94, velocity Verlet with a Langevin thermostat, in vacuum.

What it measures, and why each one matters:
  * energy drift          — a symplectic integrator must not gain or lose energy; drift is the validity test
  * temperature control   — the thermostat must hold 300 K, or the trajectory is not at 300 K
  * RMSD from start       — does the molecule actually move, or is it sitting in a minimum
  * Rg and torsion states — the conformational space sampled

This is task 49 (conformational analysis) done for real, and it is explicitly NOT task 2 (no receptor, no solvent).
"""
import json, sys, time
import numpy as np
from pathlib import Path
from rdkit import Chem, RDLogger
from rdkit.Chem import AllChem
from rdkit.Geometry import Point3D

RDLogger.DisableLog("rdApp.*")

ROOT = Path("F:/Development sites/TRM-Swarm-OS-v2")
OUT = ROOT / "evidence/domain1_task2_ligand_md.json"
SMILES = "CC1=C(C(=O)NO)C(=O)N(Cc2ccccc2)C1=O"

KB = 0.0019872041          # kcal/mol/K
KCAL_PER_MOL_A_PER_AMU = 418.4   # a[A/ps^2] = F/m * 418.4


def build(smiles):
    mol = Chem.AddHs(Chem.MolFromSmiles(smiles))
    params = AllChem.ETKDGv3()
    params.randomSeed = 42
    AllChem.EmbedMolecule(mol, params)
    AllChem.MMFFOptimizeMolecule(mol, maxIters=2000)
    return mol


def make_ff(mol):
    props = AllChem.MMFFGetMoleculeProperties(mol)
    if props is None:
        raise SystemExit("MMFF has no parameters for this molecule")
    ff = AllChem.MMFFGetMoleculeForceField(mol, props, confId=0)
    ff.Initialize()
    return ff


def positions(mol):
    conf = mol.GetConformer()
    return np.array([[conf.GetAtomPosition(i).x, conf.GetAtomPosition(i).y, conf.GetAtomPosition(i).z]
                     for i in range(mol.GetNumAtoms())])


def set_positions(mol, x):
    conf = mol.GetConformer()
    for i in range(mol.GetNumAtoms()):
        conf.SetAtomPosition(i, Point3D(float(x[i, 0]), float(x[i, 1]), float(x[i, 2])))


def grad(mol):
    ff = make_ff(mol)                      # rebuilt each step: RDKit caches positions inside the force field
    g = np.array(ff.CalcGrad(), dtype=float).reshape(-1, 3)
    return g, ff.CalcEnergy()


def integrate(mol, steps, dt, temp, gamma, rng, x, v, g, collect_every=1000):
    """One integrator loop. gamma=0 is NVE (the honest test of the integrator); gamma>0 is the Langevin thermostat."""
    n = mol.GetNumAtoms()
    m = np.array([mol.GetAtomWithIdx(i).GetMass() for i in range(n)])[:, None]
    x0 = x.copy()
    c_damp = np.exp(-gamma * dt)
    noise = np.sqrt(KB * temp / m * (1.0 - c_damp ** 2)) if gamma > 0 else 0.0
    energies, temps, rmsds = [], [], []
    ts = []
    for step in range(steps):
        v += 0.5 * dt * (-g) / m * KCAL_PER_MOL_A_PER_AMU
        x += v * dt
        set_positions(mol, x)
        g, e = grad(mol)
        v += 0.5 * dt * (-g) / m * KCAL_PER_MOL_A_PER_AMU
        if gamma > 0:
            v = v * c_damp + noise * rng.standard_normal((n, 3))
        if step % collect_every == 0:
            ke = 0.5 * float((m * v ** 2).sum())
            temps.append(2.0 * ke / (3 * n * KB))
            energies.append(e + ke)
            ts.append(step * dt)
            rmsds.append(float(np.sqrt(((x - x0) ** 2).sum(1).mean())))
    return x, v, g, np.array(energies), np.array(temps), np.array(rmsds), np.array(ts)


def block_drift(t, e):
    """Drift over block means plus a fitted slope WITH its standard error.

    A slope on its own is not a verdict: with a 1-2 kcal fluctuation over a 10-100 ps run, |slope| can be large by
    chance. The drift is only declared real when it exceeds twice its own standard error, which is why the earlier
    "-0.32 kcal/ps" reading was not evidence of anything.
    """
    q = max(1, len(e) // 4)
    first, last = float(np.mean(e[:q])), float(np.mean(e[-q:]))
    slope = se = 0.0
    if len(t) > 2:
        a = np.vstack([t, np.ones_like(t)]).T
        coef, resid, _, _ = np.linalg.lstsq(a, e, rcond=None)
        slope = float(coef[0])
        dof = max(1, len(e) - 2)
        s2 = float(resid[0]) / dof if len(resid) else float(np.var(e - a @ coef) * len(e) / dof)
        se = float(np.sqrt(s2 / max(np.sum((t - t.mean()) ** 2), 1e-12)))
    return {
        "mean_first_quarter": round(first, 4),
        "mean_last_quarter": round(last, 4),
        "relative_drift_block_means": abs(last - first) / max(abs(first), 1e-9),
        "fluctuation_stdev": round(float(np.std(e)), 4),
        "slope_kcal_per_ps": round(slope, 5),
        "slope_stderr": round(se, 5),
        "drift_detectable": bool(abs(slope) > 2 * se) if se > 0 else False,
    }


def main(steps=100_000, dt=0.001, temp=300.0, gamma=1.0, seed=42, nve_steps=10_000):
    rng = np.random.default_rng(seed)
    mol = build(SMILES)
    n = mol.GetNumAtoms()
    m = np.array([mol.GetAtomWithIdx(i).GetMass() for i in range(n)])[:, None]

    x = positions(mol)
    g, e0 = grad(mol)
    v = rng.normal(0.0, np.sqrt(KB * temp / m), size=(n, 3))   # Maxwell-Boltzmann start
    x0 = x.copy()

    t0 = time.time()
    # Phase A - NVE. A thermostat exchanges energy by construction, so measuring "drift" on an NVT run would report
    # the thermostat, not the integrator. The integrator's validity test has to be done with gamma = 0.
    _, _, _, e_nve, _, _, t_nve = integrate(mol, nve_steps, dt, temp, 0.0, rng, x.copy(), v.copy(), g.copy())
    # Energy conservation must be measured on BLOCK MEANS, not on two instantaneous samples: the fastest X-H stretch
    # here has a ~14 fs period, so consecutive samples alias against the vibration and |E_last - E_first| reports
    # that beat rather than any drift. (The first version did exactly that and "found" 15-27% drift that reversed
    # sign as dt got smaller - the signature of a measurement artefact, not a bad integrator.)
    nve_stats = block_drift(t_nve, e_nve)
    drift_nve = nve_stats["relative_drift_block_means"]

    # Phase B - NVT production from the minimised structure, for sampling.
    x, v, g, e_series, temps, rmsds, t_series = integrate(mol, steps, dt, temp, gamma, rng, x, v, g)
    elapsed = time.time() - t0
    e_total = e_series

    half = len(e_total) // 2
    drift_rel = float(abs(e_total[-1] - e_total[half]) / max(abs(e_total[half]), 1e-9))

    payload = {
        "protocol": "DOMAIN1_TASK2_LIGAND_MD",
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "lead_id": "TRM-ABX-220", "smiles": SMILES,
        "engine": "MMFF94 potential (RDKit), velocity Verlet, Langevin thermostat",
        "parameters": {"atoms": n, "dt_ps": dt, "steps": steps, "simulated_ps": round(steps * dt, 3),
                       "temperature_K": temp, "friction_ps^-1": gamma, "seed": seed},
        "nve_test": {"steps": nve_steps, "simulated_ps": round(nve_steps * dt, 3), **nve_stats,
                     "note": "gamma = 0; block means and a fitted slope, not two instantaneous samples"},
        "nvt_run": {"energy_kcal": {"initial_total": round(float(e_total[0]), 3),
                                    "final_total": round(float(e_total[-1]), 3)},
                    "note": "a Langevin thermostat exchanges energy by design, so this change is not an error term"},
        "temperature_K": {"mean": round(float(np.mean(temps[len(temps)//2:])), 2),
                          "stdev": round(float(np.std(temps[len(temps)//2:])), 2)},
        "motion": {"rmsd_from_start_A": round(rmsds[-1], 3),
                   "rmsd_trajectory_max_A": round(max(rmsds), 3)},
        "verdict": "CONSERVING" if not nve_stats["drift_detectable"] else "DRIFTING",
        "verdict_rule": "CONSERVING when the fitted slope is within 2 standard errors of zero, i.e. no drift is "
                        "detectable against the thermal fluctuation; block drift is reported beside it",
        "elapsed_s": round(elapsed, 1),
        "is_task_2": False,
        "is_task_49": True,
        "limitations": [
            "vacuum: no solvent model, so conformations that expose polar groups are not penalised as they would be",
            "no receptor: this does not describe binding, the active site, or residence time",
            "task 2 asks for 100 ns in the LpxC site; that needs a protein force field, solvent and GPU MD, none of "
            "which exist on this machine - this run is the ligand-only half and is labelled as such",
            "single trajectory: no ensemble averaging over independent seeds",
        ],
    }
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    print(json.dumps({k: payload[k] for k in ("nve_test", "nvt_run", "temperature_K", "motion", "verdict", "elapsed_s")}, indent=1))
    return payload


if __name__ == "__main__":
    steps = int(sys.argv[1]) if len(sys.argv) > 1 else 100_000
    main(steps=steps)

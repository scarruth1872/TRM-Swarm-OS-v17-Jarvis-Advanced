"""Timestep convergence check for the ligand MD integrator (NVE, 10 ps each).

Velocity Verlet error should scale as dt^2. If drift falls roughly 4x when dt halves, the 20% figure at dt=1 fs was
discretisation and a smaller timestep fixes it. If it does not, the units or the force are wrong and the trajectory
means nothing.
"""
import json, sys
from pathlib import Path
import numpy as np
from rdkit import Chem, RDLogger
import importlib.util

RDLogger.DisableLog("rdApp.*")
ROOT = Path("F:/Development sites/TRM-Swarm-OS-v2")
spec = importlib.util.spec_from_file_location("mdmod", ROOT / "tools/domain1_task2_ligand_md.py")
md = importlib.util.module_from_spec(spec)
sys.argv = ["x", "0"]
spec.loader.exec_module.__self__ if False else None
import types
mdmod = types.ModuleType("mdmod")
mdmod.__dict__["__name__"] = "mdmod"
spec.loader.exec_module(mdmod)

mol = mdmod.build(mdmod.SMILES)
n = mol.GetNumAtoms()
m = np.array([mol.GetAtomWithIdx(i).GetMass() for i in range(n)])[:, None]
rng = np.random.default_rng(42)
x = mdmod.positions(mol)
g, e0 = mdmod.grad(mol)

rows = []
for dt in (0.001, 0.0005, 0.00025):
    v = np.random.default_rng(42).normal(0.0, np.sqrt(mdmod.KB * 300.0 / m), size=(n, 3))
    steps = int(10.0 / dt)          # always 10 ps
    _, _, _, es, _, _, ts = mdmod.integrate(mol, steps, dt, 300.0, 0.0, rng, x.copy(), v.copy(), g.copy(),
                                            collect_every=max(1, steps // 200))
    st = mdmod.block_drift(ts, es)
    rows.append({"dt_fs": dt * 1000, "steps": steps, "simulated_ps": round(steps * dt, 2),
                 "slope_kcal_per_ps": st["slope_kcal_per_ps"],
                 "relative_drift": round(st["relative_drift_block_means"], 6),
                 "fluctuation_stdev": st["fluctuation_stdev"]})
    print(rows[-1], flush=True)

base = abs(rows[0]["slope_kcal_per_ps"]) or 1e-9
for r in rows[1:]:
    r["slope_ratio_vs_1fs"] = round(abs(r["slope_kcal_per_ps"]) / base, 3)
    print(f"  dt {r['dt_fs']} fs -> slope ratio vs 1 fs: {r['slope_ratio_vs_1fs']} "
          f"(dt^2 predicts {round((r['dt_fs']/rows[0]['dt_fs'])**2, 3)})", flush=True)

out = ROOT / "evidence/domain1_task2_timestep_sweep.json"
out.write_text(json.dumps({"protocol": "DOMAIN1_MD_TIMESTEP_CONVERGENCE", "ensemble": "NVE (gamma=0)",
                           "expectation": "velocity Verlet drift scales as dt^2, so halving dt should improve ~4x",
                           "rows": rows}, indent=1), encoding="utf-8")
print("wrote", out.name)

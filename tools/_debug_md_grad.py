"""Is MMFF94's CalcGrad the derivative of CalcEnergy, as read through RDKit here?

If -F.d != dE/ds to first order, the integrator is being fed a non-conservative force and no timestep will fix the
drift. Also checks whether rebuilding the force field at identical coordinates returns an identical energy (a
stateful force field would explain heating).
"""
import numpy as np
from rdkit.Chem import AllChem
from pathlib import Path
import importlib.util, sys, types

ROOT = Path("F:/Development sites/TRM-Swarm-OS-v2")
spec = importlib.util.spec_from_file_location("mdmod", ROOT / "tools/domain1_task2_ligand_md.py")
mdmod = types.ModuleType("mdmod"); mdmod.__dict__["__name__"] = "mdmod"
spec.loader.exec_module(mdmod)

mol = mdmod.build(mdmod.SMILES)
props = AllChem.MMFFGetMoleculeProperties(mol)
print("atoms", mol.GetNumAtoms(), "| MMFF props ok:", props is not None)

# 1. determinism: same coordinates, new force field
e_a = AllChem.MMFFGetMoleculeForceField(mol, props, confId=0).CalcEnergy()
e_b = AllChem.MMFFGetMoleculeForceField(mol, props, confId=0).CalcEnergy()
print(f"rebuild determinism: {e_a:.6f} vs {e_b:.6f}  delta {abs(e_a-e_b):.2e}")

# 2. energy and gradient from the SAME force field instance
ff = AllChem.MMFFGetMoleculeForceField(mol, props, confId=0)
e_same = ff.CalcEnergy()
g_same = np.array(ff.CalcGrad()).reshape(-1, 3)
ff2 = AllChem.MMFFGetMoleculeForceField(mol, props, confId=0)
e_new = ff2.CalcEnergy()
g_new = np.array(ff2.CalcGrad()).reshape(-1, 3)
print(f"same-instance E {e_same:.6f} | new-instance E {e_new:.6f} | grad delta {np.abs(g_same-g_new).max():.2e}")

# 3. directional derivative test
rng = np.random.default_rng(0)
x0 = mdmod.positions(mol)
d = rng.normal(size=x0.shape); d /= np.linalg.norm(d)
g = -g_same  # force
analytic = float((g * d).sum())          # dE/ds along d
for h in (1e-3, 1e-4, 1e-5):
    mdmod.set_positions(mol, x0 + h * d)
    e_plus = AllChem.MMFFGetMoleculeForceField(mol, props, confId=0).CalcEnergy()
    mdmod.set_positions(mol, x0 - h * d)
    e_minus = AllChem.MMFFGetMoleculeForceField(mol, props, confId=0).CalcEnergy()
    numeric = (e_plus - e_minus) / (2 * h)
    mdmod.set_positions(mol, x0)
    ratio = numeric / analytic if analytic else float("nan")
    print(f"  h {h:.0e}: numeric dE/ds {numeric:10.4f}  from -F.d {analytic:10.4f}  ratio {ratio:.4f}")

print("\nVERDICT: a ratio of ~1 at small h means the force is conservative; anything else means the integrator is fed")
print("a gradient that does not belong to the energy, and heating is expected at every timestep.")

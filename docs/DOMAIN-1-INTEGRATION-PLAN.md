# Domain 1 (tasks 1-100) — integration and setup plan

Companion to `docs/DOMAIN-1-AUDIT-1-100.md`. That document says what exists; this one says what to do next, in the
order that keeps every number traceable.

**Standing rule for all of it:** a task is complete when an artifact carries its result *and* the artifact states
its method, its n, and its seed. Prose that says a sweep was run is not a sweep.

---

## Phase 0 — resolve the measurement base (blocking, everything downstream inherits it)

Three affinities are in circulation for TRM-ABX-220 against LpxC and they are not the same claim:

| source | number |
|---|---|
| `TRM-ABX-220_benchmark_docked.pdbqt` (9 models x 21 atoms, C13H12N2O4) | Vina **-7.971** |
| `trm_abx_220_recalibration.json` (3P3G) | vina_base **-10.85** -> calibrated **-14.06**, Kd **0.05 nM** |
| `TRM_ABX_Lead_Summary.md` | withheld |

**Do this first:** one authoritative run, recorded like a measurement.

1. Receptor: `5U39` (P. aeruginosa LpxC), the structure the 219 dossier validated against. Record its sha256.
2. Ligand: the SMILES above -> RDKit ETKDG, **500 conformers**, MMFF94 minimise, cluster, export PDBQT.
3. Dock with `vina.exe --exhaustiveness 32 --seed 42`, box defined on the catalytic zinc, box size recorded.
4. Publish `evidence/abx220_dock_authoritative.json`: scores for all 500, best pose, seed, exhaustiveness,
   receptor sha256, RDKit version, conformer count. **Nothing downstream may quote a different number.**
5. Annotate the -14.06 / 0.05 nM figures as a *different model* (calibrated rescoring), not as this docking result,
   or retire them.

Exit criterion: one number, one file, reproducible by re-running one command.

---

## Phase 1 — wire what already exists (no new science, ~1 day)

These artifacts are done and should be **queried, not rebuilt**:

| artifact | covers | action |
|---|---|---|
| `wet_lab_bridge_package.json` (SMILES x3, CLSI M07-A10 protocol) | 91, and identity for all leads | expose via endpoint; do not re-derive |
| `WET_LAB_OUTREACH_PACKAGE.md` (5 PIs, 3 CROs) | 100 | done; link from the report |
| `TRM-ABX-219_Preclinical_Validation_and_Synthesis.md` | 7, 8, 16 (219 only) | reuse for 219; **copy the method, not the numbers**, for 220 |
| `preclinical_safety_screening_leads.json` (MW, cLogP, TPSA, HBD/HBA, rotB, Cmax, hERG IC50, margin) | 4, 9, 21, 31, 76 | extend from 3 leads to 10 analogs |
| `eskape_spectrum_full.json` (6 organisms x 3 leads x Kd) | 19, 5 (partial), 15, 32 | relabel honestly: **6 organisms, not 1,000 strains** |
| `resistance_genes_covered` (17 markers) | 11, 20 | publish as a matrix, not a list |
| `preclinical_safety_screening_leads.json` tox21_roc_auc 0.874 | 23 | state the AUC's n and folds beside it |

Add a reader surface so these are numbers the platform can serve: `GET /domain1/leads`,
`/domain1/docking`, `/domain1/spectrum`, `/domain1/safety`. Each response carries its source file and sha256,
the same discipline as `/reading/*`.

---

## Phase 2 — build what this machine can actually do

Ordered by what unblocks the most tasks.

| # | tasks unblocked | what to build | feasibility |
|---|---|---|---|
| 1 | 3, 4, 10, 32 | RDKit analog enumeration around the hydroxamate (50 analogs), property block per analog, rank by potency proxy + synthetic accessibility (SA score is in RDKit contrib) | **high** — RDKit 2026.03.6 on Python312 |
| 2 | 13, 14, 17, 76 | rule-based permeability/biofilm/pharmacophore descriptors from RDKit (TPSA, logP, HBD, aromatic rings); pharmacophore = feature tuple from the 3 actives | **high** |
| 3 | 2, 49 | ligand-only MD: MMFF94 + velocity Verlet (300 K, 1-2 ns) to sample conformers; record energy drift as the validity check | **medium** — real, but *not* the 100 ns protein-ligand run task 2 names |
| 4 | 31, 34, 35, 38 | one/two-compartment PK from the Cmax + a stated Vd, protein binding from logP/charge rules, allometric scaling from a cited species set | **high** — the PK engine exists in `scientific_computing.rs` |
| 5 | 33 | compartmental (not full PBPK) distribution from logP/TPSA; label it as a surrogate | **medium** |
| 6 | 26, 27, 28 | FAERS (60 MB) disproportionality for the class, Tox21 endpoints for the analogs | **medium** — data present, analysis absent |
| 7 | 51, 53, 57 | pathway/PPI from a public KG subset; flux needs stoichiometry | **low-medium** |
| 8 | 81-90 | regulatory documents are writing, not computing: draft from the actual data above, cite FDA/EMA sources | **high** but not code |
| 9 | 93-99 | protocols: adapt the CLSI M07-A10 skeleton already in the package | **high** but not code |

**Task 2 as written is blocked, and the plan says so**: 100 ns of protein-ligand MD needs a force field, solvent,
and GPU MD — none of which exist here (the in-tree Verlet engine is Lennard-Jones only, CPU, no water model).
Either install OpenMM (local, no cloud) or restate task 2 as ligand conformational MD.

---

## Phase 3 — data acquisition (needs your approval; each is a public download)

| need | tasks | source | size |
|---|---|---|---|
| ResFinder / bacterial strain genomes | 5, 65 | CGE ResFinder DB + NCBI pathogen genomes | GBs |
| ChEMBL LpxC actives (full) | 10, 17, 46 | ChEMBL target page for LpxC | ~MB |
| LpxC protein sequences (500+ organisms) | 61-66, 68 | UniProt REST, `gene:lpxC` | ~10 MB |
| Patent corpus for LpxC inhibitors | 87, 88 | Google Patents / Espacenet export | MBs |

Nothing here needs the cloud beyond a normal download, and none of it should be fetched without you saying so.

---

## Do NOT redo these

| task | why |
|---|---|
| 91 CLSI protocol | `wet_lab_bridge_package.json` has it in full |
| 100 outreach package | `WET_LAB_OUTREACH_PACKAGE.md` has 5 PIs and 3 CROs |
| 7, 8, 16 for TRM-ABX-219 | the 219 dossier is a complete, dated artifact |
| 19 spectrum | `eskape_spectrum_full.json` is measured per organism (relabel scope, don't rebuild) |
| 9 Lipinski/Veber inputs | computed; only Ghose and the comparison table are missing |

---

## Setup checklist

1. **Interpreters**: RDKit is on **Python312** (`C:/Users/shawn/AppData/Local/Programs/Python/Python312/python.exe`);
   the platform tools use Python311. Domain-1 chemistry scripts must pin 312 and say so.
2. **Docking binary**: `F:/Development sites/TRM-Swarm-OS-v2/vina.exe` (AutoDock Vina 1.2.7). Record the version in
   every result.
3. **Data roots**: `F:/Development sites/datasets/{pdbbind,pdbbind_labels,bindingdb,faers,tox21,ncbi_amr,eskape}`.
4. **Ledger schema** for every new result: `protocol, timestamp, lead_id, method, n, seed, inputs{path,sha256},
   results[], limitations[]`. A result without `limitations` is incomplete.
5. **Guard**: one endpoint `GET /domain1/audit` that re-reads the ledgers and fails if any published number lacks a
   method or an sha256 — the same pattern as `rebuild_module_registry.py --check`.
6. **Board**: one kanban card per phase above, each with its exit criterion, so progress is measurable rather than
   narrated.

---

## What this plan refuses

- It does **not** relabel the 6-organism ESKAPE spectrum as a 1,000-strain susceptibility matrix. Task 5 needs
  ResFinder, which is not here.
- It does **not** claim 100 ns of MD from a ligand-only run.
- It does **not** publish a QSAR model trained on 10,000 antibiotics, because no such dataset exists on this machine.
- It does **not** pick the friendliest of the three affinities. Phase 0 replaces all three with one measured run.


---

## Status (2026-11-28)

- **Phase 0 — COMPLETE.** One authoritative run, `evidence/abx220_dock_authoritative.json`, best **−8.086 kcal/mol**,
  with receptor sha256, box provenance, 500-conformer ensemble and seed. The −14.06 figure is relabelled as a
  different (calibrated) model.
- **Phase 3 — 3 of 4 downloads DONE**, recorded with sha256 in `evidence/domain1_downloads.json`: ResFinder DB
  (7.3 MB), 9,944 UniProt LpxC sequences, 1,182 ChEMBL activities / 920 unique inhibitors. Patents deferred with the
  reason stated.
- **Phase 2 — started**: tasks 3, 9, 10, 17, 76 now have artifacts (`evidence/domain1_task{3,9,10,17}*.json`).
- **Phase 1 — COMPLETE.** Nine endpoints served by the microkernel itself
  (`trm_uefi_kernel/host_council_server/src/domain1_routes.rs`), verified **20/20** by
  `tools/domain1_endpoints_verify.py` against independent reads of the artifacts on disk:
  `GET /domain1/{suite,leads,docking,qsar,analogs,pharmacophore,spectrum,safety,audit}`.
  Every response carries its source file and sha256; `?limit=` is honoured and capped at 150.
  `/domain1/audit` is the guard — 7 artifacts, each re-checked for the fields that make its number interpretable,
  and a damaged copy drives it to FAIL/500 (the negative control is in the verifier, so the guard cannot pass vacuously).

- **Phase 2, second pass — COMPLETE for the items it named**: task 49 done (100 ps ligand MD, validated), task 2
  refused as written and recorded as partial, task 23 done (SR-MMP AUC 0.843), task 27 partial with Ames refused,
  task 31 done on stated assumptions, task 34 heuristic, task 35 refused, task 38 arithmetic. Endpoints
  `/domain1/{md,tox,pk}` live; surface at 12 endpoints, 28/28 verified.

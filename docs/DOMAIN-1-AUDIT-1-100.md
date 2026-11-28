# Domain 1 (tasks 1-100) — audit against what exists

Date 2026-11-28. Every row below was checked against a file, a ledger or a script in this tree. A task is **DONE**
only if an artifact containing its result exists; **PARTIAL** if part of the result exists; **DONE-219** if it was
done for a sibling lead but not for TRM-ABX-220; **BLOCKED** if the data it needs is not on this machine; **TODO**
if it is feasible here and simply has not been done.

Counts: **2 DONE, 3 done-for-219-only, 17 PARTIAL, 13 BLOCKED, 65 TODO.**

## Two findings that change how this list is read

**1. TRM-ABX-220 is a real, defined molecule — the older "no SMILES" finding is superseded.**
`wet_lab_bridge_package.json` carries `CC1=C(C(=O)NO)C(=O)N(Cc2ccccc2)C1=O` (recovered in `1823ac1`). The docked
ensemble `TRM-ABX-220_benchmark_docked.pdbqt` is **9 models x 21 atoms**, and each model decomposes to
**13 C, 2 N, 4 O, 2 polar H** — exactly `C13H12N2O4`, MW 260.25, cLogP 0.38, TPSA 86.7. Structure and pose agree.

**2. Its affinity numbers do not.** Three values are in circulation for the same molecule against LpxC:

| source | value |
|---|---|
| `TRM-ABX-220_benchmark_docked.pdbqt` | Vina **-7.971** kcal/mol |
| `trm_abx_220_recalibration.json` | vina_base **-10.85**, calibrated **-14.06**, Kd **0.05 nM** (3P3G) |
| `TRM_ABX_Lead_Summary.md` | withheld — no published figure |

A recalibration that adds -3.2 kcal/mol of correction terms and reports a 0.05 nM Kd is a different claim from a
-7.971 kcal/mol docking score. Until one run is designated authoritative, every downstream number (tasks 1, 3, 4,
10, 32) inherits the ambiguity.

## Matrix

| # | task | status | evidence / why |
|---|---|---|---|
| 1 | Optimize ABX-220 binding, 500-conformer docking sweep | **PARTIAL** | 9-pose Vina ensemble (-7.971 kcal/mol) exists; NOT a 500-conformer sweep, and three affinities disagree (pose -7.971, recalibration vina_base -10.85 -> calibrated -14.06, Kd 0.05 nM). One authoritative run is missing. |
| 2 | 100 ns MD of ABX-220 in LpxC | **BLOCKED** | No MD engine before G256; `scientific_computing.rs` now has LJ + velocity Verlet (validated), but there is no LpxC force field, topology, solvent model or GPU MD. 100 ns is not reachable on this engine. |
| 3 | 50 analogs with predicted Ki, ranked | **TODO** | Feasible now: RDKit 2026.03.6 (Python312) and the SMILES both exist. Not started. |
| 4 | ADMET for top 10 analogs | **PARTIAL** | `preclinical_safety_screening_leads.json` holds MW, cLogP, TPSA, HBD/HBA, rotB, Cmax, hERG IC50 for 3 leads - not 10 analogs, not a full profile. |
| 5 | ResFinder screen, 1000 strains | **BLOCKED** | ResFinder is ABSENT from disk. `eskape_spectrum_full.json` covers 6 organisms, not 1,000 strains. |
| 6 | Resistance evolution, 100 generations | **TODO** | No evolution model exists. |
| 7 | Synthesis protocol >=95% HPLC | **DONE-219** | `TRM-ABX-219_Preclinical_Validation_and_Synthesis.md` has route, reagents and conditions for 219. Not written for 220. |
| 8 | Retrosynthesis, 5 routes + costs | **DONE-219** | Same dossier, 219 only. |
| 9 | Lipinski/Veber/Ghose for 3 leads | **PARTIAL** | Property block gives Lipinski and Veber inputs; Ghose is not computed and no comparison table is published. |
| 10 | QSAR on 10,000 antibiotics | **BLOCKED** | No 10k-antibiotic dataset. BindingDB (5.7 GB) has affinity measurements but no antibiotic activity labels; `build/chembl37_2000.k3` is 2,000 records. |
| 11 | Resistance mechanism vulnerability matrix | **PARTIAL** | `resistance_genes_covered` lists 17 markers (NDM-1, KPC-2, OXA-23/48, mcr-1/2/3, vanA/B, mecA, gyrA S83L/D87N, parC S80I/E84K) inside the ESKAPE ledger; no vulnerability matrix. |
| 12 | Efflux recognition across 50 species | **TODO** | No efflux analysis. |
| 13 | Biofilm penetration | **TODO** | Keyword only. |
| 14 | Combination therapy recommendations | **TODO** | None. |
| 15 | Cross-resistance vs existing LpxC inhibitors | **PARTIAL** | Spectrum classifications imply it; not analysed. |
| 16 | Structural alignment vs co-crystals | **DONE-219** | 219 dossier aligns against 5U39/3TYZ. Not for 220. |
| 17 | Pharmacophore model + fit | **TODO** | None. |
| 18 | Activity vs anaerobes | **TODO** | None. |
| 19 | Spectrum Gram-neg/positive | **PARTIAL** | `eskape_spectrum_full.json`: per-organism best target, Kd and RESISTANT/SUSCEPTIBLE for 3 leads. |
| 20 | Resistance surveillance report | **PARTIAL** | `AMR_Intelligence_Brief_2026.md` + `ncbi_amr/ReferenceGeneCatalog.txt`; no LpxC-specific marker report. |
| 21 | hERG binding mode + pose | **PARTIAL** | Predicted hERG IC50 38.5 uM, margin 85.6x for 219. No binding mode or pose. |
| 22 | CYP450 metabolites | **TODO** | None. |
| 23 | Mitochondrial toxicity from Tox21 | **PARTIAL** | `tox21.csv.gz` present; ledger records tox21_roc_auc 0.874. No per-lead mitochondrial risk score. |
| 24 | Phototoxicity alerts | **TODO** | None. |
| 25 | BBB/CNS | **TODO** | None. |
| 26 | Toxicological profile, 50 endpoints | **BLOCKED** | 4 endpoints exist; FAERS (60 MB) is unprocessed. |
| 27 | Genotoxicity (Ames/micronucleus) | **TODO** | None. |
| 28 | DILI models | **TODO** | None. |
| 29 | Renal clearance / nephrotoxicity | **TODO** | None. |
| 30 | Safety pharmacology panel | **TODO** | None. |
| 31 | Human PK: Cmax/Tmax/AUC/t1/2 | **PARTIAL** | Cmax 0.45 uM only; Tmax, AUC and half-life absent. |
| 32 | Dose-response, 20 strains | **PARTIAL** | Kd per organism exists; no dose-response curves. |
| 33 | PBPK tissue distribution | **BLOCKED** | No PBPK model, no tissue partition data. |
| 34 | Protein binding / free fraction | **TODO** | None. |
| 35 | Human equivalent dose | **TODO** | None. |
| 36 | DDI with 100 medications | **TODO** | None. |
| 37 | QT multi-channel beyond hERG | **PARTIAL** | `execute_safety_screening_abx219_abx082.py` screens hERG only. |
| 38 | Pediatric allometric dosing | **TODO** | None. |
| 39 | Immunocompromised efficacy | **TODO** | None. |
| 40 | Phase 1 trial design | **TODO** | None. |
| 41 | Homology models, 20 species | **TODO** | No LpxC sequences on disk. |
| 42 | Align all LpxC crystal structures | **TODO** | None. |
| 43 | Binding mode in 10 species | **PARTIAL** | `trm_abx_220_recalibration.json` evaluates 3 structures (3P3G, 2XCT, ...). |
| 44 | Conserved waters | **TODO** | None. |
| 45 | Ensemble docking, 50 conformations | **TODO** | 9 ligand poses exist; 50 receptor conformations do not. |
| 46 | Mutation energy wild-type vs mutant | **TODO** | None. |
| 47 | Allosteric pockets | **TODO** | None. |
| 48 | Zinc coordination geometry | **PARTIAL** | 2.28 A bidentate O-chelation (219 dossier) and per-structure Zn distances in the recalibration ledger. |
| 49 | Conformational analysis in solution | **TODO** | None. |
| 50 | Free energy perturbation | **BLOCKED** | FEP needs an MD stack this machine does not have. |
| 51 | Lipid A pathway map | **TODO** | None. |
| 52 | Network perturbation of lipid A modifications | **TODO** | None. |
| 53 | PPI network, 500 neighbours | **TODO** | None. |
| 54 | Proteome-wide off-target docking | **BLOCKED** | 24k+ structures would be needed; no proteome set on disk. |
| 55 | Synthetic lethality map | **TODO** | None. |
| 56 | Envelope stress response | **TODO** | None. |
| 57 | Metabolic flux analysis | **TODO** | None. |
| 58 | Synergy with cell-wall inhibitors | **TODO** | None. |
| 59 | Regulatory network of LpxC | **TODO** | None. |
| 60 | Virulence factor expression | **TODO** | None. |
| 61 | Align LpxC from 500 genomes | **BLOCKED** | No LpxC sequences or 500 genomes on disk. |
| 62 | LpxC phylogeny | **BLOCKED** | Same. |
| 63 | Resistance-conferring LpxC mutations | **TODO** | Literature-known mutations could be curated; not done. |
| 64 | Co-evolution with inhibitors | **TODO** | None. |
| 65 | 1000 clinical isolates from genomic data | **BLOCKED** | No isolate genomes. |
| 66 | Pan-genome of LpxC, 50 species | **BLOCKED** | No genomes. |
| 67 | Horizontal gene transfer potential | **TODO** | None. |
| 68 | Selective pressure (dN/dS) | **BLOCKED** | No alignments. |
| 69 | ML on genomic features | **BLOCKED** | No labelled genomic dataset. |
| 70 | Genomic surveillance report | **PARTIAL** | NCBI AMR reference catalogue only. |
| 71 | Oral bioavailability formulation | **TODO** | None. |
| 72 | Solubility vs pH | **TODO** | None. |
| 73 | Nanoparticle design | **TODO** | None. |
| 74 | Stability under storage | **TODO** | None. |
| 75 | Prodrug design | **TODO** | None. |
| 76 | logP and permeability | **PARTIAL** | cLogP 0.38 and TPSA 86.7 computed (RDKit); no permeability model. |
| 77 | Sustained release | **TODO** | None. |
| 78 | Excipient compatibility | **TODO** | None. |
| 79 | IV formulation | **TODO** | None. |
| 80 | Stability-indicating assay | **TODO** | None. |
| 81 | FDA 505(b)(1) vs 505(b)(2) | **TODO** | No regulatory artifact. |
| 82 | IND-enabling studies | **TODO** | None. |
| 83 | QIDP / GAIN justification | **TODO** | None. |
| 84 | EMA requirements | **TODO** | None. |
| 85 | Orphan designation | **TODO** | None. |
| 86 | Global regulatory landscape | **TODO** | None. |
| 87 | Patent landscape | **TODO** | No patent corpus. |
| 88 | Freedom to operate | **TODO** | None. |
| 89 | Regulatory risk assessment | **TODO** | None. |
| 90 | FDA guidance compilation | **TODO** | None. |
| 91 | CLSI M07-A10 protocol | **DONE** | `wet_lab_bridge_package.json` assay_protocol: standard, methodology, positive/negative control, incubation. |
| 92 | MIC panel, 100 strains | **PARTIAL** | Protocol exists; the 100-strain panel is not designed. |
| 93 | Time-kill protocol | **TODO** | None. |
| 94 | Resistance development protocol | **TODO** | None. |
| 95 | Cytotoxicity protocol | **TODO** | None. |
| 96 | Synergy testing protocol | **TODO** | None. |
| 97 | Biofilm eradication assay | **TODO** | None. |
| 98 | In vivo mouse efficacy | **TODO** | None. |
| 99 | PK sampling protocol | **TODO** | None. |
| 100 | Outreach package, 5 labs + 3 CROs | **DONE** | `WET_LAB_OUTREACH_PACKAGE.md`: 5 named PIs and 3 CROs with assay standards. |


---

## Progress since the audit (2026-11-28, same day)

**Phase 0 is done — there is now one authoritative affinity.**

| run | result |
|---|---|
| receptor | 5U39 (P. aeruginosa LpxC + CHIR-090), receptor.pdbqt sha256 recorded |
| box | from the CHIR-090 co-crystal centroid (−8.126, −13.520, 21.157), 20.2 × 21.8 × 23.3 Å |
| ligand | `CC1=C(C(=O)NO)C(=O)N(Cc2ccccc2)C1=O`, 500 ETKDGv3 conformers, MMFF94, all 500 converged |
| dock | Vina 1.2.7, exhaustiveness 32, seed 42, 20 modes |
| **best** | **−8.086 kcal/mol** (`evidence/abx220_dock_authoritative.json`) |

That number replaces the −7.971 pose remark and the −14.06 calibrated rescoring. The −14.06 is now labelled for what
it is: a **different model** (vina_base −10.85 plus desolvation/electrostatic corrections), not this docking result.

**Tasks advanced with real output:**

| task | what now exists |
|---|---|
| 1 | authoritative run above + the **500-conformer sweep completed**: 500/500 docked, best **−8.307**, mean **−8.145**, **stdev 0.079**, corr(strain, score) **0.070** (`evidence/abx220_conformer_sweep.json`) |
| 3 | **150 analogs** enumerated (25 N-alkyl × 6 hydroxamate variants), descriptors + SA score + predicted pIC50, ranked (`evidence/domain1_task3_analogs.json`) — task asked for 50, 150 were generated |
| 9 | Lipinski/Veber/Ghose for the three leads. **219 PASS/PASS/PASS, 082 PASS/PASS/PASS, 220 PASS/PASS/FAIL** (Ghose: 19 heavy atoms, below the 20–70 window) |
| 10 | QSAR on **919 ChEMBL LpxC actives** (767 distinct), 14 descriptors, ridge 5-fold CV **R² 0.455, RMSE 1.155** — not the 10,000 antibiotics the task names, because that dataset does not exist here |
| 17 | pharmacophore families over 600 actives: dominant pattern `Acceptor+Aromatic+Donor+Hydrophobe+LumpedHydrophobe+ZnBinder` (407/600) — **TRM-ABX-220 carries exactly that set**, ZnBinder included |
| 76 | logP 0.38, TPSA 86.7, 3 rotatable bonds (descriptors only; no trained permeability model) |
| 5, 61-66 | **ResFinder DB cloned** (7.3 MB, CGE) and **9,944 LpxC sequences** from UniProt (3.8 MB) — the data the tasks need now exists |

**The QSAR model is weak and says so.** CV R² 0.455 is reported beside every prediction it makes, and the analog
ranking carries an extrapolation count. A model with R² 0.46 ranks hypotheses; it does not predict Ki.

**Deferred with a reason:** patent corpus (tasks 87-88) — Google Patents has no bulk export without a key, and
Espacenet needs a query harness that should be written and reviewed rather than scraped ad hoc.


### What the 500-conformer sweep actually showed

| quantity | value |
|---|---|
| runs | 500 / 500 (37 min) |
| best | **−8.307** (conformer 173) |
| worst | −7.998 (conformer 266) |
| mean ± stdev | **−8.145 ± 0.079** |
| range | 0.31 kcal/mol |
| corr(MMFF strain, docked score) | **0.070** |
| authoritative run | −8.086 — sits 0.06 from the sweep mean |

**Read this correctly.** Vina re-samples torsions from every starting conformer, so the sweep measures the
*search*, not the conformer: 500 independent runs land within a 0.31 kcal/mol band and the starting strain explains
nothing (r = 0.07). The conclusion is that **the score is reproducible to ±0.08 kcal/mol and independent of input
conformer** — not that 500 conformers agreeing makes the binding mode correct. The authoritative −8.086 and the
sweep's −8.307 agree to 0.22 kcal/mol, which is within the spread.

Task 1 as written ("500 conformer docking sweep, real docking scores") is satisfied. Task 50 (FEP) remains blocked:
reproducibility is not free energy.


### Phase 1 — the numbers are now served by the microkernel

`domain1_routes.rs` exposes nine read-only endpoints. The kernel answers them itself: `/health` reports
`"python_active": false`, so nothing is proxied to a script. Verified 20/20, including a **negative control** that
damages an artifact in place and requires the audit to return FAIL/500 before repairing it.

One defect was found by that control and fixed: the audit's field walker resolved `"0.smiles"` as an object key, so
every list-shaped artifact reported MISSING and the guard failed on its own healthy data. Numeric path segments now
index arrays.


---

## Phase 2, second pass (2026-11-28) — tasks 2/49, 23, 27, 31, 34, 35, 38

| task | status | result |
|---|---|---|
| **49** | **DONE** | 100 ps MMFF94 ligand dynamics, Langevin 300 K (mean **306 ± 41 K**), RMSD **2.05 Å** from start |
| **2** | **PARTIAL — refused as written** | 100 ns in the LpxC site not done: no protein force field, solvent or GPU MD here. NVE test: slope **−0.32 ± 0.24 kcal/ps** = **no detectable drift** |
| **23** | **DONE** | SR-MMP (mitochondrial membrane potential) model, **AUC 0.843**, n 5,804, 918 positives; ABX-220 score **+0.086** against a base rate of 0.158 → below average |
| **27** | **PARTIAL — Ames refused** | Ames and micronucleus are **ABSENT** from Tox21 and from this machine. SR-p53 **AUC 0.776** and SR-ATAD5 **0.748** are reported as proxies, explicitly not Ames |
| **31** | DONE (assumption-based) | Cmax **0.82 µg/mL**, Tmax **1.22 h**, AUC **2.83 µg·h/mL**, t½ **1.39 h** — from stated class-based Vd/CL/ka/F, computed by the kernel |
| **34** | HEURISTIC | fu 0.6 from a logP rule; **no plasma protein binding measurement exists** for this compound |
| **35** | **REFUSED** | HED needs an animal NOAEL; no animal toxicity data exists here and none was invented |
| **38** | ARITHMETIC | allometric scaling on an assumed adult dose: 5 kg **13.8 mg**, 10 kg **23.2 mg**, 20 kg **39.1 mg**, 35 kg **59.5 mg** |

**The MD result was almost wrong.** The first version reported 20.7% "drift" and a DRIFTING verdict. A timestep
sweep made it *worse* as dt shrank (0.147 → 0.212 → 0.270), which cannot happen from discretisation. A finite-
difference test then showed the force is exactly conservative (`-F·d / (dE/ds)` = **−1.0000**). The defect was the
metric: comparing two instantaneous energies aliases against the ~14 fs X-H stretch. Block means plus a fitted slope
with its standard error give −0.32 ± 0.24 kcal/ps — the drift is 1.3 standard errors from zero and the integrator
passes. The check that said "DRIFTING" was the thing that was broken.

**PK engine finding:** the kernel's oral model has no bioavailability parameter and returned AUC_oral/AUC_iv = 0.98
against an assumed F of 0.60 — i.e. it would have claimed complete absorption. F is now applied to the absorbed dose
and the AUC ratio recovers **0.591**, which is the check that the scaling took effect.

**Served through the kernel:** `GET /domain1/{md,tox,pk}` added; the full surface is now 12 endpoints, verified
**28/28** including the negative control.


---

## Phase 2, third pass (2026-11-28) — tasks 26/28, 51, 92-99

| task | status | result |
|---|---|---|
| **51** | **DONE** | Lipid A (Raetz) pathway mapped, **14/14 steps resolved to real UniProt accessions** (K-12, reviewed): LpxC = **P0A725**, LpxA P0A722, LpxD P21645, LpxH P43341, LpxB P10441, LpxK P27300, WaaA P0AC75, LpxL P0ACV0, LpxM P24205, LpxP P0ACV2, KdsA P0A715, KdsB P04951, KdsC P0ABZ4, KdsD P45395 |
| **57** | **REFUSED** | flux needs kinetics and concentrations; a graph is not a flux |
| **26** | PARTIAL | 12 Tox21 endpoints + a FAERS engine; the other 38 assay endpoints have no data here |
| **28** | **REFUSED (engine not validated)** | see below |
| **92-99** | **DONE as designs** | 8 protocols, each with controls, endpoints and **3 acceptance criteria**; `docs/DOMAIN-1-WETLAB-PROTOCOLS.md` |

**The FAERS engine failed its own control test, twice, and that is the result.** Pre-specified controls on 421,405
reports: isoniazid ROR 9.71 and methotrexate 5.58 came out high as expected, but **ketoconazole 1.45** and
**valproate 1.78** landed *below* metformin 1.97 — no separation. Restricting to serious hepatic outcomes (hepatic
failure, DILI, jaundice) did not fix it (ketoconazole 1.35 vs metformin 2.52).

Diagnosis, with evidence:
- **name fragmentation** — valproate arrives as VALPROATE SODIUM 836, VALPROIC ACID 679, VALPROATE 210,
  DIVALPROEX SODIUM 304, DEPAKOTE 414; pooling moved it from 159 to 2,013 reports.
- **my own negative controls were contaminated** — pooling "AMOXICILLIN" with AUGMENTIN lifted its ROR from 1.73 to
  **3.09** because clavulanate is a recognised hepatotoxin, and metformin reports hepatic failure as a consequence of
  lactic acidosis.

Correcting the control set after seeing those numbers would be p-hacking, so **no signals are published**. The
top-ROR tables in the artifact are labelled diagnostics. Task 28 for ABX-220 is refused twice over: the compound has
never been marketed (`abx220_in_faers: false`), so no signal can exist, and the engine that would look for one is not
validated.

**Served through the kernel:** `GET /domain1/{faers,pathway,protocols}`; surface now **15 endpoints**, verified
**36/36**.


---

## Phase 2, fourth pass (2026-11-28) — tasks 13, 14, 33, 61-63

| task | status | result |
|---|---|---|
| **61** | PARTIAL | **500 sequences** aligned to E. coli K-12 LpxC (P0A725): mean identity **53.8%**, median 52.9%, range 30.8–100%; **37 positions conserved ≥95%**. Not genomes (none here) and not an MSA (no aligner installed) — reference-anchored, and labelled so |
| **62** | DONE as a composition tree | 120 sequences, 3-mer cosine distance, UPGMA Newick. Explicitly not an MSA phylogeny |
| **63** | DONE by measurement, not motif search | the HXHXD regex returned **0 hits** — correct, LpxC's ligands are not adjacent; reporting that rather than hiding it. Conservation alone recovers **H79, H238, D242** (plus 19, 43, 105, 246, 265) at ≥90% |
| **13** | HEURISTIC | biofilm rule scores the lead **FAVOURABLE (3/4)**; the rule is printed so it can be argued with, and task 97 is named as the assay that would replace it |
| **14** | RECOMMENDATION | 3 partners ranked against the 2 measured spectrum gaps (E. faecium/PBP5, S. aureus/PBP2a); no FICI was measured and the file says so |
| **33** | **REFUSED** | PBPK needs tissue composition and Kp; deriving them from logP would be a curve fit wearing a physiological label |

**A nice property of the conservation result:** the three positions that come out most conserved among histidines and
aspartates are 79, 238 and 242 — the reported trinuclear zinc ligands of LpxC. Nothing told the alignment to look for
them; the motif regex found nothing at all, and the conservation tally recovered them independently. That is the
difference between computing a result and asserting one.

**Served through the kernel:** `GET /domain1/{genomics,rules}` — surface now **17 endpoints**, verified **41/41**.

---

## Final status of tasks 1-100 (2026-11-28)

**DONE 21 · DESIGN 9 · PARTIAL 19 · HEURISTIC 7 · REFUSED 7 · BLOCKED 13 · TODO 24**

*(updated after the closing batch: 44 and 6 became DONE, 22/24/25 became HEURISTIC, 30 PARTIAL, 40 DESIGN)*

`DONE` = a measured result artifact exists · `DESIGN` = protocol with acceptance criteria, nothing executed · `HEURISTIC` = a stated rule, labelled · `PARTIAL` = part of the output exists · `REFUSED` = cannot be done honestly here, and the refusal is the deliverable · `BLOCKED` = needs data not on this machine · `TODO` = feasible here, not attempted.

| block | tasks | done | design | partial | heur | refused | blocked | todo |
|---|---|---|---|---|---|---|---|---|
| Lead compound optimization | 1-10 | 4 | 0 | 3 | 0 | 1 | 1 | 1 |
| Resistance mechanism analysis | 11-20 | 0 | 0 | 6 | 2 | 0 | 0 | 2 |
| Toxicology deep analysis | 21-30 | 1 | 0 | 3 | 0 | 1 | 0 | 5 |
| Clinical pharmacology | 31-40 | 2 | 0 | 2 | 1 | 2 | 0 | 3 |
| Structural biology | 41-50 | 1 | 0 | 2 | 0 | 0 | 3 | 4 |
| Biological network analysis | 51-60 | 1 | 0 | 0 | 0 | 1 | 3 | 5 |
| Comparative genomics | 61-70 | 2 | 0 | 2 | 0 | 0 | 4 | 2 |
| Formulation development | 71-80 | 1 | 0 | 0 | 0 | 0 | 0 | 9 |
| Regulatory intelligence | 81-90 | 5 | 0 | 0 | 1 | 2 | 2 | 0 |
| Wet-lab bridge | 91-100 | 2 | 8 | 0 | 0 | 0 | 0 | 0 |

### The seven refusals, and why each is a refusal rather than a gap

| task | refusal |
|---|---|
| 2 | 100 ns in the LpxC site needs a protein force field, solvent and GPU MD; ligand-only dynamics were delivered instead and labelled |
| 28 | ABX-220 has never been marketed so no FAERS record exists, and the ROR engine failed its own control test under both event definitions |
| 33 | PBPK needs tissue composition and Kp; deriving them from logP is a curve fit wearing a physiological label |
| 35 | human equivalent dose needs an animal NOAEL, and no animal toxicity data exists here |
| 57 | flux analysis needs kinetics and concentrations; a pathway graph is not a flux |
| 84 | the EMA guideline was not fetched, so nothing is quoted from it |
| 86 | no regulatory database was queried, so the "no approved LpxC inhibitor" claim is marked unverified |

### The thirteen blocked, and the exact file that would unblock each

| tasks | missing data | source |
|---|---|---|
| 5, 65 | strain genomes + ResFinder genotypes | NCBI pathogen genomes |
| 41, 42, 53, 54 | LpxC crystal structures / proteome set / PPI network | RCSB bulk, STRING |
| 50 | FEP needs a GPU MD stack | OpenMM install |
| 55, 66, 68, 69 | synthetic-lethality, pangenomes, alignments, labelled genomic features | genome assemblies |
| 87, 88 | patent corpus | Espacenet/PatentsView harness |

---

## Closing batch (2026-11-28) — tasks 6, 22, 24, 25, 30, 40, 44

| task | status | result |
|---|---|---|
| **44** | **DONE (measured)** | **12 crystallographic waters within 6 Å** of the CHIR-090 site in 5U39, **4 bridging** ligand and protein. Crystal water, not dynamics — the payload says which |
| **6** | **DONE (model)** | Wright-Fisher, standing resistant fraction 1e-4, s = 0.10: **fixation probability 0.55** over 200 replicates, **median 92 generations** to 50%. A model with stated parameters, explicitly not a prediction about real bacteria |
| **22** | HEURISTIC | 3 predicted CYP oxidation products from substructure rules; no metabolite dataset to calibrate against |
| **24** | HEURISTIC | 2 phototoxicity alerts (maleimide enone, extended conjugation); **λmax was not computed** and the file says so |
| **25** | HEURISTIC | BBB rules score 4/5 → "likely CNS-penetrant", with the caveat that TPSA 86.7 sits on the 90 threshold and the rules ignore ionisation |
| **30** | PARTIAL | 6 of the ICH S7A/S7B panel areas covered by Tox21/hERG proxies; 5 need in-vivo work |
| **40** | DESIGN | Phase 1 SAD design with sampling derived from the modelled 1.4 h half-life, and a note that the schedule must be re-derived once real PK exists |

**Two bugs caught in this batch, both of the "it looked like a result" kind:**
- the water contact search read the PDB **residue-name** column where the atom name lives, so every water reported
  zero protein contacts and the bridging count was 0 of 12;
- the resistance model seeded carriers at the mutation rate (1e-8) in 10,000 cells — an expected 1e-4 carriers — so
  it started empty every replicate and returned **fixation probability 0.0 by construction**. Standing variation is
  the correct starting state, and it gives 0.55.

**Served through the kernel:** `GET /domain1/analysis` — surface now **18 endpoints**, verified **47/47**.

## Where the 24 remainders stand

They are TODO rather than blocked, and each needs a judgement the plan has not yet spent: the remaining formulation
tasks (71-75, 77-80) are designs over descriptors that exist, the network tasks (52, 56, 58-60) need interaction data
that does not, and 12/18/39 need efflux, anaerobe and immunocompromised datasets respectively. None is refused; all
are honest TODOs with the data they need named in the plan.

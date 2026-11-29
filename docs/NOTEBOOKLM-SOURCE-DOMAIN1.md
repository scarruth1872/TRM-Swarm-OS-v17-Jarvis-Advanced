# TRM Swarm OS — Domain 1 Source Document

**For NotebookLM ingestion: audio overview, video overview, slide deck.**
**Subject:** a sovereign AI platform asked to do 100 real drug-discovery tasks against a real antibiotic target — and what it measured, what it refused, and what it caught itself doing wrong.
**Checkpoint:** `bb8978e` (G266), tag `checkpoint-domain1-2026-11-28`. Host: Ryzen 9 3900X, RX 6700 XT 12 GB, 32 GB DDR4, Windows 11. Kernel `host_council_server.exe` v19.1.0-sovereign.
**Every number in this document came out of a run that is on disk. Nothing here is recalled from memory.**

---

## Part 1 — The story in one paragraph

A single workstation was asked to run a real preclinical drug-discovery programme: one hundred tasks covering lead optimisation, resistance analysis, toxicology, pharmacology, structural biology, genomics, formulation and regulatory strategy. The platform ran them, and then did something unusual — it published **seven refusals** alongside its results, because seven of the tasks could not be completed honestly with the data on the machine. It also caught **six of its own bugs**, each of which had produced a number that looked like a result. The headline is not that the platform can dock a molecule. The headline is that it can tell the difference between a number and a measurement, and will not let the first be published as the second.

---

## Part 2 — The platform, briefly

TRM Swarm OS is a sovereign AI platform that runs entirely on one machine. No Docker. No cloud. No external API. No HTTP framework — the kernel is a native Rust binary whose entire dependency list is three small crates, exposing routes on `127.0.0.1:8022` and making its own decisions through a deliberative council of 14 agents.

Its engineering bet is counter-intuitive: **judgement is cheap, so it is computed in ternary; language is expensive, so it is used sparingly.** A ternary evaluation of a claim takes about 60 microseconds. Asking a language model to explain that same claim takes 5 to 17 seconds per agent. So the fast path does the bulk of the work and the slow path explains what was decided.

For this programme the platform's 18 domain-specific endpoints served every result, each response carrying the source file, its byte count and a SHA-256 hash, so any number can be traced to the artifact that produced it. A verifier makes 47 independent checks against those endpoints — including a negative control that damages an artifact and confirms the system reports failure, then repairs it and confirms recovery. All 47 pass.

The verifier is the important part. A check that cannot fail is not a check.

---

## Part 3 — The programme

Domain 1 is a hundred tasks built around a single compound: **TRM-ABX-220**, a small molecule designed to inhibit **LpxC**, an enzyme bacteria need to build their outer membrane. LpxC is an attractive target because no approved antibiotic attacks it — a genuinely new mechanism.

The compound is real chemistry, not a placeholder: `CC1=C(C(=O)NO)C(=O)N(Cc2ccccc2)C1=O`, formula C13H12N2O4, molecular weight 260.25, with a hydroxamate group that binds the enzyme's catalytic zinc.

The tasks ranged from the concrete — dock this molecule, train this model, count these sequences — to the frankly impossible on one workstation: a 100-nanosecond simulation of the molecule inside the protein, a screen against a thousand bacterial genomes, a physiologically-based pharmacokinetic model. The interesting part of the programme is how the platform handled that second category.

### The audit, before any work

The first act was not to run anything. It was to read all hundred task specifications and classify every one by what evidence already existed: two genuinely done, three done for one compound only, seventeen partial, thirteen blocked for missing data, sixty-five untouched. That matrix — one row per task, with the reason — decided the order of everything that followed.

### Why order mattered

Three different binding affinities for the same molecule were already in circulation: a docking score of −7.971, a recalibrated −10.85, and a fitted −14.06 that had been published with a deduced inhibition constant. They could not all be right, and none of them could be defended without re-running the measurement. So the first thing built was not a new analysis — it was **one authoritative docking run** to replace all three. The −14.06 was relabelled for what it was: a different model's output, not a docking result.

---

## Part 4 — What was measured

| What | Result |
|---|---|
| Binding pose (docking) | **−8.086 kcal/mol**, 20 poses returned |
| 500-conformer sweep | best **−8.307**, mean **−8.145 ± 0.079**, spread 0.309 |
| Ligand dynamics, 100 ps | 300 K, NVE drift undetectable, RMSD 2.05 Å |
| QSAR activity model | **R² 0.455**, RMSE 1.155, 919 compounds |
| Toxicity (mitochondrial) | AUC **0.843**; median over 12 endpoints 0.750 |
| Pharmacokinetics | Cmax 0.82 µg/mL, Tmax 1.22 h, half-life **1.39 h** |
| Pathway mapping | **14 of 14** enzymes resolved to real database entries |
| Conservation across 500 sequences | mean identity **53.8%**, 37 positions conserved ≥95% |
| Crystal waters at the binding site | 12 within 6 Å, **4 bridging** ligand and protein |
| Resistance emergence (model) | fixation probability **0.55**, median 92 generations |
| Regulatory gap analysis | **7 of 8** IND requirements unmet |

Four of these deserve their own sentence.

**The docking run is a score, not an affinity.** Docking estimates how well a shape fits; it does not measure binding. Publishing −8.086 as a "predicted Kd" would be a fabrication, so the platform never does — it publishes the score, the receptor's hash, the search box and the parameters, and says what it is.

**The 500-conformer sweep answers a narrower question than it appears to.** Five hundred conformers spanned only 0.31 kcal/mol, with a correlation of 0.07 against the input conformer's MMFF strain energy. That means the score is reproducible and largely independent of the starting geometry. It does **not** mean the pose is correct. Reporting the spread as "conformer agreement" would be a category error, and the platform records it as search reproducibility instead.

**Conservation found the enzyme's catalytic residues without being told to look for them.** The obvious approach — search the sequence for the standard zinc-binding motif — returned **zero hits**, which is the correct answer, because LpxC's ligands are not adjacent in the chain. So the analysis fell back on measurement: 500 sequences aligned to a reference, conservation tallied per position. The three most conserved histidines and aspartates came out as positions **79, 238 and 242** — the enzyme's three zinc ligands. Nothing told the algorithm to find them. That is the difference between computing a result and asserting one.

**The pharmacokinetics published a recovery check against itself.** Oral bioavailability was modelled at 0.60. The first run returned 0.98, which would have meant near-complete absorption — a suspiciously good number. The cause was a bug: the oral model ignored the bioavailability factor entirely and delivered the whole dose. With the factor applied, the curve recovers 0.591 against the assumed 0.60. A model that reports a check on its own assumptions is a model you can audit.

---

## Part 5 — The seven refusals

This is the spine of the story. Seven tasks were not completed, and each refusal is a deliverable with a reason and a list of the evidence that would settle it.

1. **A 100-nanosecond simulation inside the protein.** The machine has no protein force field, no solvent model, no GPU molecular dynamics. Ligand-only dynamics were delivered instead, clearly labelled as a different task.
2. **Liver injury signals from a real adverse-event database.** An engine was built over 421,405 reports — and it **failed its own control test twice**. Known hepatotoxic drugs scored lower than the negative control. The diagnosis: drug names fragment across the database, and the platform's own negative controls were contaminated (pooling amoxicillin with the clavulanate combination lifted its risk score because clavulanate damages the liver itself). Correcting the controls after seeing the results would be p-hacking, so **no signals were published**. The compound has also never been marketed, so no report about it can exist.
3. **A physiologically-based pharmacokinetic model.** It needs tissue composition and partition coefficients. Deriving them from lipophilicity would produce a curve fit wearing a physiological label.
4. **A human-equivalent dose.** This requires an animal no-observed-adverse-effect level. No animal toxicity data exists here.
5. **Metabolic flux analysis.** A pathway graph is not a flux; flux needs kinetics and concentrations.
6. **European regulatory requirements.** The guideline was never fetched, so nothing is quoted from it.
7. **The claim that no LpxC inhibitor is approved.** No regulatory database was queried, so the claim is marked unverified rather than asserted.

The pattern is consistent: **the platform refuses when a number would be invented, and names the experiment that would replace the refusal with a measurement.** A refusal is not a gap. A gap is something you intend to fill. A refusal is something that would have been filled with fiction.

---

## Part 6 — Six bugs that would have shipped as results

Each of these produced a plausible number. Each was caught by a check that had to be able to fail.

**The model with a negative R².** A regression returned R² of minus twenty-three. The cause: standardised features with an un-centred target forced the fit through the origin, so every prediction came out around −1 when the true mean was 7.5. Fixed, it gives R² 0.455 — a weak but honest model. The fix was reported next to every prediction it makes.

**Five hundred docking runs that would all have been the same molecule.** The file reader silently extracted only the first of 500 conformers. Every one of the 500 runs would have docked identical geometry, and the sweep would have "confirmed" that geometry 500 times. One line of extraction code fixed it.

**A drift verdict that was really a measurement artifact.** An energy-conservation test reported 20% drift. The cause was aliasing: sampling a value once per step against a vibration with a 14-femtosecond period produces a beat, and the "drift" was the beat. Measured properly — averaged in blocks, with a fitted slope and its standard error — the integrator conserves energy, and the slope is −0.32 ± 0.24 kcal/ps, which is 1.3 standard errors from zero. Not detectable. The rule that came out of it: **a slope without its standard error is not a drift verdict.**

**A guard that failed on healthy data.** The self-audit walked each artifact's fields, but treated array indices as object keys — so a perfectly valid path reported as missing and the guard reported failure on its own good data. Both directions matter: a check that never fails is theatre, and a check that always fails is noise.

**A structural search reading the wrong column.** A crystallographic water analysis found twelve waters near the binding site and **zero** bridging to the protein. The cause: the search read the residue-name column where the atom name lives, so no contact could ever match. Corrected, four of the twelve waters bridge ligand and protein.

**A simulation that proved nothing by construction.** A resistance model seeded resistant cells at the mutation rate — one in a hundred million — in a population of ten thousand. The expected number of carriers was a ten-thousandth of a cell, so every replicate started empty and the fixation probability was **0.0 by construction**. A degenerate model that looks like a finding. Starting from standing variation instead gives 0.55.

The through-line: **a metric that can only return one value is a fabrication, even when the value is what you hoped for.**

---

## Part 7 — What the numbers mean, and what they do not

**What is established.** The compound's structure is confirmed against its docked pose, atom for atom. The docking score is reproducible to a tenth of a kilocalorie across 500 conformers. The dynamics integrator conserves energy. The activity model ranks compounds better than chance. The enzyme pathway is mapped to real database entries with accessions, all fourteen of them. The target's catalytic residues appear as the most conserved positions in a 500-sequence comparison.

**What is not established, and is labelled so everywhere.** That the docking score predicts real binding — docking is not binding evidence. That the 150 designed analogues can be synthesised — their synthetic-accessibility scores are high, meaning hard. That the toxicity models generalise to this compound — AUC 0.843 on one endpoint is respectable, not decisive. That the ligand-only dynamics say anything about behaviour inside the protein — there is no protein in that simulation.

**What is refused outright.** Any binding constant, any inhibition constant, any "predicted affinity in nanomolar" derived from a docking score. Any adverse-event signal from an engine that failed its controls. Any human dose. Any flux.

The regulatory dossier makes the same move one level up: three guidance documents were fetched and their docket numbers recorded, one attempted citation **failed with a 404 and is listed as failed**, four items are marked unverified — and the useful output is a table showing that **seven of eight IND requirements are unmet**, derived from the platform's own evidence rather than from a template.

---

## Part 8 — The final tally, and where it goes

| Status | Count | Meaning |
|---|---|---|
| DONE | **21** | a measured result exists |
| DESIGN | 9 | protocol with acceptance criteria, nothing executed |
| PARTIAL | 19 | part of the output exists |
| HEURISTIC | 7 | a stated rule, labelled as judgement |
| REFUSED | **7** | cannot be done honestly here |
| BLOCKED | 13 | needs data not on this machine |
| TODO | 24 | feasible, not attempted |

Twenty-one completed, seven refused, and every remaining task carries the reason it is not done. The four refusals that need data rather than effort wait on specific downloads: strain genomes for the resistance screen, crystal structures for the structural work, a GPU simulation stack for free-energy calculations, a patent corpus for freedom to operate.

The single highest-value unblocking step is the adverse-event engine: one standardised drug-name mapping would turn its refusal into a real measurement.

---

## Appendix A — Key numbers

Compound TRM-ABX-220 · C13H12N2O4 · MW 260.25 · target LpxC (Pseudomonas aeruginosa, structure 5U39) · catalytic zinc ligands at positions 79, 238, 242 · docking −8.086 kcal/mol · sweep mean −8.145 ± 0.079 · QSAR R² 0.455 / RMSE 1.155 / n 919 · toxicity AUC 0.843 mitochondrial, 0.750 median over 12 endpoints · Cmax 0.82 µg/mL, Tmax 1.22 h, half-life 1.39 h · pathway 14/14 accessions · conservation 53.8% mean identity over 500 sequences, 37 positions ≥95% · 12 waters within 6 Å, 4 bridging · 18 endpoints, 47/47 checks including a negative control · 100 tasks classified, 21 done, 7 refused.

## Appendix B — Glossary

**LpxC** — the enzyme that performs the first committed step in bacterial lipid A biosynthesis; a zinc metalloenzyme, and the target here.
**Docking** — a computational search for how a molecule might sit in a protein pocket; produces a score, not a measurement of binding.
**Conformer** — one of many possible 3-D shapes a flexible molecule can adopt.
**NVE ensemble** — a simulation where energy is conserved; used to verify that the integrator is not fabricating or destroying energy.
**RMSD** — root-mean-square deviation, a distance measure between two molecular structures.
**QSAR** — quantitative structure-activity relationship; a model mapping molecular descriptors to measured activity.
**AUC** — area under a receiver-operating curve; 0.5 is chance, 1.0 is perfect discrimination.
**IND** — an Investigational New Drug application; the gate before first-in-human trials.
**QIDP** — Qualified Infectious Disease Product designation, which grants extended exclusivity for genuinely novel antibacterials.
**PBPK** — physiologically-based pharmacokinetic modelling; predicts distribution across tissues from anatomy and chemistry.

## Appendix C — Suggested structure for generation

**Audio overview (single episode, ~15 min).** Open with the premise: one machine, one hundred drug-discovery tasks, and a decision to publish the failures. Then the three beats — what was measured, the seven refusals, the six self-caught bugs. Close on the conservation finding: the algorithm found the enzyme's catalytic residues by itself, and the motif search that should have found them returned nothing.

**Video overview (4 chapters).** (1) The platform: one binary, one machine, no cloud. (2) The programme: a real molecule against a real target, and three conflicting affinities replaced by one run. (3) The refusals: seven tasks that would have required inventing a number. (4) The bugs: six plausible numbers that were wrong, and the checks that caught them.

**Slide deck (12 slides).** Title · The premise · The platform in one diagram · The 100-task audit · One authoritative run replaces three numbers · What was measured (the table) · The conservation surprise · The seven refusals · Six bugs, one pattern · What the numbers mean / do not mean · The tally · What unblocks next.

**Framing to keep.** This is not a story about a platform that can do drug discovery. It is a story about a platform that can be trusted with drug discovery — because it publishes its refusals, labels its heuristics, and catches its own numbers lying.

# Domain 1 - wet-lab protocols (tasks 92-99)

Generated 2026-11-28T13:40:59 for TRM-ABX-220.

> References are cited by designation only. CLSI M07-A10, M26-A, M100 and M45-A3 are not present on this machine; obtain the current editions before executing. Nothing in this file quotes their text.

Task 91 (the CLSI M07-A10 base method) is already recorded in `wet_lab_bridge_package.json` and is not repeated here. Nothing below has been executed: these are designs with acceptance criteria, not results.

## Task 92 - MIC panel design - 100 clinical strains

**Objective.** Determine MIC distribution for TRM-ABX-220 across a 100-strain panel and compare against class comparators.

**Panel.**

- size: 100
- composition: ESKAPE species 60; additional Enterobacterales 25; non-fermenters (P. aeruginosa, A. baumannii) 15
- per_species_min: 8
- required_genotypes: include at least 5 NDM-1, 5 KPC-2, 5 OXA-48-like, 5 mcr-1 positive isolates so the panel can detect cross-resistance rather than only measure susceptibility
- provenance: each isolate needs a source, date, country and a genome or at minimum an antibiogram; an unlabelled isolate makes the MIC uninterpretable

**Method.** CLSI M07-A10 broth microdilution, cation-adjusted Mueller-Hinton II, 96-well, 2-fold dilution series 0.06-64 mg/L, inoculum 5x10^5 CFU/mL, 35 C 18-24 h (non-fermenters 20-24 h).

**Controls.**

- positive: ciprofloxacin and meropenem on every plate (expected ATCC 25922 within range)
- negative: medium-only wells; DMSO vehicle <=1% v/v
- reference_strains: E. coli ATCC 25922, P. aeruginosa ATCC 27853, E. coli ATCC 35218

**Endpoints.** MIC50, MIC90, range, percent susceptible at the proposed breakpoint

**Acceptance criteria** (what makes a run valid):

1. reference strain MICs inside CLSI published ranges, otherwise the run is void
1. >=90% of wells readable with no trailing endpoints (skip wells are failures, not ties)
1. vehicle at the highest concentration used must not inhibit growth

**Status.** READY - design complete, no isolates tested

## Task 93 - Time-kill assay

**Objective.** Distinguish bactericidal from bacteriostatic action and measure kill rate at multiples of MIC.

**Method.** Broth macrodilution, 10 mL, starting inoculum 5x10^5-1x10^6 CFU/mL. Concentrations 0.5x, 1x, 2x, 4x, 8x MIC. Sample 0, 1, 2, 4, 6, 8, 24 h; plate serial 10-fold dilutions in duplicate; count 30-300 colonies.

**Controls.**

- positive: inoculum-only growth control (must reach >=1x10^8 CFU/mL by 24 h)
- sterility: medium-only tube

**Endpoints.** log10 CFU/mL vs time, delta log10 at 24 h, time to 3-log10 reduction

**Acceptance criteria** (what makes a run valid):

1. growth control reaches >=1x10^8 CFU/mL, else the assay cannot show kill
1. >=3-log10 reduction at 24 h = bactericidal; less = bacteriostatic (state the criterion used)
1. carryover: the highest tested concentration must be plated to confirm no drug carryover artefact

**Status.** READY

## Task 94 - Resistance development study

**Objective.** Measure whether resistance emerges under sub-inhibitory selection and at what fitness cost.

**Method.** Serial passage at 0.5x MIC in 1 mL, 24 h per passage, 20 passages, 3 independent lineages. MIC re-measured every 5 passages. Resistant isolates stocked at passage 20 and whole-genome sequenced alongside their ancestor.

**Controls.**

- positive: ciprofloxacin arm, which is known to select resistance rapidly
- negative: drug-free passaged lineage (no MIC drift expected)

**Endpoints.** MIC fold-change per lineage, number of passages to >4x MIC, mutation list vs ancestor (lpxC, lpxA/D, efflux regulators)

**Acceptance criteria** (what makes a run valid):

1. drug-free lineage MIC changes <=2-fold, else the passaging itself is selecting
1. each lineage sequenced: an MIC shift without a genotype is not a mechanism
1. report all three lineages, not the fastest

**Status.** READY

## Task 95 - Cytotoxicity assay in mammalian cells

**Objective.** Establish the in-vitro therapeutic index against the bacterial MIC.

**Method.** HepG2 and HEK293, 96-well, 5x10^3 cells/well, 24 h attachment, 8-point 3-fold dilution from 256 uM, 72 h exposure, ATP-based viability (CellTiter-Glo) in triplicate.

**Controls.**

- positive: staurosporine (must give CC50 < 1 uM)
- negative: vehicle-only and medium-only

**Endpoints.** CC50 per cell line, selectivity index = CC50 / MIC90

**Acceptance criteria** (what makes a run valid):

1. Z-factor >= 0.5 for the plate, else the readout is not separating live from dead
1. vehicle control viability >=90%
1. report CC50 with its 95% interval, and the index against the measured MIC90, not an assumed one

**Status.** READY

## Task 96 - Synergy testing (checkerboard)

**Objective.** Test combination activity against existing antibiotics and quantify interaction.

**Method.** 96-well checkerboard, 8x8 dilution matrix, partner agents: meropenem, colistin, ciprofloxacin, amikacin. Fractional inhibitory concentration index per well pair.

**Controls.**

- positive: known synergistic pair (meropenem + colistin on a susceptible isolate)
- negative: each agent alone on the same plate

**Endpoints.** FICI per combination, isobologram, best combination ratio

**Acceptance criteria** (what makes a run valid):

1. FICI <=0.5 synergy, 0.5-4 indifference, >4 antagonism - state the bands used
1. a synergy claim needs >=3 independent runs; a single plate is a hypothesis
1. antagonism must be reported, not omitted

**Status.** READY

## Task 97 - Biofilm eradication assay

**Objective.** Measure activity against preformed biofilm, where planktonic MIC does not apply.

**Method.** Calgary biofilm device or 96-well peg lid, 20 h biofilm formation, wash, expose 24 h to 8-point dilution, viability by resazurin or CFU after sonication.

**Controls.**

- positive: untreated biofilm (must retain >=1x10^6 CFU/peg)
- negative: sterile medium pegs

**Endpoints.** MBEC (minimum biofilm eradication concentration), log10 reduction vs untreated

**Acceptance criteria** (what makes a run valid):

1. untreated biofilm biomass/viability above the detection floor, or eradication cannot be claimed
1. MBEC reported separately from MIC - conflating them is the commonest error in this assay
1. confirm biofilm phenotype (crystal violet) on the same batch

**Status.** READY

## Task 98 - In vivo efficacy - mouse thigh infection model

**Objective.** Establish dose-response and PK/PD index in a neutropenic murine model.

**Method.** CD-1 mice, cyclophosphamide-induced neutropenia, 10^6 CFU thigh inoculum, treatment start 2 h post-infection, 4 dose levels x 3 dosing intervals, 6 animals/group, harvest at 24 h.

**Controls.**

- positive: meropenem at a published effective dose
- negative: vehicle-treated infected group (must grow >=1 log10 vs inoculum)

**Endpoints.** delta log10 CFU/thigh vs 0 h controls, dose-response ED50, PK/PD index (fAUC/MIC, fCmax/MIC or fT>MIC)

**Acceptance criteria** (what makes a run valid):

1. ethics approval and ARRIVE reporting before execution; no protocol substitutes for approval
1. vehicle group grows, else the inoculum or the model failed
1. >=6 animals/group; fewer cannot support a dose-response

**Status.** READY - requires IACUC/ethics approval; not executable by an agent

## Task 99 - PK sampling protocol (animals)

**Objective.** Define the sampling schedule that supports the PK/PD index above.

**Method.** Serial microsampling (<=25 uL) from 3 mice per timepoint (destructive) or jugular cannulation; 8-10 timepoints spanning >=3 half-lives; IV and oral arms.

**Controls.**

- blank: plasma from untreated animals for matrix calibration
- qc: spiked QC samples at low/mid/high in each batch

**Endpoints.** Cmax, Tmax, AUC0-t, AUC0-inf, t1/2, CL, Vd per route

**Acceptance criteria** (what makes a run valid):

1. timepoints must span >=3 half-lives or AUC0-inf is not estimable
1. QC accuracy 85-115% and precision <=15%, or the bioanalytical run is rejected
1. report the sampling schedule used, not an idealised one

**Status.** READY

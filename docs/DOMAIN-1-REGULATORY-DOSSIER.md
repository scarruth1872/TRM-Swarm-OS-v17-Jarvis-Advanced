# Domain 1 - regulatory dossier (tasks 81-90)

Generated 2026-11-28T13:45:36 for TRM-ABX-220 (LpxC inhibitor, preclinical).

**Every external citation below was fetched and its docket number recorded. One attempted citation failed and is listed as failed. Anything this platform could not verify is marked UNVERIFIED-OFFLINE and is not presented as fact.**

## Verified guidance

| docket | title | office | relevance |
|---|---|---|---|
| FDA-2013-D-0744 | Antibacterial Therapies for Patients With an Unmet Medical Need for the Treatment of Serious Bacterial Diseases | CDER | the development pathway this compound would follow (task 81/82) |
| FDA-2008-D-0128 | Drug-Induced Liver Injury: Premarketing Clinical Evaluation | CDER + CBER | defines the DILI evaluation a hepatotoxicity claim must satisfy (task 28/89) |
| FDA-2017-D-7001 | Qualified Infectious Disease Product Designation Questions and Answers | CDER | QIDP designation mechanics under the GAIN Act (task 83) |

## Failed citation (recorded, not hidden)

- **Limited Population Pathway for Antibacterial and Antifungal Drugs (LPAD) guidance** - HTTP 404 - page not found at that URL. Consequence: LPAD is referred to by name only; no docket or text is cited for it

## Not verified

- EMA guideline on evaluation of medicinal products for bacterial infections: known to exist, not fetched here
- US orphan-drug prevalence threshold and exclusivity terms: statutory, not verified against the statute text here
- patent landscape and freedom to operate (tasks 87/88): no patent corpus was obtained - DEFERRED, not attempted
- competitor pipeline status for LpxC inhibitors: no pipeline database was queried, so no claim is made

## Task assessments

### Task 81 - 505(b)(1) vs 505(b)(2) pathway

505(b)(1) is the applicable route. A 505(b)(2) application relies on investigations not conducted by the applicant - typically the findings for an already-approved drug. No LpxC inhibitor is approved in the US (see 86), so there is no prior finding about this drug class to rely on, and no approved product whose labelling could be amended. A full NDA with the applicant's own preclinical and clinical programme is required.

*Confidence: assessment - the reasoning is stated so it can be checked; the guidance citation is verified*  
*Citation: FDA-2013-D-0744*

### Task 82 - IND-enabling study requirements

The standard set is: GLP repeat-dose toxicology in two species, the genotoxicity battery, safety pharmacology, ADMET, CMC with impurity and stability data, and a phase 1 protocol, assembled under the antibacterial guidance. The table in this file maps each requirement against what this platform actually holds - and the answer is that six of eight are absent, not thin. That mapping is the useful part of this task: it is the gap list a sponsor would receive, derived from its own evidence rather than from a template.

*Confidence: assessment*  
*Citation: FDA-2013-D-0744*

### Task 83 - QIDP designation justification (GAIN Act)

QIDP designation turns on the product treating a serious or life-threatening infection and satisfying at least one of: new mechanism of action, no existing therapy, or activity against a resistant pathogen. An LpxC inhibitor acts on lipid A biosynthesis, a step no approved antibiotic targets, so the new-mechanism limb is the strongest argument. The claim is an assessment: the designation is FDA's to grant and the qualifying criteria should be checked against the statute before submission.

*Confidence: assessment with verified guidance existence (FDA-2017-D-7001)*  
*Citation: FDA-2017-D-7001*

### Task 84 - EMA requirements

UNVERIFIED-OFFLINE: the EMA guideline for bacterial infection products is known to exist but was not fetched, so nothing is quoted from it and no timeline is asserted.

*Confidence: refused*

### Task 85 - orphan drug designation

Unlikely to apply. Orphan designation requires the target population to fall below the statutory prevalence threshold; a broad-spectrum intravenous antibiotic addresses a population far above it. Would only become arguable for a deliberately narrow indication (e.g. a single resistant organism in a small population).

*Confidence: assessment - the prevalence threshold itself is marked UNVERIFIED-OFFLINE*

### Task 86 - global regulatory landscape for LpxC inhibitors

No LpxC inhibitor is approved, which is inferred from the absence of any such product in the data this platform holds, not from a regulatory database query. Treat as a hypothesis to confirm against FDA/EMA approval listings before any document relies on it.

*Confidence: UNVERIFIED-OFFLINE*

### Task 87 - patent landscape

DEFERRED. No patent corpus was obtained: Google Patents has no bulk export without a key and Espacenet needs a query harness. Writing a landscape from memory would manufacture the citations the task exists to produce.

*Confidence: refused*

### Task 88 - freedom to operate

DEFERRED with 87 - FTO is a legal opinion built on claim analysis, not something an agent should simulate.

*Confidence: refused*

### Task 89 - regulatory risk assessment

The dominant risks are evidence risks, and they are measurable from this platform's own artifacts: (1) no in-vivo efficacy at all; (2) no GLP toxicology; (3) binding evidence is a docking score, which on this platform has previously differed from experiment by 13.8 A RMSD and 17.4 kcal/mol; (4) the DILI engine failed its control test and is refused; (5) ADME rests on stated assumptions, not measured PK. Any IND built on the current evidence base would be refused for insufficiency of the preclinical package rather than for a safety finding.

*Confidence: assessment grounded in measured artifacts*

### Task 90 - guidance compilation

Three documents verified with docket numbers on 2026-11-28; one attempted citation failed (404) and is recorded; the rest are marked unverified rather than listed for appearance.

*Confidence: assessment*

## What the evidence base actually contains

This is the part of a regulatory review that cannot be argued around: the table below maps each IND requirement to what this platform holds.

| requirement | platform has | regulator asks for | gap |
|---|---|---|---|
| primary pharmacology (MIC, spectrum) | ESKAPE spectrum, 6 organisms, Kd-based | MIC50/90 across >=100 clinical isolates (task 92) | **YES** |
| efficacy in vivo | none - task 98 is a protocol only | dose-ranging efficacy in >=1 infection model | **YES - total** |
| safety pharmacology | predicted hERG for 2 leads (model, not assay) | GLP hERG + ICH S7A/S7B panel | **YES** |
| genotoxicity | Tox21 SR-p53/SR-ATAD5 proxies only; Ames ABSENT | OECD 471/487 or ICH S2 battery | **YES** |
| ADME/PK | one-compartment model on stated assumptions | measured plasma PK, mass balance | **YES** |
| CMC | none | drug substance/product, stability, impurity profile | **YES - total** |
| DILI evaluation | unvalidated FAERS engine (refused) + Tox21 proxies | premarketing hepatic assessment per FDA-2008-D-0128 | **YES** |
| target validation | LpxC pathway mapped to 14 UniProt entries; conservation across 500 sequences | target rationale, resistance frequency | **PARTIAL** |

**7 of 8 requirements are unmet**, one is partial, and none is satisfied at the standard a submission requires.

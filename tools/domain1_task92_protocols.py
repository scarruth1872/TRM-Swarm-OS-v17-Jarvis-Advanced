#!/usr/bin/env python3
"""Tasks 92-99 — wet-lab protocols, generated as structured artifacts rather than prose.

Each protocol carries: objective, strain/organism set, method, controls, endpoints and **acceptance criteria** — the
last one is what makes a protocol auditable. References are cited by designation only (CLSI M07-A10, M26-A, M100,
M45-A3); those documents are not on this machine, and the protocols say so rather than quoting them.

Task 91 (the CLSI M07-A10 base method) is already recorded in wet_lab_bridge_package.json and is not regenerated here.
"""
import json, sys, time
from pathlib import Path

ROOT = Path("F:/Development sites/TRM-Swarm-OS-v2")
OUT_J = ROOT / "evidence/domain1_task92_protocols.json"
OUT_M = ROOT / "docs/DOMAIN-1-WETLAB-PROTOCOLS.md"

LEAD = "TRM-ABX-220"
REF = ("References are cited by designation only. CLSI M07-A10, M26-A, M100 and M45-A3 are not present on this "
       "machine; obtain the current editions before executing. Nothing in this file quotes their text.")

PROTOCOLS = [
    {
        "task": "92", "title": "MIC panel design - 100 clinical strains",
        "objective": "Determine MIC distribution for TRM-ABX-220 across a 100-strain panel and compare against "
                     "class comparators.",
        "panel": {
            "size": 100,
            "composition": {"ESKAPE species": 60, "additional Enterobacterales": 25,
                            "non-fermenters (P. aeruginosa, A. baumannii)": 15},
            "per_species_min": 8,
            "required_genotypes": "include at least 5 NDM-1, 5 KPC-2, 5 OXA-48-like, 5 mcr-1 positive isolates so the "
                                  "panel can detect cross-resistance rather than only measure susceptibility",
            "provenance": "each isolate needs a source, date, country and a genome or at minimum an antibiogram; an "
                          "unlabelled isolate makes the MIC uninterpretable",
        },
        "method": "CLSI M07-A10 broth microdilution, cation-adjusted Mueller-Hinton II, 96-well, 2-fold dilution "
                  "series 0.06-64 mg/L, inoculum 5x10^5 CFU/mL, 35 C 18-24 h (non-fermenters 20-24 h).",
        "controls": {"positive": "ciprofloxacin and meropenem on every plate (expected ATCC 25922 within range)",
                     "negative": "medium-only wells; DMSO vehicle <=1% v/v",
                     "reference_strains": ["E. coli ATCC 25922", "P. aeruginosa ATCC 27853", "E. coli ATCC 35218"]},
        "endpoints": ["MIC50", "MIC90", "range", "percent susceptible at the proposed breakpoint"],
        "acceptance": [
            "reference strain MICs inside CLSI published ranges, otherwise the run is void",
            ">=90% of wells readable with no trailing endpoints (skip wells are failures, not ties)",
            "vehicle at the highest concentration used must not inhibit growth",
        ],
        "status": "READY - design complete, no isolates tested",
    },
    {
        "task": "93", "title": "Time-kill assay",
        "objective": "Distinguish bactericidal from bacteriostatic action and measure kill rate at multiples of MIC.",
        "method": "Broth macrodilution, 10 mL, starting inoculum 5x10^5-1x10^6 CFU/mL. Concentrations 0.5x, 1x, 2x, "
                  "4x, 8x MIC. Sample 0, 1, 2, 4, 6, 8, 24 h; plate serial 10-fold dilutions in duplicate; count "
                  "30-300 colonies.",
        "controls": {"positive": "inoculum-only growth control (must reach >=1x10^8 CFU/mL by 24 h)",
                     "sterility": "medium-only tube"},
        "endpoints": ["log10 CFU/mL vs time", "delta log10 at 24 h", "time to 3-log10 reduction"],
        "acceptance": [
            "growth control reaches >=1x10^8 CFU/mL, else the assay cannot show kill",
            ">=3-log10 reduction at 24 h = bactericidal; less = bacteriostatic (state the criterion used)",
            "carryover: the highest tested concentration must be plated to confirm no drug carryover artefact",
        ],
        "status": "READY",
    },
    {
        "task": "94", "title": "Resistance development study",
        "objective": "Measure whether resistance emerges under sub-inhibitory selection and at what fitness cost.",
        "method": "Serial passage at 0.5x MIC in 1 mL, 24 h per passage, 20 passages, 3 independent lineages. MIC "
                  "re-measured every 5 passages. Resistant isolates stocked at passage 20 and whole-genome sequenced "
                  "alongside their ancestor.",
        "controls": {"positive": "ciprofloxacin arm, which is known to select resistance rapidly",
                     "negative": "drug-free passaged lineage (no MIC drift expected)"},
        "endpoints": ["MIC fold-change per lineage", "number of passages to >4x MIC",
                      "mutation list vs ancestor (lpxC, lpxA/D, efflux regulators)"],
        "acceptance": [
            "drug-free lineage MIC changes <=2-fold, else the passaging itself is selecting",
            "each lineage sequenced: an MIC shift without a genotype is not a mechanism",
            "report all three lineages, not the fastest",
        ],
        "status": "READY",
    },
    {
        "task": "95", "title": "Cytotoxicity assay in mammalian cells",
        "objective": "Establish the in-vitro therapeutic index against the bacterial MIC.",
        "method": "HepG2 and HEK293, 96-well, 5x10^3 cells/well, 24 h attachment, 8-point 3-fold dilution from 256 uM, "
                  "72 h exposure, ATP-based viability (CellTiter-Glo) in triplicate.",
        "controls": {"positive": "staurosporine (must give CC50 < 1 uM)",
                     "negative": "vehicle-only and medium-only"},
        "endpoints": ["CC50 per cell line", "selectivity index = CC50 / MIC90"],
        "acceptance": [
            "Z-factor >= 0.5 for the plate, else the readout is not separating live from dead",
            "vehicle control viability >=90%",
            "report CC50 with its 95% interval, and the index against the measured MIC90, not an assumed one",
        ],
        "status": "READY",
    },
    {
        "task": "96", "title": "Synergy testing (checkerboard)",
        "objective": "Test combination activity against existing antibiotics and quantify interaction.",
        "method": "96-well checkerboard, 8x8 dilution matrix, partner agents: meropenem, colistin, ciprofloxacin, "
                  "amikacin. Fractional inhibitory concentration index per well pair.",
        "controls": {"positive": "known synergistic pair (meropenem + colistin on a susceptible isolate)",
                     "negative": "each agent alone on the same plate"},
        "endpoints": ["FICI per combination", "isobologram", "best combination ratio"],
        "acceptance": [
            "FICI <=0.5 synergy, 0.5-4 indifference, >4 antagonism - state the bands used",
            "a synergy claim needs >=3 independent runs; a single plate is a hypothesis",
            "antagonism must be reported, not omitted",
        ],
        "status": "READY",
    },
    {
        "task": "97", "title": "Biofilm eradication assay",
        "objective": "Measure activity against preformed biofilm, where planktonic MIC does not apply.",
        "method": "Calgary biofilm device or 96-well peg lid, 20 h biofilm formation, wash, expose 24 h to 8-point "
                  "dilution, viability by resazurin or CFU after sonication.",
        "controls": {"positive": "untreated biofilm (must retain >=1x10^6 CFU/peg)",
                     "negative": "sterile medium pegs"},
        "endpoints": ["MBEC (minimum biofilm eradication concentration)", "log10 reduction vs untreated"],
        "acceptance": [
            "untreated biofilm biomass/viability above the detection floor, or eradication cannot be claimed",
            "MBEC reported separately from MIC - conflating them is the commonest error in this assay",
            "confirm biofilm phenotype (crystal violet) on the same batch",
        ],
        "status": "READY",
    },
    {
        "task": "98", "title": "In vivo efficacy - mouse thigh infection model",
        "objective": "Establish dose-response and PK/PD index in a neutropenic murine model.",
        "method": "CD-1 mice, cyclophosphamide-induced neutropenia, 10^6 CFU thigh inoculum, treatment start 2 h "
                  "post-infection, 4 dose levels x 3 dosing intervals, 6 animals/group, harvest at 24 h.",
        "controls": {"positive": "meropenem at a published effective dose",
                     "negative": "vehicle-treated infected group (must grow >=1 log10 vs inoculum)"},
        "endpoints": ["delta log10 CFU/thigh vs 0 h controls", "dose-response ED50",
                      "PK/PD index (fAUC/MIC, fCmax/MIC or fT>MIC)"],
        "acceptance": [
            "ethics approval and ARRIVE reporting before execution; no protocol substitutes for approval",
            "vehicle group grows, else the inoculum or the model failed",
            ">=6 animals/group; fewer cannot support a dose-response",
        ],
        "status": "READY - requires IACUC/ethics approval; not executable by an agent",
    },
    {
        "task": "99", "title": "PK sampling protocol (animals)",
        "objective": "Define the sampling schedule that supports the PK/PD index above.",
        "method": "Serial microsampling (<=25 uL) from 3 mice per timepoint (destructive) or jugular cannulation; "
                  "8-10 timepoints spanning >=3 half-lives; IV and oral arms.",
        "controls": {"blank": "plasma from untreated animals for matrix calibration",
                     "qc": "spiked QC samples at low/mid/high in each batch"},
        "endpoints": ["Cmax, Tmax, AUC0-t, AUC0-inf, t1/2, CL, Vd per route"],
        "acceptance": [
            "timepoints must span >=3 half-lives or AUC0-inf is not estimable",
            "QC accuracy 85-115% and precision <=15%, or the bioanalytical run is rejected",
            "report the sampling schedule used, not an idealised one",
        ],
        "status": "READY",
    },
]


def main():
    payload = {
        "protocol": "DOMAIN1_TASKS92_99_WETLAB",
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "lead_id": LEAD,
        "base_method": "CLSI M07-A10, recorded in wet_lab_bridge_package.json (task 91, not regenerated)",
        "reference_note": REF,
        "protocols": PROTOCOLS,
        "coverage": {"tasks": [p["task"] for p in PROTOCOLS], "count": len(PROTOCOLS),
                     "executable_without_lab": False,
                     "note": "these are designs with acceptance criteria; none has been executed and no biological "
                             "result is claimed"},
        "tasks_not_covered": {
            "98_blocker": "in-vivo work needs ethics approval and animals - an agent cannot execute it",
            "100": "outreach package already exists (WET_LAB_OUTREACH_PACKAGE.md) and is not regenerated",
        },
    }
    OUT_J.write_text(json.dumps(payload, indent=1), encoding="utf-8")

    md = ["# Domain 1 - wet-lab protocols (tasks 92-99)", "",
          f"Generated {payload['generated']} for {LEAD}.", "",
          f"> {REF}", "",
          "Task 91 (the CLSI M07-A10 base method) is already recorded in `wet_lab_bridge_package.json` and is not "
          "repeated here. Nothing below has been executed: these are designs with acceptance criteria, not results.", ""]
    for p in PROTOCOLS:
        md.append(f"## Task {p['task']} - {p['title']}")
        md.append("")
        md.append(f"**Objective.** {p['objective']}")
        md.append("")
        if "panel" in p:
            md.append("**Panel.**")
            md.append("")
            for k, v in p["panel"].items():
                if isinstance(v, dict):
                    md.append(f"- {k}: " + "; ".join(f"{kk} {vv}" for kk, vv in v.items()))
                else:
                    md.append(f"- {k}: {v}")
            md.append("")
        md.append(f"**Method.** {p['method']}")
        md.append("")
        md.append("**Controls.**")
        md.append("")
        for k, v in p["controls"].items():
            md.append(f"- {k}: {v if isinstance(v, str) else ', '.join(v)}")
        md.append("")
        md.append(f"**Endpoints.** {', '.join(p['endpoints'])}")
        md.append("")
        md.append("**Acceptance criteria** (what makes a run valid):")
        md.append("")
        for a in p["acceptance"]:
            md.append(f"1. {a}")
        md.append("")
        md.append(f"**Status.** {p['status']}")
        md.append("")
    OUT_M.write_text("\n".join(md), encoding="utf-8")
    print(f"wrote {OUT_J.name} and {OUT_M.name} ({len(md)} lines)")
    for p in PROTOCOLS:
        print(f"  task {p['task']}: {p['title']} | {len(p['acceptance'])} acceptance criteria")
    return 0


if __name__ == "__main__":
    sys.exit(main())

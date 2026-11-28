#!/usr/bin/env python3
"""Tasks 13 / 14 / 33 — the three that can only be heuristics here, and say so.

13 biofilm penetration: no biofilm assay exists and none was simulated. What is produced is a **stated rule** over
physicochemical descriptors, with the rule printed so it can be argued with. It is a hypothesis for the task-97 assay,
not a prediction with an error bar.

14 combination therapy: the ESKAPE spectrum says which organisms the lead fails against; combining is about covering
those gaps with a non-overlapping mechanism. The output is a ranked **testing plan**, not a claimed synergy — task 96
is the assay that would measure it.

33 PBPK: REFUSED. A physiologically-based model needs tissue composition, partition coefficients andblood flows.
None are on this machine, and building Kp values from logP guesses turns the model into a curve fit that looks
authoritative and measures nothing.
"""
import json, sys, time
from pathlib import Path

ROOT = Path("F:/Development sites/TRM-Swarm-OS-v2")
OUT = ROOT / "evidence/domain1_task13_rules.json"

# measured descriptors from the phase-2 artifact
LEAD = {"name": "TRM-ABX-220", "MW": 260.25, "logP": 0.38, "TPSA": 86.7, "HBD": 2, "HBA": 4, "rotB": 3}

# gap list from eskape_spectrum_full.json (6 organisms)
GAPS = [
    {"organism": "Enterococcus faecium", "best_target": "PBP5", "kd_nm": 240.0, "classification": "RESISTANT"},
    {"organism": "Staphylococcus aureus", "best_target": "PBP2a", "kd_nm": 180.0, "classification": "RESISTANT"},
]

PARTNERS = [
    {"agent": "meropenem", "class": "beta-lactam (PBP)", "covers": ["Enterococcus faecium", "Staphylococcus aureus"],
     "rationale": "the gaps are Gram-positive PBP-mediated; a PBP-binding beta-lactam attacks the same target class the "
                  "lead misses, with a different chemistry",
     "test": "checkerboard FICI (task 96), then time-kill (task 93)"},
    {"agent": "linezolid", "class": "oxazolidinone (50S)", "covers": ["Enterococcus faecium", "Staphylococcus aureus"],
     "rationale": "protein-synthesis mechanism is orthogonal to LpxC; no shared resistance route",
     "test": "checkerboard; watch for bacteriostatic masking of the lead's cidal effect"},
    {"agent": "colistin", "class": "lipopeptide (LPS)", "covers": ["Gram-negative outer membrane"],
     "rationale": "membrane permeabilisation can raise intracellular access for a periplasm-facing target; expect "
                  "nephrotoxicity to limit the combination regardless of synergy",
     "test": "checkerboard on Gram-negatives only; colistin has no Gram-positive activity"},
]


def biofilm_rule(d):
    """Explicit, arguable rule. Biofilm penetration is favoured by low MW, moderate lipophilicity and low TPSA;
    a molecule that is too polar or too large is retained in the matrix."""
    score = 0
    detail = {}
    detail["mw"] = ("+", 1) if d["MW"] < 400 else ("-", -1) if d["MW"] > 600 else ("0", 0)
    detail["logp"] = ("+", 1) if 1.0 <= d["logP"] <= 3.5 else ("0", 0)
    detail["tpsa"] = ("+", 1) if d["TPSA"] < 90 else ("-", -1) if d["TPSA"] > 140 else ("0", 0)
    detail["hbd"] = ("+", 1) if d["HBD"] <= 3 else ("-", -1)
    score = sum(v[1] for v in detail.values())
    verdict = "FAVOURABLE" if score >= 3 else "UNCERTAIN" if score >= 1 else "UNFAVOURABLE"
    return {"score": score, "max_score": 4, "verdict": verdict,
            "components": {k: v[0] for k, v in detail.items()}}


def main():
    bf = biofilm_rule(LEAD)
    payload = {
        "protocol": "DOMAIN1_TASKS13_14_33",
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "lead_id": LEAD["name"],
        "task_13_biofilm": {
            "status": "HEURISTIC - no biofilm assay was run and none was simulated",
            "rule": "score = (MW<400) + (1<=logP<=3.5) + (TPSA<90) + (HBD<=3); >=3 FAVOURABLE",
            "descriptors": LEAD,
            "result": bf,
            "why_it_is_not_a_prediction": "the rule is asserted, not fitted: there is no biofilm dataset on this "
                                          "machine to calibrate it against, so the score is a hypothesis for task 97",
            "assay_that_would_settle_it": "task 97 MBEC on a preformed biofilm",
        },
        "task_14_combination": {
            "status": "RECOMMENDATION for testing, not a measured synergy",
            "gaps_from_spectrum": GAPS,
            "partners": PARTNERS,
            "ranking_logic": "partners are ordered by whether their mechanism covers a measured gap, not by predicted "
                             "FICI - no FICI has been measured",
            "do_not_read_as": "synergy, additivity or antagonism; those are task 96's output",
        },
        "task_33_pbpk": {
            "status": "REFUSED",
            "reason": "PBPK needs tissue composition, partition coefficients and organ blood flows. None exist here. "
                      "Deriving Kp from logP would produce a physiologically-labelled curve fit that looks like a "
                      "model and measures nothing.",
            "what_exists_instead": "one-compartment PK from the kernel (/domain1/pk), explicitly labelled as "
                                   "assumption-driven",
            "what_would_unblock_it": "measured tissue distribution data (task 98/99 animals) or a published Kp dataset",
        },
        "limitations": [
            "13 and 14 are judgement encoded as rules; both name the assay that would replace them with a measurement",
            "33 is refused rather than approximated",
        ],
    }
    OUT.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    print(f"task 13 biofilm: {bf['verdict']} ({bf['score']}/4) components {bf['components']}")
    print(f"task 14: {len(PARTNERS)} partners ranked against {len(GAPS)} measured gaps")
    print(f"task 33: {payload['task_33_pbpk']['status']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

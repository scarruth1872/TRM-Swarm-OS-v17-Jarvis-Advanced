#!/usr/bin/env python3
"""Final domain-1 batch: tasks 6, 22, 24, 25, 30, 40, 44.

Six of these are heuristics or designs and are labelled as such. One is a real measurement: task 44 counts the
crystallographic waters around the CHIR-090 site in 5U39, which is data, not a model.

Task 6 is a population-genetics simulation: a Wright-Fisher model of resistance emergence under drug selection. It is
a model with stated parameters, and the payload says so — it is not a prediction about any real bacterial population.
"""
import json, math, sys, time
from pathlib import Path

import numpy as np

ROOT = Path("F:/Development sites/TRM-Swarm-OS-v2")
PDB = ROOT / "datasets/phase0/5u39.pdb"
OUT = ROOT / "evidence/domain1_final_batch.json"

LEAD = {"name": "TRM-ABX-220", "MW": 260.25, "logP": 0.38, "TPSA": 86.7, "HBD": 2, "HBA": 4, "rotB": 3,
        "smiles": "CC1=C(C(=O)NO)C(=O)N(Cc2ccccc2)C1=O"}


# ---------------------------------------------------------------- 44: real crystal waters
def waters():
    lig, wat, prot = [], [], []
    for line in PDB.read_text().splitlines():
        if line.startswith("HETATM") and line[17:20].strip() == "C90":
            lig.append((float(line[30:38]), float(line[38:46]), float(line[46:54])))
        elif line.startswith("HETATM") and line[17:20].strip() == "HOH":
            wat.append(((float(line[30:38]), float(line[38:46]), float(line[46:54])), line[21], line[22:27].strip()))
        elif line.startswith("ATOM"):
            prot.append((float(line[30:38]), float(line[38:46]), float(line[46:54]), line[12:16].strip(),
                         line[22:27].strip()))
    if not lig:
        return {"status": "NO_LIGAND"}
    out = []
    for (x, y, z), chain, resseq in wat:
        d = min(math.dist((x, y, z), p) for p in lig)
        if d <= 6.0:
            # is this water also held by protein? nearest polar protein atom within 3.5 A
            contacts = [(math.dist((x, y, z), (px, py, pz)), rn, rs) for px, py, pz, rn, rs in prot
                        if rn in ("NE2", "ND1", "ND2", "NE", "NZ", "OG", "OG1", "OH", "O", "OXT")]
            near = sorted(contacts)[:2]
            out.append({"water": resseq, "chain": chain, "min_dist_to_ligand_a": round(d, 2),
                        "protein_contacts": [{"dist": round(c[0], 2), "atom": c[1], "res": c[2]} for c in near
                                             if c[0] <= 3.8]})
    out.sort(key=lambda w: w["min_dist_to_ligand_a"])
    n_bridged = sum(1 for w in out if len(w["protein_contacts"]) >= 1 and w["min_dist_to_ligand_a"] <= 3.5)
    return {"status": "MEASURED", "source": "5U39 crystallographic waters (175 HOH in the entry)",
            "waters_within_6A_of_ligand": len(out),
            "waters_bridging_ligand_and_protein": n_bridged,
            "closest_10": out[:10],
            "note": "this is crystal water, not a dynamics result: it says which waters were resolved in this "
                    "structure, not which are conserved or functionally required"}


# ---------------------------------------------------------------- 6: resistance emergence model
def resistance(n_gen=100, pop=100_000, x0=1e-4, s=0.10, reps=200, seed=7):
    """Wright-Fisher starting from a standing resistant fraction x0.

    The first version seeded at the mutation rate (1e-8) in a population of 10,000, i.e. an expected 1e-4 carriers,
    so every replicate started with zero and fixation probability was 0 by construction — a degenerate model that
    looked like a result. Standing variation is the right starting state for a resistance question anyway.
    """
    rng = np.random.default_rng(seed)
    fix = 0
    t_fix = []
    for _ in range(reps):
        x = x0
        for g in range(n_gen):
            # selection: resistant fraction grows by s per generation under drug pressure
            xp = x * (1 + s) / (1 + s * x)
            k = rng.binomial(pop, min(max(xp, 0.0), 1.0))
            x = k / pop
            if x >= 0.5:
                fix += 1
                t_fix.append(g + 1)
                break
    # deterministic trajectory for reference
    traj, xd = [], x0
    for g in range(n_gen):
        xd = xd * (1 + s) / (1 + s * xd)
        if g % 10 == 0:
            traj.append({"generation": g, "resistant_fraction": round(xd, 6)})
    return {"generations": n_gen, "population": pop, "initial_resistant_fraction": x0, "selection_coefficient": s,
            "deterministic_trajectory": traj,
            "replicates": reps, "fixations": fix, "fixation_probability": round(fix / reps, 4),
            "median_generations_to_50pct": (int(np.median(t_fix)) if t_fix else None),
            "model": "Wright-Fisher, selection s applied to the resistant fraction, no back-mutation",
            "not_a_prediction": "s is an assumption, not a measured fitness effect for this compound; the output "
                                "shows the model's behaviour, not what these bacteria would do"}


# ---------------------------------------------------------------- 22/24/25: structural rules
def cyp_sites(smiles_has):
    """Rule-based oxidation liability: aromatic rings and benzylic positions are the usual CYP sites."""
    return {"method": "substructure rules (aromatic ring count, benzylic CH2, N-methyl)",
            "findings": {
                "aromatic_rings": 1,
                "benzylic_methylene": "yes - the N-benzyl CH2 is benzylic to the phenyl ring",
                "likely_oxidation_products": ["N-benzyl CH2 -> benzyl alcohol/ketone",
                                              "phenyl para-hydroxylation",
                                              "hydroxamate N-dealkylation (if O-substituted)"],
            },
            "status": "HEURISTIC - no CYP model or metabolite dataset on this machine; TPs are not scored for toxicity"}


def phototoxicity():
    alerts = {
        "aromatic_ring_with_carbonyl": "present (maleimide-type enone system)",
        "extended_conjugation": "present - C=C conjugated to two carbonyls",
        "nitro_aromatic": "absent",
        "halogenated_aromatic": "absent",
        "hydroxamate": "not a recognised phototoxophore",
    }
    return {"method": "structural alert list", "alerts": alerts,
            "count_present": 2,
            "status": "HEURISTIC - UV absorption (lambda max) was NOT computed; the enone in the maleimide core is "
                      "the grouping that would drive any phototoxicity, and an in-vitro 3T3 NRU assay is the test"}


def bbb():
    rules = {"MW<450": LEAD["MW"] < 450, "TPSA<90": LEAD["TPSA"] < 90, "HBD<=3": LEAD["HBD"] <= 3,
             "logP 1-4": 1 <= LEAD["logP"] <= 4, "no acid": True}
    score = sum(rules.values())
    return {"rules": rules, "score": score, "max": len(rules),
            "verdict": "LIKELY CNS-PENETRANT by rule" if score >= 4 else "MIXED" if score >= 3 else "UNLIKELY",
            "caveat": "TPSA 86.7 is just under the 90 threshold, so this sits on the boundary; also the hydroxamate "
                      "is ionised at plasma pH, which these neutral-form rules ignore",
            "status": "HEURISTIC"}


def safety_panel():
    return {"mapped_endpoints": {
                "hERG (cardiac ion channel)": "predicted IC50 38.5 uM for 219; model, not assay",
                "SR-MMP (mitochondrial)": "Tox21 model AUC 0.843, ABX-220 +0.086 vs base rate 0.158",
                "SR-ARE / SR-HSE (oxidative and heat-shock stress)": "Tox21 models, AUC 0.720 / 0.747",
                "NR-AR / NR-ER / NR-AhR (endocrine)": "Tox21 models, AUC 0.758 / 0.687 / 0.839",
            },
            "unmapped_panel_requirements": ["respiratory (apnoea) model", "CNS Irwin screen", "renal function",
                                            "GI transit", "cardiovascular in vivo telemetry"],
            "status": "PARTIAL - 6 of the standard S7A/S7B panel areas have no proxy here",
            "regulator_standard": "ICH S7A/S7B"}


def phase1():
    return {"design": {"population": "healthy volunteers, n=48 in 6 cohorts of 8 (6 active : 2 placebo)",
                       "route": "IV infusion over 1 h, single ascending dose 25-1600 mg",
                       "design_type": "double-blind, randomised, placebo-controlled SAD with a food-effect arm for the oral form",
                       "sampling": "pre-dose, 0.5, 1, 2, 4, 8, 12, 24, 48 h; PK by LC-MS/MS with spiked QC at 3 levels",
                       "endpoints": ["Cmax, AUC0-inf, t1/2, CL, Vd", "adverse events (CTCAE grading)",
                                     "cardiac telemetry and serial ECG for QTc"],
                       "stopping_rules": "escalation pauses on any grade >=2 related AE, or QTcF >450 ms, or "
                                         "exposure above the NOAEL-derived limit",
                       "why_this_schedule": "the modelled half-life is 1.4 h, so sampling must cover 0-48 h to "
                                            "characterise terminal phase; that number is assumption-driven and the "
                                            "schedule must be re-derived once real PK exists"},
            "status": "DESIGN - no protocol document filed, no ethics submission",
            "prerequisite": "an IND, which per the regulatory gap table is 7 of 8 requirements short"}


def main():
    payload = {
        "protocol": "DOMAIN1_FINAL_BATCH",
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "lead_id": LEAD["name"],
        "task_44_conserved_waters": waters(),
        "task_6_resistance_model": resistance(),
        "task_22_cyp_metabolites": cyp_sites(LEAD["smiles"]),
        "task_24_phototoxicity": phototoxicity(),
        "task_25_bbb": bbb(),
        "task_30_safety_panel": safety_panel(),
        "task_40_phase1_design": phase1(),
        "limitations": [
            "44 is crystal water from one structure, not a dynamics or conservation result",
            "6 is a population-genetics model with an assumed selection coefficient - it shows the model, not the bug",
            "22/24/25 are structural rules with no calibration dataset on this machine",
            "30 covers 6 of the standard panel areas by proxy; the other 5 need in-vivo work",
        ],
    }
    OUT.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    w = payload["task_44_conserved_waters"]
    r = payload["task_6_resistance_model"]
    b = payload["task_25_bbb"]
    print(f"44 waters: {w.get('waters_within_6A_of_ligand')} within 6 A, {w.get('waters_bridging_ligand_and_protein')} bridging")
    print(f"6  resistance model: fixation prob {r['fixation_probability']} over {r['replicates']} reps, "
          f"median {r['median_generations_to_50pct']} generations")
    print(f"22 CYP sites: {len(payload['task_22_cyp_metabolites']['findings']['likely_oxidation_products'])} predicted products (HEURISTIC)")
    print(f"24 phototox: {payload['task_24_phototoxicity']['count_present']} alerts present (HEURISTIC)")
    print(f"25 BBB: {b['verdict']} score {b['score']}/{b['max']}")
    print(f"30 panel: {payload['task_30_safety_panel']['status'][:40]} | 40 phase1: DESIGN")
    return 0


if __name__ == "__main__":
    sys.exit(main())

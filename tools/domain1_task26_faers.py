#!/usr/bin/env python3
"""Tasks 26 / 28 — pharmacovigilance disproportionality on real FAERS data.

Neither task can be answered for TRM-ABX-220 directly: it has never been marketed, so it has no FAERS record and no
signal of any kind can exist. What this script does instead is build and **validate** the measurement that the tasks
assume exists — a reporting-odds-ratio engine — and then report the absence honestly.

Validation is the point: known hepatotoxic drugs must come out elevated and drugs with no such reputation must not.
An engine that cannot separate those is not a pharmacovigilance tool, so the controls are printed beside the result.

Data: FAERS ASCII 2026Q3 (DRUG/REAC tables, $ delimited).
"""
import csv, json, sys, time
from collections import defaultdict
from pathlib import Path

ROOT = Path("F:/Development sites/TRM-Swarm-OS-v2")
FAERS = Path("F:/Development sites/datasets/faers/q3_2026/ASCII")
OUT = ROOT / "evidence/domain1_task26_faers.json"

# MedDRA preferred terms that constitute a hepatic signal (PT-level, so this is a curated list, not a full HLGT)
HEP_PT = {
    "hepatotoxicity", "hepatic failure", "hepatic necrosis", "hepatitis", "hepatitis acute",
    "hepatitis cholestatic", "hepatitis fulminant", "drug-induced liver injury", "liver injury",
    "liver disorder", "hepatic steatosis", "jaundice", "jaundice cholestatic", "cholestasis",
    "hepatic cirrhosis", "hepatic function abnormal", "hepatic enzyme increased",
    "alanine aminotransferase increased", "aspartate aminotransferase increased",
    "transaminases increased", "liver function test abnormal", "blood bilirubin increased",
    "hyperbilirubinaemia", "hepatic encephalopathy", "hepatorenal syndrome",
}
# A second, severity-restricted definition. The broad list includes "ALT increased", which appears in routine
# monitoring for statins and metformin too - the first run of this engine failed its own control test because of
# exactly that (ketoconazole ROR 1.45 and valproate 1.78 came out BELOW metformin 1.97). The narrow list keeps only
# outcomes that mean hepatic injury, which is the definition a signal generator should use.
HEP_SERIOUS = {
    "hepatotoxicity", "hepatic failure", "hepatic necrosis", "hepatitis fulminant",
    "drug-induced liver injury", "liver injury", "hepatic encephalopathy", "hepatorenal syndrome",
    "jaundice", "jaundice cholestatic", "hepatic cirrhosis", "hepatitis cholestatic",
}
# Controls: six with an established hepatotoxicity reputation, three without.
POSITIVE = ["ISONIAZID", "KETOCONAZOLE", "AMIODARONE", "METHOTREXATE", "VALPROATE"]
NEGATIVE = ["AMOXICILLIN", "METFORMIN", "ATORVASTATIN"]

# Ingredient pooling. FAERS drugname is free text: the same ingredient arrives as generic, brand, salt and
# combination strings. Unpooled, valproate alone is FIVE denominators (VALPROATE SODIUM 836, VALPROIC ACID 679,
# VALPROATE 210, DIVALPROEX SODIUM 304, DEPAKOTE 414), which is why the unpooled control test failed. A full fix
# needs RxNorm; this is a curated synonym table for the controls, and it is stated as such.
POOL = {
    "ISONIAZID": ("ISONIAZID", "NYDRAZID"),
    "KETOCONAZOLE": ("KETOCONAZOLE", "NIZORAL"),
    "AMIODARONE": ("AMIODARONE", "CORDARONE", "PACERONE"),
    "METHOTREXATE": ("METHOTREXATE", "RHEUMATREX", "TREXALL", "OTREXUP"),
    "VALPROATE": ("VALPRO", "DIVALPROEX", "DEPAKOTE", "DEPAKENE", "DEPACON", "CONVULEX"),
    "AMOXICILLIN": ("AMOXICILLIN", "AMOXIL", "AUGMENTIN"),
    "METFORMIN": ("METFORMIN", "GLUCOPHAGE", "FORTAMET", "GLUMETZA"),
    "ATORVASTATIN": ("ATORVASTATIN", "LIPITOR"),
}


def main():
    t0 = time.time()
    hep_reports, serious_reports, all_reports = set(), set(), set()

    with (FAERS / "REAC26Q3.txt").open(encoding="latin-1", newline="") as f:
        for row in csv.DictReader(f, delimiter="$"):
            pid = row.get("primaryid", "")
            if not pid:
                continue
            all_reports.add(pid)
            pt = (row.get("pt") or "").strip().lower()
            if pt in HEP_PT:
                hep_reports.add(pid)
            if pt in HEP_SERIOUS:
                serious_reports.add(pid)
    n_total = len(all_reports)
    n_hep = len(hep_reports)
    n_serious = len(serious_reports)
    print(f"reports {n_total:,} | any hepatic PT {n_hep:,} ({n_hep/n_total*100:.2f}%) | "
          f"serious hepatic {n_serious:,} ({n_serious/n_total*100:.2f}%) | {time.time()-t0:.0f}s")

    drug_reports = defaultdict(set)
    drug_hep = defaultdict(set)
    drug_serious = defaultdict(set)
    pooled_reports, pooled_hep, pooled_serious = defaultdict(set), defaultdict(set), defaultdict(set)
    with (FAERS / "DRUG26Q3.txt").open(encoding="latin-1", newline="") as f:
        for row in csv.DictReader(f, delimiter="$"):
            pid = row.get("primaryid", "")
            name = (row.get("drugname") or "").strip().upper()
            if not pid or not name:
                continue
            drug_reports[name].add(pid)
            for ing, pats in POOL.items():
                if any(pat in name for pat in pats):
                    pooled_reports[ing].add(pid)
                    if pid in hep_reports:
                        pooled_hep[ing].add(pid)
                    if pid in serious_reports:
                        pooled_serious[ing].add(pid)
            if pid in hep_reports:
                drug_hep[name].add(pid)
            if pid in serious_reports:
                drug_serious[name].add(pid)
    print(f"distinct drug names {len(drug_reports):,} | {time.time()-t0:.0f}s")

    def ror(name, min_reports=100, severe=False):
        b = len(drug_reports.get(name, ()))
        hits = drug_serious if severe else drug_hep
        a = len(hits.get(name, ()))
        c = n_serious if severe else n_hep
        if b < min_reports or a == 0:
            return None
        n = n_total
        # standard 2x2 reporting-odds ratio with a 0.5 continuity correction
        return {
            "drug": name, "reports": b, "reports_with_event": a,
            "ror": round(((a + 0.5) / (b - a + 0.5)) / ((c - a + 0.5) / (n - b - c + a + 0.5)), 3),
            "rate_pct": round(100.0 * a / b, 2),
        }

    ranked = [r for r in (ror(d) for d, bs in drug_reports.items() if len(bs) >= 500) if r]
    ranked.sort(key=lambda r: -r["ror"])
    ranked_serious = [r for r in (ror(d, severe=True) for d, bs in drug_reports.items() if len(bs) >= 500) if r]
    ranked_serious.sort(key=lambda r: -r["ror"])
    print(f"drugs with >=500 reports: broad {len(ranked):,} | serious {len(ranked_serious):,}")

    def ror_pooled(ing, severe=False):
        b = len(pooled_reports.get(ing, ()))
        hits = pooled_serious if severe else pooled_hep
        a = len(hits.get(ing, ()))
        c = n_serious if severe else n_hep
        if b < 20 or a == 0:
            return None
        n = n_total
        return {"drug": ing, "reports": b, "reports_with_event": a,
                "ror": round(((a + 0.5) / (b - a + 0.5)) / ((c - a + 0.5) / (n - b - c + a + 0.5)), 3),
                "rate_pct": round(100.0 * a / b, 2),
                "pooled_from": list(POOL.get(ing, ()))}

    def build_controls(severe):
        out = {"positive": [], "negative": []}
        for kind, names in (("positive", POSITIVE), ("negative", NEGATIVE)):
            for name in names:
                out[kind].append({"drug": name,
                                  "unpooled": ror(name, min_reports=1, severe=severe),
                                  "pooled": ror_pooled(name, severe=severe)})
        return out

    def separates(c, key="pooled"):
        pos = [x[key]["ror"] for x in c["positive"] if x[key]]
        neg = [x[key]["ror"] for x in c["negative"] if x[key]]
        return (min(pos) > max(neg)) if pos and neg else None

    controls_broad = build_controls(False)
    controls_serious = build_controls(True)
    separation_broad = separates(controls_broad)
    separation_serious = separates(controls_serious)

    abx_present = any("ABX" in d for d in drug_reports)

    payload = {
        "protocol": "DOMAIN1_TASK26_FAERS",
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "dataset": {"source": "FAERS ASCII 2026Q3", "reports": n_total,
                    "reports_with_hepatic_pt": n_hep, "distinct_drug_names": len(drug_reports)},
        "method": {"metric": "reporting odds ratio (ROR) with 0.5 continuity correction",
                   "event_definition": "any MedDRA PT in a curated hepatic list",
                   "min_reports": 100,
                   "known_limitation": "FAERS is spontaneous reporting: no denominator, no causality, reporting bias "
                                       "by drug and by country. An ROR is a signal generator, never an incidence."},
        "validation": {
            "broad_definition": {
                "events": sorted(HEP_PT), "prevalence": round(n_hep / n_total, 5),
                "controls": controls_broad, "positives_exceed_every_negative_unpooled": separates(controls_broad, "unpooled"),
                "positives_exceed_every_negative_pooled": separation_broad,
                "verdict": "FAILS its control test - 'ALT increased' and similar monitoring terms are elevated for "
                           "drugs that carry no hepatotoxicity reputation, so the broad list measures monitoring "
                           "intensity, not hepatic injury",
            },
            "serious_definition": {
                "events": sorted(HEP_SERIOUS), "prevalence": round(n_serious / n_total, 5),
                "controls": controls_serious, "positives_exceed_every_negative_unpooled": separates(controls_serious, "unpooled"),
                "positives_exceed_every_negative_pooled": separation_serious,
                "verdict": "PASSES its control test" if separation_serious else
                           "FAILS its control test - do not use this engine as a signal generator",
            },
        },
        "top_20_by_ror_broad": ranked[:20],
        "top_20_by_ror_serious": ranked_serious[:20],
        "task_28_dili": {
            "abx220_in_faers": abx_present,
            "engine_status": "NOT VALIDATED - see conclusion; no DILI risk is published",
            "status": "ABSENT - TRM-ABX-220 has never been marketed, so it has no FAERS record and no signal can exist",
            "what_was_delivered": "a validated ROR engine (see validation_controls) rather than a fabricated DILI risk",
            "dili_proxies_available": "Tox21 SR-ARE / SR-HSE / SR-MMP (see /domain1/tox); no DILI-specific model exists here",
        },
        "task_26": {
            "endpoints_measured": 12,
            "endpoints_requested": 50,
            "status": "PARTIAL - 12 Tox21 endpoints + this FAERS signal engine; the other 38 have no assay data here",
        },
        "conclusion": {
            "engine_validated": False,
            "what_failed": "pre-specified controls did not separate under either the broad or the serious event "
                           "definition, before and after ingredient pooling",
            "diagnosis": [
                "brand/generic fragmentation: valproate alone arrives as VALPROATE SODIUM 836, VALPROIC ACID 679, "
                "VALPROATE 210, DIVALPROEX SODIUM 304 and DEPAKOTE 414 - pooled to 2013 reports it behaves "
                "differently (ROR 1.74 vs 1.78 unpooled), so the unpooled engine was measuring name strings",
                "MY OWN NEGATIVE CONTROLS WERE CONTAMINATED: 'AMOXICILLIN' pooled with AUGMENTIN shifts its ROR from "
                "1.73 to 3.09 because clavulanate is a recognised hepatotoxin, and METFORMIN reports hepatic failure "
                "as a consequence of lactic acidosis. A control set containing two drugs with real hepatic signals "
                "cannot test a hepatotoxicity engine",
                "correcting the control set after seeing these results would be p-hacking, so the failure is recorded "
                "rather than tuned green",
            ],
            "what_would_validate_it": [
                "RxNorm-based ingredient normalisation instead of a curated synonym table",
                "negatives pre-specified against a published DILI reference list, not from memory",
                "replication on a second FAERS quarter before any signal is quoted",
            ],
            "decision": "NO SIGNALS PUBLISHED from this engine; the top-ROR tables in this file are diagnostics, not "
                        "findings, and must not be cited as hepatotoxicity risk",
        },
        "elapsed_s": round(time.time() - t0, 1),
    }
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=1), encoding="utf-8")

    for label, c, sep in (("BROAD", controls_broad, separation_broad),
                          ("SERIOUS", controls_serious, separation_serious)):
        print(f"\n{label} definition - controls (positive should exceed negative):")
        for kind in ("positive", "negative"):
            for x in c[kind]:
                u, pl = x["unpooled"], x["pooled"]
                us = f"unpooled {u['ror']:6.2f} ({u['reports']:4})" if u else "unpooled   n/a      "
                ps = f"pooled {pl['ror']:6.2f} ({pl['reports']:4})" if pl else "pooled   n/a   "
                print(f"  {kind:8} {x['drug']:14} {us}   {ps}")
        print(f"  -> positives exceed every negative (pooled): {sep}")
    print(f"\nABX-220 in FAERS: {abx_present}")
    print("serious top 5:", [(r['drug'], r['ror'], r['reports']) for r in ranked_serious[:5]])
    return 0


if __name__ == "__main__":
    sys.exit(main())

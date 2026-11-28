#!/usr/bin/env python3
"""Tasks 81-90 — regulatory dossier, with every external citation verified or marked unverified.

The citations below were fetched from fda.gov on 2026-11-28 and their docket numbers recorded. One URL (the LPAD
guidance) returned 404 and is recorded as a failed citation rather than quietly dropped. Anything the platform cannot
verify — EMA guideline text, orphan-prevalence statute, patent landscape, competitor pipeline — is marked
UNVERIFIED-OFFLINE and is not presented as established fact.

The assessments are derived from this platform's own measured artifacts, which is the part that is actually
informative: the dossier states what evidence exists and what a regulator would find missing.
"""
import json, sys, time
from pathlib import Path

ROOT = Path("F:/Development sites/TRM-Swarm-OS-v2")
OUT_J = ROOT / "evidence/domain1_task81_regulatory.json"
OUT_M = ROOT / "docs/DOMAIN-1-REGULATORY-DOSSIER.md"

FETCHED = "2026-11-28"

CITATIONS = [
    {"id": "FDA-2013-D-0744", "title": "Antibacterial Therapies for Patients With an Unmet Medical Need for the "
     "Treatment of Serious Bacterial Diseases", "office": "CDER", "verified": True, "fetched": FETCHED,
     "url": "https://www.fda.gov/regulatory-information/search-fda-guidance-documents/antibacterial-therapies-patients-unmet-medical-need-treatment-serious-bacterial-diseases",
     "relevance": "the development pathway this compound would follow (task 81/82)"},
    {"id": "FDA-2008-D-0128", "title": "Drug-Induced Liver Injury: Premarketing Clinical Evaluation",
     "office": "CDER + CBER", "verified": True, "fetched": FETCHED,
     "url": "https://www.fda.gov/regulatory-information/search-fda-guidance-documents/drug-induced-liver-injury-premarketing-clinical-evaluation",
     "relevance": "defines the DILI evaluation a hepatotoxicity claim must satisfy (task 28/89)"},
    {"id": "FDA-2017-D-7001", "title": "Qualified Infectious Disease Product Designation Questions and Answers",
     "office": "CDER", "verified": True, "fetched": FETCHED,
     "url": "https://www.fda.gov/regulatory-information/search-fda-guidance-documents/qualified-infectious-disease-product-designation-questions-and-answers",
     "relevance": "QIDP designation mechanics under the GAIN Act (task 83)"},
]

FAILED_CITATIONS = [
    {"attempted": "Limited Population Pathway for Antibacterial and Antifungal Drugs (LPAD) guidance",
     "url": "https://www.fda.gov/regulatory-information/search-fda-guidance-documents/limited-population-pathway-antibacterial-and-antifungal-drugs",
     "result": "HTTP 404 - page not found at that URL", "fetched": FETCHED,
     "consequence": "LPAD is referred to by name only; no docket or text is cited for it"},
]

UNVERIFIED = [
    "EMA guideline on evaluation of medicinal products for bacterial infections: known to exist, not fetched here",
    "US orphan-drug prevalence threshold and exclusivity terms: statutory, not verified against the statute text here",
    "patent landscape and freedom to operate (tasks 87/88): no patent corpus was obtained - DEFERRED, not attempted",
    "competitor pipeline status for LpxC inhibitors: no pipeline database was queried, so no claim is made",
]

EVIDENCE_TABLE = [
    {"requirement": "primary pharmacology (MIC, spectrum)", "platform_has": "ESKAPE spectrum, 6 organisms, Kd-based",
     "regulator_would_ask_for": "MIC50/90 across >=100 clinical isolates (task 92)", "gap": "YES"},
    {"requirement": "efficacy in vivo", "platform_has": "none - task 98 is a protocol only",
     "regulator_would_ask_for": "dose-ranging efficacy in >=1 infection model", "gap": "YES - total"},
    {"requirement": "safety pharmacology", "platform_has": "predicted hERG for 2 leads (model, not assay)",
     "regulator_would_ask_for": "GLP hERG + ICH S7A/S7B panel", "gap": "YES"},
    {"requirement": "genotoxicity", "platform_has": "Tox21 SR-p53/SR-ATAD5 proxies only; Ames ABSENT",
     "regulator_would_ask_for": "OECD 471/487 or ICH S2 battery", "gap": "YES"},
    {"requirement": "ADME/PK", "platform_has": "one-compartment model on stated assumptions",
     "regulator_would_ask_for": "measured plasma PK, mass balance", "gap": "YES"},
    {"requirement": "CMC", "platform_has": "none", "regulator_would_ask_for": "drug substance/product, stability, "
                                                                              "impurity profile", "gap": "YES - total"},
    {"requirement": "DILI evaluation", "platform_has": "unvalidated FAERS engine (refused) + Tox21 proxies",
     "regulator_would_ask_for": "premarketing hepatic assessment per FDA-2008-D-0128", "gap": "YES"},
    {"requirement": "target validation", "platform_has": "LpxC pathway mapped to 14 UniProt entries; conservation "
                                                          "across 500 sequences",
     "regulator_would_ask_for": "target rationale, resistance frequency", "gap": "PARTIAL"},
]

ASSESSMENTS = {
    "81": {
        "question": "505(b)(1) vs 505(b)(2) pathway",
        "assessment": "505(b)(1) is the applicable route. A 505(b)(2) application relies on investigations not "
                      "conducted by the applicant - typically the findings for an already-approved drug. No LpxC "
                      "inhibitor is approved in the US (see 86), so there is no prior finding about this drug class "
                      "to rely on, and no approved product whose labelling could be amended. A full NDA with the "
                      "applicant's own preclinical and clinical programme is required.",
        "confidence": "assessment - the reasoning is stated so it can be checked; the guidance citation is verified",
        "citation": "FDA-2013-D-0744",
    },
    "82": {
        "question": "IND-enabling study requirements",
        "assessment": "The standard set is: GLP repeat-dose toxicology in two species, the genotoxicity battery, "
                      "safety pharmacology, ADMET, CMC with impurity and stability data, and a phase 1 protocol, "
                      "assembled under the antibacterial guidance. The table in this file maps each requirement "
                      "against what this platform actually holds - and the answer is that six of eight are absent, "
                      "not thin. That mapping is the useful part of this task: it is the gap list a sponsor would "
                      "receive, derived from its own evidence rather than from a template.",
        "evidence_gap_count": sum(1 for r in EVIDENCE_TABLE if r["gap"].startswith("YES")),
        "citation": "FDA-2013-D-0744",
    },
    "83": {
        "question": "QIDP designation justification (GAIN Act)",
        "assessment": "QIDP designation turns on the product treating a serious or life-threatening infection and "
                      "satisfying at least one of: new mechanism of action, no existing therapy, or activity against "
                      "a resistant pathogen. An LpxC inhibitor acts on lipid A biosynthesis, a step no approved "
                      "antibiotic targets, so the new-mechanism limb is the strongest argument. The claim is an "
                      "assessment: the designation is FDA's to grant and the qualifying criteria should be checked "
                      "against the statute before submission.",
        "confidence": "assessment with verified guidance existence (FDA-2017-D-7001)",
        "citation": "FDA-2017-D-7001",
    },
    "84": {"question": "EMA requirements", "assessment": "UNVERIFIED-OFFLINE: the EMA guideline for bacterial "
           "infection products is known to exist but was not fetched, so nothing is quoted from it and no timeline "
           "is asserted.", "confidence": "refused"},
    "85": {"question": "orphan drug designation", "assessment": "Unlikely to apply. Orphan designation requires the "
           "target population to fall below the statutory prevalence threshold; a broad-spectrum intravenous "
           "antibiotic addresses a population far above it. Would only become arguable for a deliberately narrow "
           "indication (e.g. a single resistant organism in a small population).", "confidence": "assessment - the "
           "prevalence threshold itself is marked UNVERIFIED-OFFLINE"},
    "86": {"question": "global regulatory landscape for LpxC inhibitors", "assessment": "No LpxC inhibitor is "
           "approved, which is inferred from the absence of any such product in the data this platform holds, not "
           "from a regulatory database query. Treat as a hypothesis to confirm against FDA/EMA approval listings "
           "before any document relies on it.", "confidence": "UNVERIFIED-OFFLINE"},
    "87": {"question": "patent landscape", "assessment": "DEFERRED. No patent corpus was obtained: Google Patents has "
           "no bulk export without a key and Espacenet needs a query harness. Writing a landscape from memory would "
           "manufacture the citations the task exists to produce.", "confidence": "refused"},
    "88": {"question": "freedom to operate", "assessment": "DEFERRED with 87 - FTO is a legal opinion built on claim "
           "analysis, not something an agent should simulate.", "confidence": "refused"},
    "89": {
        "question": "regulatory risk assessment",
        "assessment": "The dominant risks are evidence risks, and they are measurable from this platform's own "
                      "artifacts: (1) no in-vivo efficacy at all; (2) no GLP toxicology; (3) binding evidence is a "
                      "docking score, which on this platform has previously differed from experiment by 13.8 A RMSD "
                      "and 17.4 kcal/mol; (4) the DILI engine failed its control test and is refused; (5) ADME rests "
                      "on stated assumptions, not measured PK. Any IND built on the current evidence base would be "
                      "refused for insufficiency of the preclinical package rather than for a safety finding.",
        "confidence": "assessment grounded in measured artifacts",
    },
    "90": {"question": "guidance compilation", "assessment": "Three documents verified with docket numbers on "
           f"{FETCHED}; one attempted citation failed (404) and is recorded; the rest are marked unverified rather "
           "than listed for appearance.", "citation_ids": [c["id"] for c in CITATIONS]},
}


def main():
    payload = {
        "protocol": "DOMAIN1_TASKS81_90_REGULATORY",
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "lead_id": "TRM-ABX-220",
        "citations_verified": CITATIONS,
        "citations_failed": FAILED_CITATIONS,
        "unverified": UNVERIFIED,
        "assessments": ASSESSMENTS,
        "evidence_table": EVIDENCE_TABLE,
        "summary": {
            "tasks_assessed": 10,
            "tasks_refused": ["84 (EMA - not fetched)", "87 (patents - no corpus)", "88 (FTO - legal opinion)"],
            "tasks_verified_citations": ["81", "82", "83", "90"],
            "evidence_gaps": sum(1 for r in EVIDENCE_TABLE if r["gap"].startswith("YES")),
            "evidence_rows": len(EVIDENCE_TABLE),
        },
        "limitations": [
            "no regulatory database was queried; approvals and designations are assessed, not looked up",
            "one guidance URL failed and is recorded rather than omitted",
            "this is a gap analysis and pathway argument, not a regulatory submission",
        ],
    }
    OUT_J.write_text(json.dumps(payload, indent=1), encoding="utf-8")

    md = ["# Domain 1 - regulatory dossier (tasks 81-90)", "",
          f"Generated {payload['generated']} for TRM-ABX-220 (LpxC inhibitor, preclinical).", "",
          "**Every external citation below was fetched and its docket number recorded. One attempted citation failed "
          "and is listed as failed. Anything this platform could not verify is marked UNVERIFIED-OFFLINE and is not "
          "presented as fact.**", "",
          "## Verified guidance", "",
          "| docket | title | office | relevance |", "|---|---|---|---|"]
    for c in CITATIONS:
        md.append(f"| {c['id']} | {c['title']} | {c['office']} | {c['relevance']} |")
    md += ["", "## Failed citation (recorded, not hidden)", ""]
    for f in FAILED_CITATIONS:
        md.append(f"- **{f['attempted']}** - {f['result']}. Consequence: {f['consequence']}")
    md += ["", "## Not verified", ""]
    for u in UNVERIFIED:
        md.append(f"- {u}")
    md += ["", "## Task assessments", ""]
    for key in [str(i) for i in range(81, 91)]:
        a = ASSESSMENTS[key]
        md.append(f"### Task {key} - {a['question']}")
        md.append("")
        md.append(a["assessment"])
        md.append("")
        md.append(f"*Confidence: {a.get('confidence', 'assessment')}*"
                  + (f"  \n*Citation: {a['citation']}*" if a.get("citation") else ""))
        md.append("")
    md += ["## What the evidence base actually contains", "",
           "This is the part of a regulatory review that cannot be argued around: the table below maps each IND "
           "requirement to what this platform holds.", "",
           "| requirement | platform has | regulator asks for | gap |", "|---|---|---|---|"]
    for r in EVIDENCE_TABLE:
        md.append(f"| {r['requirement']} | {r['platform_has']} | {r['regulator_would_ask_for']} | **{r['gap']}** |")
    md += ["", f"**{payload['summary']['evidence_gaps']} of {payload['summary']['evidence_rows']} requirements are "
               f"unmet**, one is partial, and none is satisfied at the standard a submission requires.", ""]
    OUT_M.write_text("\n".join(md), encoding="utf-8")

    print(f"verified citations {len(CITATIONS)} | failed {len(FAILED_CITATIONS)} | unverified items {len(UNVERIFIED)}")
    print(f"evidence gaps {payload['summary']['evidence_gaps']}/{payload['summary']['evidence_rows']}")
    print(f"wrote {OUT_J.name} and {OUT_M.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

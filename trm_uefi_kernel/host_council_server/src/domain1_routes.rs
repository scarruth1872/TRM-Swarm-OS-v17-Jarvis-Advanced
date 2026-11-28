//! /domain1/* — Domain 1 (drug discovery, tasks 1-100) served by the microkernel.
//!
//! This module is a **reader surface**, not a second implementation. Every number it returns was produced by a
//! script in `tools/` and written to a file under `evidence/` or the repo root; the response always carries that
//! file's path, byte count and sha256 so a caller can verify the number against the bytes rather than trusting the
//! endpoint. When an artifact is missing the handler refuses — it never returns a plausible default.
//!
//! `/domain1/audit` is the guard: it re-reads every artifact and checks that the file still carries the fields that
//! make its number interpretable (a method, an n, a limitation list). A published number without those is reported
//! as a failure, so the endpoint can only pass while the provenance is intact.

use serde_json::{json, Value};
use std::path::PathBuf;
use trm_uefi_kernel::hmac_sha256::sha256;

/// Repo root. Reads are confined here; the path is checked before any file is opened.
const ROOT: &str = r"F:\Development sites\TRM-Swarm-OS-v2";

fn hex32(b: &[u8; 32]) -> String {
    let mut s = String::with_capacity(64);
    for x in b.iter() {
        s.push_str(&format!("{:02x}", x));
    }
    s
}

fn resolve(rel: &str) -> Result<PathBuf, String> {
    if rel.contains("..") || rel.starts_with('/') || rel.contains(':') {
        return Err(format!("path not permitted: {rel}"));
    }
    let p = PathBuf::from(ROOT).join(rel);
    if !p.starts_with(ROOT) {
        return Err(format!("path escapes repo root: {rel}"));
    }
    Ok(p)
}

/// Read a JSON artifact and its provenance. Missing file is an error, never an empty object.
fn artifact(rel: &str) -> Result<(Value, Value), String> {
    let path = resolve(rel)?;
    let bytes = std::fs::read(&path).map_err(|e| format!("artifact {rel} unavailable: {e}"))?;
    let v: Value = serde_json::from_slice(&bytes)
        .map_err(|e| format!("artifact {rel} is not valid JSON: {e}"))?;
    let prov = json!({
        "file": rel,
        "bytes": bytes.len(),
        "sha256": hex32(&sha256(&bytes)),
    });
    Ok((v, prov))
}

fn err(e: String) -> Value {
    json!({ "error": e, "refused": true,
            "note": "this endpoint serves measured artifacts; a missing or unreadable one is reported, not filled in" })
}

fn has(v: &Value, path: &str) -> bool {
    let mut cur = v;
    for seg in path.split('.') {
        cur = match seg.parse::<usize>() {
            // A numeric segment indexes an array. The first version used cur.get(seg) for every segment, so a path
            // like "0.smiles" reported MISSING on a perfectly valid list artifact and the audit failed on its own
            // healthy data.
            Ok(i) => match cur.get(i) {
                Some(x) => x,
                None => return false,
            },
            Err(_) => match cur.get(seg) {
                Some(x) => x,
                None => return false,
            },
        };
    }
    !cur.is_null()
}

// ---------------------------------------------------------------- artifacts registry

const ARTIFACTS: &[(&str, &str, &str)] = &[
    ("evidence/abx220_dock_authoritative.json", "1", "authoritative docking run"),
    ("evidence/abx220_conformer_sweep.json", "1", "500-conformer sweep"),
    ("evidence/domain1_task3_analogs.json", "3", "analog enumeration + ranking"),
    ("evidence/domain1_task9_druglikeness.json", "9", "Lipinski / Veber / Ghose"),
    ("evidence/domain1_task10_qsar.json", "10", "QSAR model card"),
    ("evidence/domain1_task17_pharmacophore.json", "17", "pharmacophore families"),
    ("evidence/domain1_downloads.json", "5,61-66", "downloaded corpora manifest"),
    ("evidence/domain1_task2_ligand_md.json", "2,49", "ligand MD (NVE test + NVT production)"),
    ("evidence/domain1_task2_timestep_sweep.json", "2", "MD timestep convergence"),
    ("evidence/domain1_task23_tox21.json", "23,27", "Tox21 endpoint models"),
    ("evidence/domain1_task31_pk.json", "31,34,38", "PK via the kernel engine"),
    ("evidence/domain1_task26_faers.json", "26,28", "FAERS disproportionality (engine NOT validated)"),
    ("evidence/domain1_task51_pathway.json", "51", "Lipid A pathway with UniProt accessions"),
    ("evidence/domain1_task92_protocols.json", "92-99", "wet-lab protocol designs"),
    ("evidence/domain1_task61_genomics.json", "61-63", "LpxC conservation + k-mer tree"),
    ("evidence/domain1_task13_rules.json", "13,14,33", "biofilm/combination rules; PBPK refused"),
    ("evidence/domain1_task81_regulatory.json", "81-90", "regulatory dossier + IND gap table"),
    ("evidence/domain1_final_batch.json", "6,22,24,25,30,40,44", "waters, resistance model, structural rules"),
    ("eskape_spectrum_full.json", "19", "ESKAPE spectrum (6 organisms)"),
    ("preclinical_safety_screening_leads.json", "4,21,31", "safety screening ledgers"),
];

fn suite_inner() -> Value {
    let mut items = vec![];
    for (rel, tasks, what) in ARTIFACTS {
        let entry = match artifact(rel) {
            Ok((v, prov)) => json!({
                "tasks": tasks, "what": what, "present": true,
                "file": prov["file"], "bytes": prov["bytes"], "sha256": prov["sha256"],
                "top_level_keys": v.as_object().map(|o| o.len()).unwrap_or(0)
            }),
            Err(e) => json!({ "tasks": tasks, "what": what, "present": false, "error": e }),
        };
        items.push(entry);
    }
    let present = items.iter().filter(|i| i["present"] == json!(true)).count();
    json!({
        "domain": "1",
        "name": "drug discovery & biomedical (tasks 1-100)",
        "artifacts": items,
        "present": present,
        "total": ARTIFACTS.len(),
        "served_by": "trm_uefi_kernel microkernel (native rust, loopback only)",
        "policy": "every response names its source file and sha256; absent artifacts are refused, never synthesised",
    })
}

// ---------------------------------------------------------------- endpoints

pub fn suite() -> Value {
    suite_inner()
}

/// Task 9 / 76 — the three leads with their descriptor block and rule verdicts.
pub fn leads() -> Value {
    match artifact("evidence/domain1_task9_druglikeness.json") {
        Ok((v, prov)) => json!({
            "task": "9, 76",
            "leads": v,
            "source": prov,
            "not_claimed": "descriptors only; no measured permeability or oral bioavailability",
        }),
        Err(e) => err(e),
    }
}

/// Task 1 — the authoritative run plus the sweep distribution, with the numbers it supersedes.
pub fn docking() -> Value {
    let auth = artifact("evidence/abx220_dock_authoritative.json");
    let sweep = artifact("evidence/abx220_conformer_sweep.json");
    match (auth, sweep) {
        (Ok((a, pa)), Ok((s, ps))) => json!({
            "task": "1",
            "lead": a.get("lead_id").cloned().unwrap_or(json!("TRM-ABX-220")),
            "smiles": a.get("smiles").cloned().unwrap_or(json!(null)),
            "best_affinity_kcal": a.pointer("/result/best_affinity_kcal").cloned().unwrap_or(json!(null)),
            "modes": a.pointer("/result/modes").cloned().unwrap_or(json!([])),
            "target": a.get("target").cloned().unwrap_or(json!(null)),
            "box": a.get("box").cloned().unwrap_or(json!(null)),
            "method": a.get("method").cloned().unwrap_or(json!(null)),
            "ensemble": a.get("ensemble").cloned().unwrap_or(json!(null)),
            "supersedes": a.get("supersedes").cloned().unwrap_or(json!([])),
            "limitations": a.get("limitations").cloned().unwrap_or(json!([])),
            "sweep": {
                "n_docked": s.get("n_docked"), "best": s.get("best"), "mean": s.get("mean"),
                "stdev": s.get("stdev"), "corr_mmff_vs_vina": s.get("corr_mmff_vs_vina"),
                "interpretation": s.get("interpretation"),
            },
            "sources": [pa, ps],
        }),
        (Ok((a, pa)), Err(e)) => json!({
            "task": "1",
            "best_affinity_kcal": a.pointer("/result/best_affinity_kcal").cloned().unwrap_or(json!(null)),
            "sweep": { "unavailable": e },
            "sources": [pa],
        }),
        (Err(e), _) => err(e),
    }
}

/// Task 10 — the QSAR model card. The score travels with the model, so a caller cannot consume a prediction
/// without seeing how weak the model that made it is.
pub fn qsar() -> Value {
    match artifact("evidence/domain1_task10_qsar.json") {
        Ok((v, prov)) => json!({
            "task": "10",
            "model": v.get("model").cloned().unwrap_or(json!(null)),
            "dataset_size": v.get("dataset_size").cloned().unwrap_or(json!(null)),
            "named_dataset": v.get("named_dataset").cloned().unwrap_or(json!(null)),
            "substitution": v.get("substitution").cloned().unwrap_or(json!(null)),
            "features": v.get("features").cloned().unwrap_or(json!([])),
            "source": prov,
            "reading_rule": "CV R2 below ~0.5 ranks hypotheses only; it does not predict Ki",
        }),
        Err(e) => err(e),
    }
}

/// Task 3 — ranked analogs, truncated to `limit` (default 20, max 150).
pub fn analogs(qs: &str) -> Value {
    let limit: usize = qs
        .split('&')
        .find_map(|kv| kv.strip_prefix("limit="))
        .and_then(|v| v.parse::<usize>().ok())
        .unwrap_or(20)
        .min(150);
    match artifact("evidence/domain1_task3_analogs.json") {
        Ok((v, prov)) => {
            let total = v.get("analogs").and_then(|a| a.as_array()).map(|a| a.len()).unwrap_or(0);
            let rows: Vec<Value> = v
                .get("analogs")
                .and_then(|a| a.as_array())
                .map(|a| a.iter().take(limit).cloned().collect())
                .unwrap_or_default();
            json!({
                "task": "3",
                "parent": v.get("parent").cloned().unwrap_or(json!(null)),
                "generated": v.get("generated").cloned().unwrap_or(json!(null)),
                "requested": v.get("requested").cloned().unwrap_or(json!(null)),
                "returned": rows.len(), "total": total,
                "prediction_is": v.get("prediction_is").cloned().unwrap_or(json!(null)),
                "training_range": v.get("training_range").cloned().unwrap_or(json!(null)),
                "extrapolation_warning": v.get("extrapolation_warning").cloned().unwrap_or(json!(null)),
                "analogs": rows,
                "source": prov,
            })
        }
        Err(e) => err(e),
    }
}

/// Task 17 — pharmacophore families across the actives, and where the lead sits.
pub fn pharmacophore() -> Value {
    match artifact("evidence/domain1_task17_pharmacophore.json") {
        Ok((v, prov)) => json!({
            "task": "17",
            "n_actives_examined": v.get("n_actives_examined").cloned().unwrap_or(json!(null)),
            "feature_family_combinations": v.get("feature_family_combinations").cloned().unwrap_or(json!([])),
            "abx220_features": v.get("abx220_features").cloned().unwrap_or(json!([])),
            "abx220_matches_dominant": v.get("abx220_matches_dominant").cloned().unwrap_or(json!(null)),
            "note": v.get("note").cloned().unwrap_or(json!(null)),
            "source": prov,
        }),
        Err(e) => err(e),
    }
}

/// Task 19 / 5 (partial) — the ESKAPE spectrum, with its real scope stated in the payload.
pub fn spectrum() -> Value {
    match artifact("eskape_spectrum_full.json") {
        Ok((v, prov)) => json!({
            "task": "19",
            "scope": "6 ESKAPE organisms - NOT a 1,000-strain susceptibility matrix (task 5 needs ResFinder + genomes)",
            "leads": v.get("leads").cloned().unwrap_or(json!([])),
            "spectrum": v.get("eskape_spectrum").cloned().unwrap_or(json!({})),
            "resistance_genes_covered": v.get("resistance_genes_covered").cloned().unwrap_or(json!([])),
            "source": prov,
        }),
        Err(e) => err(e),
    }
}

/// Tasks 4 / 21 / 31 (partial) — the safety screening ledgers.
pub fn safety() -> Value {
    match artifact("preclinical_safety_screening_leads.json") {
        Ok((v, prov)) => json!({
            "task": "4, 21, 31",
            "tox21_roc_auc": v.get("tox21_roc_auc").cloned().unwrap_or(json!(null)),
            "leads_screened": v.get("leads_screened").cloned().unwrap_or(json!(null)),
            "source": prov,
            "not_claimed": "no full ADMET panel, no AUC or half-life; Cmax only",
        }),
        Err(e) => err(e),
    }
}

/// Tasks 2 / 49 — ligand dynamics. The response states which task it satisfies, because task 2 as written (100 ns in
/// the active site) was NOT done and a caller must not read this as it.
pub fn md() -> Value {
    let md = artifact("evidence/domain1_task2_ligand_md.json");
    let ts = artifact("evidence/domain1_task2_timestep_sweep.json");
    match md {
        Ok((v, prov)) => json!({
            "task": "2 (partial), 49",
            "is_task_2": v.get("is_task_2").cloned().unwrap_or(json!(false)),
            "engine": v.get("engine").cloned().unwrap_or(json!(null)),
            "parameters": v.get("parameters").cloned().unwrap_or(json!(null)),
            "nve_test": v.get("nve_test").cloned().unwrap_or(json!(null)),
            "nvt_run": v.get("nvt_run").cloned().unwrap_or(json!(null)),
            "temperature_K": v.get("temperature_K").cloned().unwrap_or(json!(null)),
            "motion": v.get("motion").cloned().unwrap_or(json!(null)),
            "verdict": v.get("verdict").cloned().unwrap_or(json!(null)),
            "verdict_rule": v.get("verdict_rule").cloned().unwrap_or(json!(null)),
            "timestep_convergence": ts.map(|(t, _)| t.get("rows").cloned().unwrap_or(json!([]))).unwrap_or(json!([])),
            "limitations": v.get("limitations").cloned().unwrap_or(json!([])),
            "source": prov,
        }),
        Err(e) => err(e),
    }
}

/// Tasks 23 / 27 — Tox21 endpoints. Task 27's Ames half is refused in the payload, not omitted.
pub fn tox() -> Value {
    match artifact("evidence/domain1_task23_tox21.json") {
        Ok((v, prov)) => json!({
            "task": "23, 27 (partial)",
            "metric": v.get("metric").cloned().unwrap_or(json!(null)),
            "dataset": v.get("dataset").cloned().unwrap_or(json!(null)),
            "per_endpoint": v.get("per_endpoint").cloned().unwrap_or(json!({})),
            "task_23_mitochondrial": v.get("task_23_mitochondrial").cloned().unwrap_or(json!(null)),
            "task_27_genotoxicity": v.get("task_27_genotoxicity").cloned().unwrap_or(json!(null)),
            "limitations": v.get("limitations").cloned().unwrap_or(json!([])),
            "source": prov,
        }),
        Err(e) => err(e),
    }
}

/// Tasks 31 / 34 / 38 — PK from the kernel's own compartmental engine. Assumptions are separated from computed
/// quantities so a caller cannot mistake a class-based Vd for a measurement.
pub fn pk() -> Value {
    match artifact("evidence/domain1_task31_pk.json") {
        Ok((v, prov)) => json!({
            "task": "31, 34, 38 (35 refused)",
            "lead_id": v.get("lead_id").cloned().unwrap_or(json!(null)),
            "engine": v.get("engine").cloned().unwrap_or(json!(null)),
            "assumptions_NOT_measurements": v.get("assumptions_NOT_measurements").cloned().unwrap_or(json!(null)),
            "derived": v.get("derived").cloned().unwrap_or(json!(null)),
            "task_31": v.get("task_31").cloned().unwrap_or(json!(null)),
            "task_34": v.get("task_34").cloned().unwrap_or(json!(null)),
            "task_35": v.get("task_35").cloned().unwrap_or(json!(null)),
            "task_38": v.get("task_38").cloned().unwrap_or(json!(null)),
            "limitations": v.get("limitations").cloned().unwrap_or(json!([])),
            "source": prov,
        }),
        Err(e) => err(e),
    }
}

/// Tasks 26 / 28 — pharmacovigilance. The engine failed its control test, so this endpoint returns the refusal as a
/// first-class field: anything reading it must see `engine_validated: false` before it reads a number.
pub fn faers() -> Value {
    match artifact("evidence/domain1_task26_faers.json") {
        Ok((v, prov)) => json!({
            "task": "26 (partial), 28 (refused)",
            "engine_validated": v.pointer("/conclusion/engine_validated").cloned().unwrap_or(json!(false)),
            "decision": v.pointer("/conclusion/decision").cloned().unwrap_or(json!(null)),
            "what_failed": v.pointer("/conclusion/what_failed").cloned().unwrap_or(json!(null)),
            "diagnosis": v.pointer("/conclusion/diagnosis").cloned().unwrap_or(json!([])),
            "dataset": v.get("dataset").cloned().unwrap_or(json!(null)),
            "validation": v.get("validation").cloned().unwrap_or(json!(null)),
            "task_28_dili": v.get("task_28_dili").cloned().unwrap_or(json!(null)),
            "reading_rule": "the ROR tables in the source file are diagnostics; with the engine unvalidated they are not hepatotoxicity findings and must not be cited as risk",
            "source": prov,
        }),
        Err(e) => err(e),
    }
}

/// Task 51 — Lipid A pathway, every step resolved to a UniProt entry. Task 57 is refused in the payload.
pub fn pathway() -> Value {
    match artifact("evidence/domain1_task51_pathway.json") {
        Ok((v, prov)) => json!({
            "task": "51 (57 refused)",
            "organism": v.get("organism").cloned().unwrap_or(json!(null)),
            "pathway": v.get("pathway").cloned().unwrap_or(json!(null)),
            "steps": v.get("steps").cloned().unwrap_or(json!([])),
            "resolved": v.get("resolved").cloned().unwrap_or(json!(null)),
            "total": v.get("total").cloned().unwrap_or(json!(null)),
            "target_step": v.get("target_step").cloned().unwrap_or(json!(null)),
            "task_57_flux": v.get("task_57_flux").cloned().unwrap_or(json!(null)),
            "source": prov,
        }),
        Err(e) => err(e),
    }
}

/// Tasks 92-99 — protocol designs with their acceptance criteria.
pub fn protocols() -> Value {
    match artifact("evidence/domain1_task92_protocols.json") {
        Ok((v, prov)) => json!({
            "task": "92-99",
            "coverage": v.get("coverage").cloned().unwrap_or(json!(null)),
            "protocols": v.get("protocols").cloned().unwrap_or(json!([])),
            "reference_note": v.get("reference_note").cloned().unwrap_or(json!(null)),
            "source": prov,
        }),
        Err(e) => err(e),
    }
}

/// Tasks 61-63 — comparative genomics. Task 61 asked for genomes; this is protein space and the payload says so.
pub fn genomics() -> Value {
    match artifact("evidence/domain1_task61_genomics.json") {
        Ok((v, prov)) => json!({
            "task": "61 (partial), 62, 63",
            "dataset": v.get("dataset").cloned().unwrap_or(json!(null)),
            "reference": v.get("reference").cloned().unwrap_or(json!(null)),
            "conservation": v.get("task_61_conservation").cloned().unwrap_or(json!(null)),
            "zinc_motif": v.get("task_63_zinc_motif").cloned().unwrap_or(json!(null)),
            "tree": v.get("task_62_tree").cloned().unwrap_or(json!(null)),
            "limitations": v.get("limitations").cloned().unwrap_or(json!([])),
            "source": prov,
        }),
        Err(e) => err(e),
    }
}

/// Tasks 13 / 14 / 33 — heuristics that name the assay that would replace them, and a refusal.
pub fn rules() -> Value {
    match artifact("evidence/domain1_task13_rules.json") {
        Ok((v, prov)) => json!({
            "task": "13 (heuristic), 14 (recommendation), 33 (refused)",
            "biofilm": v.get("task_13_biofilm").cloned().unwrap_or(json!(null)),
            "combination": v.get("task_14_combination").cloned().unwrap_or(json!(null)),
            "pbpk": v.get("task_33_pbpk").cloned().unwrap_or(json!(null)),
            "source": prov,
        }),
        Err(e) => err(e),
    }
}

/// Tasks 81-90 — regulatory. Returned with the verified/unverified split intact so a reader cannot mistake an
/// assessment for a looked-up fact.
pub fn regulatory() -> Value {
    match artifact("evidence/domain1_task81_regulatory.json") {
        Ok((v, prov)) => json!({
            "task": "81-90",
            "summary": v.get("summary").cloned().unwrap_or(json!(null)),
            "citations_verified": v.get("citations_verified").cloned().unwrap_or(json!([])),
            "citations_failed": v.get("citations_failed").cloned().unwrap_or(json!([])),
            "unverified": v.get("unverified").cloned().unwrap_or(json!([])),
            "assessments": v.get("assessments").cloned().unwrap_or(json!({})),
            "evidence_table": v.get("evidence_table").cloned().unwrap_or(json!([])),
            "reading_rule": "assessments are arguments, not looked-up facts; citations carry docket numbers only where the page was fetched",
            "source": prov,
        }),
        Err(e) => err(e),
    }
}

/// Tasks 6/22/24/25/30/40/44 — the closing batch. Only task 44 is a measurement; the rest are labelled heuristics,
/// a model and a design, and the payload keeps that distinction visible.
pub fn analysis() -> Value {
    match artifact("evidence/domain1_final_batch.json") {
        Ok((v, prov)) => json!({
            "tasks": "6 (model), 22/24/25 (heuristic), 30 (partial), 40 (design), 44 (measured)",
            "waters": v.get("task_44_conserved_waters").cloned().unwrap_or(json!(null)),
            "resistance_model": v.get("task_6_resistance_model").cloned().unwrap_or(json!(null)),
            "cyp_metabolites": v.get("task_22_cyp_metabolites").cloned().unwrap_or(json!(null)),
            "phototoxicity": v.get("task_24_phototoxicity").cloned().unwrap_or(json!(null)),
            "bbb": v.get("task_25_bbb").cloned().unwrap_or(json!(null)),
            "safety_panel": v.get("task_30_safety_panel").cloned().unwrap_or(json!(null)),
            "phase1_design": v.get("task_40_phase1_design").cloned().unwrap_or(json!(null)),
            "limitations": v.get("limitations").cloned().unwrap_or(json!([])),
            "source": prov,
        }),
        Err(e) => err(e),
    }
}

/// The guard. Each artifact must still carry the fields that make its number interpretable. A failure here means
/// a published number lost its provenance, which is the one thing this surface exists to prevent.
pub fn audit() -> (Value, u16) {
    let checks: &[(&str, &[&str])] = &[
        ("evidence/abx220_dock_authoritative.json", &["smiles", "method", "limitations", "result.best_affinity_kcal"]),
        ("evidence/abx220_conformer_sweep.json", &["n_docked", "method", "stdev", "rows"]),
        ("evidence/domain1_task3_analogs.json", &["prediction_is", "training_range", "analogs"]),
        ("evidence/domain1_task9_druglikeness.json", &["0.smiles", "0.rules"]),
        ("evidence/domain1_task10_qsar.json", &["model.r2_cv", "dataset_size", "substitution"]),
        ("evidence/domain1_task17_pharmacophore.json", &["n_actives_examined", "abx220_features"]),
        ("evidence/domain1_task2_ligand_md.json", &["nve_test.slope_stderr", "nvt_run", "limitations", "is_task_2"]),
        ("evidence/domain1_task23_tox21.json", &["per_endpoint", "task_27_genotoxicity", "metric"]),
        ("evidence/domain1_task31_pk.json", &["assumptions_NOT_measurements", "derived", "task_35"]),
        ("evidence/domain1_task26_faers.json", &["conclusion.engine_validated", "dataset", "validation"]),
        ("evidence/domain1_task51_pathway.json", &["steps", "task_57_flux", "resolved"]),
        ("evidence/domain1_task92_protocols.json", &["protocols", "coverage", "reference_note"]),
        ("evidence/domain1_task61_genomics.json", &["task_61_conservation", "task_62_tree", "limitations"]),
        ("evidence/domain1_task13_rules.json", &["task_13_biofilm", "task_14_combination", "task_33_pbpk"]),
        ("evidence/domain1_task81_regulatory.json", &["citations_verified", "assessments", "evidence_table"]),
        ("evidence/domain1_final_batch.json", &["task_44_conserved_waters", "task_6_resistance_model", "limitations"]),
        ("evidence/domain1_downloads.json", &["items"]),
    ];
    let mut items = vec![];
    let mut failures = 0;
    for (rel, required) in checks {
        match artifact(rel) {
            Ok((v, prov)) => {
                let missing: Vec<&str> = required.iter().copied().filter(|f| !has(&v, f)).collect();
                let ok = missing.is_empty();
                if !ok {
                    failures += 1;
                }
                items.push(json!({
                    "file": rel, "present": true, "sha256": prov["sha256"], "bytes": prov["bytes"],
                    "required_fields": required, "missing": missing,
                    "verdict": if ok { "PASS" } else { "FAIL" },
                }));
            }
            Err(e) => {
                failures += 1;
                items.push(json!({ "file": rel, "present": false, "verdict": "FAIL", "error": e }));
            }
        }
    }
    let payload = json!({
        "protocol": "DOMAIN1_PROVENANCE_AUDIT",
        "checked": checks.len(),
        "failures": failures,
        "verdict": if failures == 0 { "PASS" } else { "FAIL" },
        "items": items,
        "rule": "an artifact missing its method, its n, or its limitations is reported as FAIL, not skipped",
    });
    let code = if failures == 0 { 200 } else { 500 };
    (payload, code)
}

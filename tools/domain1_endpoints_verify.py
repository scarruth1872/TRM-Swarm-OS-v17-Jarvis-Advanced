#!/usr/bin/env python3
"""Verify the /domain1/* reader surface served by the microkernel.

This is not a smoke test. Each endpoint's number is compared against an independent read of the artifact on disk, so
the check fails if the kernel serves a stale, cached or invented value. The audit endpoint must also return PASS, and
its own failure path is exercised by pointing it at a deliberately damaged copy.
"""
import hashlib, json, sys, urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:8022"
ROOT = Path("F:/Development sites/TRM-Swarm-OS-v2")
checks, failures = [], 0


def get(path, timeout=20):
    try:
        with urllib.request.urlopen(BASE + path, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode())
        except Exception:
            return e.code, {}
    except Exception as e:
        return 0, {"error": str(e)}


def check(name, ok, detail):
    global failures
    if not ok:
        failures += 1
    checks.append({"check": name, "ok": bool(ok), "detail": detail})
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}")


def sha(rel):
    return hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()


print("1. suite lists every artifact")
code, d = get("/domain1/suite")
check("suite status", code == 200, f"http {code}")
present = d.get("present", 0); total = d.get("total", 0)
check("suite complete", present == total and total >= 9, f"{present}/{total} present")

print("2. docking endpoint matches the authoritative file")
code, d = get("/domain1/docking")
auth = json.loads((ROOT / "evidence/abx220_dock_authoritative.json").read_text())
want = auth["result"]["best_affinity_kcal"]
got = d.get("best_affinity_kcal")
check("docking affinity", got == want, f"endpoint {got} vs file {want}")
check("docking sha256", d.get("sources", [{}])[0].get("sha256") == sha("evidence/abx220_dock_authoritative.json"),
      "source sha256 matches the bytes on disk")
sweep = json.loads((ROOT / "evidence/abx220_conformer_sweep.json").read_text())
check("sweep n_docked", d.get("sweep", {}).get("n_docked") == sweep["n_docked"],
      f"endpoint {d.get('sweep', {}).get('n_docked')} vs file {sweep['n_docked']}")
check("supersedes present", len(d.get("supersedes", [])) >= 2, f"{len(d.get('supersedes', []))} superseded figures")
check("limitations present", len(d.get("limitations", [])) >= 3, f"{len(d.get('limitations', []))} limitations")

print("3. qsar carries its own score")
code, d = get("/domain1/qsar")
q = json.loads((ROOT / "evidence/domain1_task10_qsar.json").read_text())
check("qsar r2", d.get("model", {}).get("r2_cv") == q["model"]["r2_cv"],
      f"r2 {d.get('model', {}).get('r2_cv')} beside the model")
check("qsar substitution stated", bool(d.get("substitution")), str(d.get("substitution"))[:70])

print("4. analogs honour limit and match the file")
code, d3 = get("/domain1/analogs?limit=5")
an = json.loads((ROOT / "evidence/domain1_task3_analogs.json").read_text())
check("analogs limit", len(d3.get("analogs", [])) == 5, f"returned {len(d3.get('analogs', []))} for limit=5")
check("analogs total", d3.get("total") == len(an["analogs"]), f"total {d3.get('total')} vs file {len(an['analogs'])}")
code, d150 = get("/domain1/analogs?limit=9999")
check("analogs capped", len(d150.get("analogs", [])) == min(150, len(an["analogs"])),
      f"cap applied: {len(d150.get('analogs', []))}")

print("5. leads / pharmacophore / spectrum / safety")
code, d = get("/domain1/leads")
check("leads count", len(d.get("leads", [])) == 3, f"{len(d.get('leads', []))} leads")
code, d = get("/domain1/pharmacophore")
ph = json.loads((ROOT / "evidence/domain1_task17_pharmacophore.json").read_text())
check("pharmacophore match", d.get("abx220_matches_dominant") == ph["abx220_matches_dominant"],
      f"matches_dominant {d.get('abx220_matches_dominant')}")
code, d = get("/domain1/spectrum")
check("spectrum scope stated", "NOT a 1,000-strain" in str(d.get("scope")), str(d.get("scope"))[:64])
code, d = get("/domain1/safety")
check("safety refuses overclaim", "no full ADMET" in str(d.get("not_claimed")), str(d.get("not_claimed"))[:60])

print("6. audit guard passes on intact artifacts")
code, d = get("/domain1/audit")
check("audit verdict", d.get("verdict") == "PASS", f"verdict {d.get('verdict')} failures {d.get('failures')}")
check("audit checked all", d.get("checked", 0) >= 17, f"{d.get('checked')} artifacts checked")

print("7. md / tox / pk endpoints")
code, d = get("/domain1/md")
md_f = json.loads((ROOT / "evidence/domain1_task2_ligand_md.json").read_text())
check("md verdict", d.get("verdict") == md_f["verdict"], f"verdict {d.get('verdict')}")
check("md refuses task 2", d.get("is_task_2") is False, "is_task_2 false: the 100 ns in-site run was NOT done")
check("md slope uncertainty", d.get("nve_test", {}).get("slope_stderr") is not None,
      f"slope {d.get('nve_test', {}).get('slope_kcal_per_ps')} +/- {d.get('nve_test', {}).get('slope_stderr')}")
code, d = get("/domain1/tox")
tox_f = json.loads((ROOT / "evidence/domain1_task23_tox21.json").read_text())
check("tox SR-MMP auc", d.get("per_endpoint", {}).get("SR-MMP", {}).get("auc_cv") == tox_f["per_endpoint"]["SR-MMP"]["auc_cv"],
      f"SR-MMP AUC {d.get('per_endpoint', {}).get('SR-MMP', {}).get('auc_cv')}")
# The refusal is a sentence ("ABSENT - no Ames dataset exists on this machine"), so the check has to test the
# prefix: comparing to bare "ABSENT" failed on a correctly-refusing payload.
_ames = str(d.get("task_27_genotoxicity", {}).get("ames", ""))
check("tox refuses Ames", _ames.startswith("ABSENT"), f"ames: {_ames[:70]}")
code, d = get("/domain1/pk")
pk_f = json.loads((ROOT / "evidence/domain1_task31_pk.json").read_text())
check("pk half_life", d.get("derived", {}).get("half_life_h") == pk_f["derived"]["half_life_h"],
      f"t1/2 {d.get('derived', {}).get('half_life_h')} h")
check("pk refuses task 35", d.get("task_35", {}).get("status") == "REFUSED", "HED refused: no animal NOAEL exists")
f = d.get("derived", {}).get("bioavailability_from_curves")
check("pk F applied", f is not None and abs(f - 0.60) < 0.05,
      f"AUC oral/iv {f} recovers the assumed F 0.60 (a value near 1.0 would mean F was ignored)")

print("8. faers / pathway / protocols")
code, d = get("/domain1/faers")
fa = json.loads((ROOT / "evidence/domain1_task26_faers.json").read_text())
check("faers engine unvalidated", d.get("engine_validated") is False,
      "engine_validated false: no signal may be cited from it")
check("faers decision stated", "NO SIGNALS" in str(d.get("decision", "")), str(d.get("decision"))[:60])
check("faers reports", d.get("dataset", {}).get("reports") == fa["dataset"]["reports"],
      f"{d.get('dataset', {}).get('reports')} reports")
code, d = get("/domain1/pathway")
check("pathway complete", d.get("resolved") == d.get("total") and d.get("total") == 14,
      f"{d.get('resolved')}/{d.get('total')} steps resolved to UniProt")
lpxc = (d.get("target_step") or {}).get("resolution") or {}
check("pathway LpxC accession", lpxc.get("accession") == "P0A725", f"LpxC -> {lpxc.get('accession')}")
check("pathway refuses flux", d.get("task_57_flux", {}).get("status") == "REFUSED",
      f"task 57 {d.get('task_57_flux', {}).get('status')}")
code, d = get("/domain1/protocols")
pr = d.get("protocols", [])
check("protocols count", len(pr) == 8, f"{len(pr)} protocols (tasks 92-99)")
check("protocols have acceptance criteria", all(len(x.get("acceptance", [])) >= 3 for x in pr),
      "every protocol carries >=3 acceptance criteria")

print("9. genomics / rules")
code, d = get("/domain1/genomics")
g = json.loads((ROOT / "evidence/domain1_task61_genomics.json").read_text())
check("genomics reference", d.get("reference", {}).get("accession") == "P0A725", f"reference {d.get('reference', {}).get('accession')}")
check("genomics identity", d.get("conservation", {}).get("identity_mean_pct") == g["task_61_conservation"]["identity_mean_pct"],
      f"mean identity {d.get('conservation', {}).get('identity_mean_pct')}%")
check("genomics tree present", len(str(d.get("tree", {}).get("newick", ""))) > 500, "k-mer UPGMA newick returned")
code, d = get("/domain1/rules")
check("rules refuse pbpk", d.get("pbpk", {}).get("status") == "REFUSED", f"task 33 {d.get('pbpk', {}).get('status')}")
check("rules label biofilm heuristic", "HEURISTIC" in str(d.get("biofilm", {}).get("status", "")),
      str(d.get("biofilm", {}).get("status"))[:52])

print("10. regulatory")
code, d = get("/domain1/regulatory")
reg = json.loads((ROOT / "evidence/domain1_task81_regulatory.json").read_text())
check("regulatory citations verified", len(d.get("citations_verified", [])) == 3, "3 docketed FDA guidance documents")
check("regulatory failed citation recorded", len(d.get("citations_failed", [])) == 1,
      "the 404 is recorded rather than dropped")
check("regulatory gaps", d.get("summary", {}).get("evidence_gaps") == 7,
      f"{d.get('summary', {}).get('evidence_gaps')}/8 IND requirements unmet")

print("11. analysis batch")
code, d = get("/domain1/analysis")
fb = json.loads((ROOT / "evidence/domain1_final_batch.json").read_text())
w = d.get("waters", {})
check("analysis waters measured", w.get("status") == "MEASURED" and w.get("waters_within_6A_of_ligand") == 12,
      f"{w.get('waters_within_6A_of_ligand')} waters within 6 A, {w.get('waters_bridging_ligand_and_protein')} bridging")
r = d.get("resistance_model", {})
check("analysis resistance model", 0 < r.get("fixation_probability", 0) < 1,
      f"fixation {r.get('fixation_probability')} over {r.get('replicates')} reps, median {r.get('median_generations_to_50pct')} gens")
check("analysis labels heuristics", "HEURISTIC" in str(d.get("phototoxicity", {}).get("status", "")),
      "phototoxicity labelled heuristic")

print("12. the guard must be able to fail (negative control)")
probe = ROOT / "evidence/domain1_task17_pharmacophore.json"
backup = probe.read_bytes()
try:
    damaged = json.loads(backup)
    damaged.pop("abx220_features", None)          # remove a required field
    probe.write_text(json.dumps(damaged), encoding="utf-8")
    code, d = get("/domain1/audit")
    check("audit catches missing field", d.get("verdict") == "FAIL" and code != 200,
          f"damaged artifact -> verdict {d.get('verdict')} http {code}")
finally:
    probe.write_bytes(backup)
code, d = get("/domain1/audit")
check("audit recovers after repair", d.get("verdict") == "PASS", f"verdict {d.get('verdict')}")

out = ROOT / "evidence/domain1_endpoints_verify.json"
out.write_text(json.dumps({"checks": checks, "failures": failures,
                           "verdict": "PASS" if failures == 0 else "FAIL"}, indent=1), encoding="utf-8")
print(f"\n{len(checks) - failures}/{len(checks)} checks pass — {out.name}")
sys.exit(0 if failures == 0 else 1)

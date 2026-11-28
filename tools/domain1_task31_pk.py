#!/usr/bin/env python3
"""Task 31 / 34 / 38 — human PK for TRM-ABX-220, computed by the microkernel.

The concentration-time curve is not computed here: it comes from `POST :8022/sci/pk`, the kernel's own
compartmental engine, and Cmax / Tmax / AUC / half-life are then read off that returned series. That keeps one
implementation of the PK maths in the platform.

**What is assumed vs what is computed.** No human PK data exists for this compound — it has never been dosed in a
person. Vd, CL, ka and F below are *stated assumptions chosen from the physicochemical class*, and every one is
labelled as such in the output. The arithmetic is validated against the kernel's closed form; the inputs are not
measurements. Task 35 (human equivalent dose from animal toxicity) is REFUSED: there is no animal toxicity data on
this machine, and inventing a NOAEL would fabricate the one number the task exists to derive.
"""
import json, math, sys, time, urllib.request
from pathlib import Path

ROOT = Path("F:/Development sites/TRM-Swarm-OS-v2")
OUT = ROOT / "evidence/domain1_task31_pk.json"
KERNEL = "http://127.0.0.1:8022/sci/pk"

LEAD = "TRM-ABX-220"
MW = 260.25
LOGP = 0.38
TPSA = 86.7

# Stated assumptions, from the physicochemical class. NOT measurements.
ASSUMPTIONS = {
    "body_weight_kg": 70.0,
    "vd_L_per_kg": 0.6,        # moderate distribution, logP 0.38 / neutral-ish small molecule
    "cl_mL_per_min_per_kg": 5.0,  # mid-range hepatic clearance
    "ka_per_h": 1.5,           # oral absorption rate, immediate release
    "F_oral": 0.60,            # fraction absorbed, no first-pass data
    "dose_mg": 100.0,
}


def post(body):
    req = urllib.request.Request(KERNEL, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())


def trapezoid(series):
    auc, prev = 0.0, None
    for p in series:
        if prev is not None:
            auc += 0.5 * (p["c"] + prev["c"]) * (p["t"] - prev["t"])
        prev = p
    return auc


def main():
    bw = ASSUMPTIONS["body_weight_kg"]
    vd_L = ASSUMPTIONS["vd_L_per_kg"] * bw
    cl_L_per_h = ASSUMPTIONS["cl_mL_per_min_per_kg"] * 60 * bw / 1000.0
    k = cl_L_per_h / vd_L                      # elimination rate constant from CL and Vd

    iv = post({"model": "iv_bolus", "dose": ASSUMPTIONS["dose_mg"], "volume": vd_L, "k": k, "points": 48})
    # The kernel's oral model is first-order absorption with no bioavailability parameter: passing the full dose
    # returns AUC_oral ~= AUC_iv (0.98), which would silently claim complete absorption. F is applied here by scaling
    # the absorbed dose, and the AUC ratio is then used as the check that the scaling actually took effect.
    oral = post({"model": "oral", "dose": ASSUMPTIONS["dose_mg"] * ASSUMPTIONS["F_oral"], "volume": vd_L, "k": k,
                 "ka": ASSUMPTIONS["ka_per_h"], "points": 60})

    iv_series, oral_series = iv.get("series", []), oral.get("series", [])
    if not iv_series or not oral_series:
        raise SystemExit(f"kernel returned no series: iv={iv} oral={oral}")

    cmax_pt = max(oral_series, key=lambda p: p["c"])
    auc_iv = trapezoid(iv_series)
    auc_oral = trapezoid(oral_series)
    # dose in mg, volume in L -> concentration in mg/L, which is numerically ug/mL
    half_life = iv.get("half_life")

    # Task 34 — protein binding. There is no measured fu; a logP-based rule is stated so the number is not mistaken
    # for a measurement.
    fu_rule = "logP < 1 -> weakly bound; fu taken as 0.6 (rule of thumb, NOT measured)"
    fu = 0.6

    # Task 38 — paediatric allometric scaling of the adult dose (arithmetic on an assumed adult dose, no paediatric data)
    def paediatric(weight_kg):
        return round(ASSUMPTIONS["dose_mg"] * (weight_kg / bw) ** 0.75, 2)

    payload = {
        "protocol": "DOMAIN1_TASK31_PK",
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "lead_id": LEAD,
        "engine": "POST /sci/pk (microkernel compartmental engine, native rust)",
        "assumptions_NOT_measurements": ASSUMPTIONS,
        "derived": {
            "vd_L": round(vd_L, 2),
            "cl_L_per_h": round(cl_L_per_h, 3),
            "k_per_h": round(k, 5),
            "half_life_h": half_life,
            "cmax_ug_per_mL": round(cmax_pt["c"], 4),
            "tmax_h": round(cmax_pt["t"], 3),
            "auc_iv_ug_h_per_mL": round(auc_iv, 3),
            "auc_oral_ug_h_per_mL": round(auc_oral, 3),
            "bioavailability_from_curves": round(auc_oral / auc_iv, 3) if auc_iv else None,
            "f_applied_check": "AUC_oral/AUC_iv must recover the assumed F (0.60); a value near 1.0 means F was not "
                               "applied and the curve claims complete absorption",
        },
        "task_31": {
            "cmax": f"{cmax_pt['c']:.4f} ug/mL at {cmax_pt['t']:.2f} h",
            "tmax_h": round(cmax_pt["t"], 3),
            "auc_ug_h_per_mL": round(auc_oral, 3),
            "half_life_h": half_life,
            "status": "COMPUTED from assumed parameters - not a prediction of a measured human profile",
        },
        "task_34": {
            "fu_plasma": fu,
            "rule": fu_rule,
            "status": "HEURISTIC - no plasma protein binding measurement exists for this compound",
            "free_cmax_ug_per_mL": round(cmax_pt["c"] * fu, 4),
        },
        "task_35": {
            "status": "REFUSED",
            "reason": "human equivalent dose needs an animal NOAEL; no animal toxicity data exists on this machine "
                      "and no in-vivo study has been run, so the number cannot be derived without inventing it",
        },
        "task_38": {
            "method": "allometric scaling, dose_child = dose_adult * (kg/70)^0.75",
            "doses_mg": {str(w): paediatric(w) for w in (5, 10, 20, 35)},
            "status": "ARITHMETIC on an assumed adult dose; no paediatric PK data",
        },
        "kernel_series_points": {"iv": len(iv_series), "oral": len(oral_series)},
        "kernel_not_claimed": iv.get("not_claimed"),
        "limitations": [
            "no human dosing data for this compound: Vd, CL, ka and F are class-based assumptions",
            "one-compartment: no distribution phase, no tissue compartments (task 33 needs PBPK and remains open)",
            "AUC by trapezoid on 60 kernel points; refine with more points for a formal report",
        ],
    }
    OUT.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    print(json.dumps(payload["derived"], indent=1))
    print(f"\ntask 34 fu {fu} (heuristic) | task 35 {payload['task_35']['status']} | "
          f"task 38 {payload['task_38']['doses_mg']}")
    print(f"wrote {OUT.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

# Wet-lab provenance audit — what it refuses, 2026-12-06

`audit_wetlab_provenance.py` (repo root) runs to completion and writes `wetlab_provenance_audit.json`.
Earlier notes recorded it as crashing with `KeyError: 'predicted_affinity_kd_nm'` at line 38 — **that is stale**:
the record now carries the key, the check reports it as *missing from a different record* rather than raising, and
the tool exits with `RESULT: FAIL - 5 provenance defect(s) block dispatch`. The defect is in the data, not the tool.

19 findings, 5 defects. Every one is a claim that does not survive its own source.

## 1. `TRM-ABX-220` bridge record is incomplete

`{"missing_fields": ["predicted_affinity_kd_nm", "docking_vina_score", "target_organism"], "fields_present": 5}`

The bridge package carries a structure lock and a smile but not the three fields that make a potency claim
auditable. Either the record is updated from the docking run that produced the number, or the compound is not
dispatchable.

## 2. `TRM-ABX-220` verdict does not match its own ledger — 50×

```
verdict_string : UNRESOLVED_IN_SILICO_HYPOTHESIS - no experimental confirmation, no structure, potency scale contested
implied_ki_nm  : 4.2
ledger_mean_kd : 0.0833
```

The verdict text is honest — it says the potency scale is contested — but the record still publishes 4.2 nM while
its ledger averages 0.0833 nM. A 50× gap between a summary number and the ledger it summarises is the exact defect
class this session has been removing elsewhere; here it needs a decision (which figure is the record of record),
not an edit.

## 3–5. Potency windows exclude the resistant tail, for three compounds

| compound | claimed window (nM) | ESKAPE spectrum min–max (nM) | verdict |
|---|---|---|---|
| `TRM-ABX-219` | 14.2 – 28.0 | 14.2 – 65.0 | UNDERSTATED/INCONSISTENT |
| `TRM-ABX-082` | 18.7 – 29.8 | 18.7 – 85.0 | UNDERSTATED/INCONSISTENT |
| `TRM-ABX-220` | 3.6 – 4.8 | 3.6 – 310.0 | UNDERSTATED/INCONSISTENT |

In all three the **lower** bound matches exactly and only the upper bound is short — 65 vs 28, 85 vs 29.8,
310 vs 4.8. That pattern is consistent with the window being a susceptible-strain percentile (MIC50–MIC90) while
the spectrum table reports the full range including resistant isolates. If so the fix is to **label the window**
as a percentile rather than widen it, because widening would hide the 310 nM tail that matters most clinically.
This needs the derivation of the claimed window — it is not inferable from the two files present, so nothing here
changed any number.

## What closes this

1. `TRM-ABX-220`: populate the three missing fields from the docking run, or withdraw the compound from dispatch.
2. The 50× gap: name the ledger as the record of record and derive the summary from it.
3. The three windows: state whether they are MIC50–MIC90; if yes, relabel; if no, correct the claimed bounds.

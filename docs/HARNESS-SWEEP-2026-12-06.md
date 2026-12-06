# Harness sweep — 2026-12-06

Platform left running at `http://127.0.0.1:8022` (HEAD `fc1e506`, LAN bind + token gate). No restart, no rebuild, no commit.
Data companion: `data/harness_sweep_2026-12-06.json`.

## The gap, derived not inherited

`tools/*.py` = 264 files. A **harness** here means all three of: (a) it computes a verdict
or comparison, (b) it prints a `PASS`/`FAIL`/`RESULT` line, (c) it has a non-zero exit path
(`sys.exit(main())` with `return 0 if ok else 1`, `sys.exit(0 if ... else 1)`, or `sys.exit(1)`).
A script that only prints is not a harness; a builder/trainer that returns 0 unconditionally is not one either.

| measure | count |
|---|---|
| `tools/*.py` | 264 |
| asserting harnesses | **60** |
| exercised by `tools/run_571_600.sh` | **27** (reasoning 7, reading 10, kv 10) |
| never run as a suite | **33** |
| executed in this sweep | **29** (+4 `SKIPPED_MUTATES`) |
| PASS | 18 |
| non-zero | 11 → 7 `HARNESS_BROKEN`, 4 `PRECONDITION` |
| platform `REAL_DEFECT` inside a harness | 0 |
| `REAL_DEFECT` surfaced via `run_ci`'s unit stage | 1 |
| `ENV_MISSING` | 1 (`:8596`) |

The two sets are disjoint: `run_571_600.sh`'s 27 names and the 33 below share no file.

Every harness was run once as `timeout 300 python tools/<x>.py`, exit code read from `$?` directly
(no pipeline), full logs kept under the scratch sweep directory.

## Verdict table

| harness | exit | wall | verdict line | triage |
|---|---:|---:|---|---|
| ie_coref_verify | 0 | 0.5 s | RESULT: PASS | PASS |
| ie_entity_verify | 0 | 0.4 s | RESULT: PASS | PASS |
| ie_event_verify | 0 | 0.6 s | RESULT: PASS | PASS |
| ie_multilingual_verify | 0 | 0.4 s | RESULT: PASS | PASS |
| ie_negation_verify | 0 | 0.5 s | RESULT: PASS | PASS |
| ie_relation_verify | 0 | 0.4 s | RESULT: PASS | PASS |
| ie_temporal_verify | 0 | 0.4 s | RESULT: PASS | PASS |
| ie_uncertainty_verify | 0 | 0.5 s | RESULT: PASS | PASS |
| ie_suite_verify | 0 | 0.5 s | RESULT: PASS | PASS |
| ledger_writer_proof | 0 | 19.7 s | RESULT: PASS (5/5) | PASS |
| k3_label_audit | 0 | 5.8 s | ALL GATES PASS | PASS |
| smoke_test_platform | 1 | 3.8 s | RESULT: FAIL | HARNESS_BROKEN |
| domain1_endpoints_verify | 0 | 0.5 s | 47/47 checks pass | PASS |
| sci_verify | 0 | 0.6 s | RESULT: PASS (21/21) | PASS |
| pt_network | 1 | 40.1 s | RESULT: FAIL | HARNESS_BROKEN |
| pt_privesc | 0 | 1.9 s | RESULT: PASS | PASS |
| e2e_platform_test | 1 | 7.3 s | RESULT: FAIL (2 arms) | HARNESS_BROKEN |
| pt_fuzz | 1 | 7.7 s | RESULT: FAIL | HARNESS_BROKEN |
| test_ledger_concurrency | 0 | 98.3 s | RESULT: PASS | PASS |
| phase0_gate_split | 1 | 1.1 s | FileNotFoundError data/council_evidence_index_v2.json | HARNESS_BROKEN |
| verify_k3_parity | 0 | 11.6 s | PARITY: PASS (300/300) | PASS |
| council_panel_test | 0 | 7.5 s | PANEL RESULT: VALID | PASS |
| agents584_triage | 0 | 215.1 s | DECIDED 2/121; UNDECIDED 119 | PASS |
| train_scope_gate | 1 | 38.0 s | deploy: False | PRECONDITION |
| run_ci | 124 | 301.0 s | OVERALL: FAIL (unit, integration, integration_live, ledger) | HARNESS_BROKEN |
| audit_ingest_ledger | 2 | 0.3 s | usage (no ledger path given) | PRECONDITION |
| fabric_audit | 2 | 0.3 s | usage (no paths given) | PRECONDITION |
| platform_coherence | 2 | 0.3 s | error: the following arguments are required: cmd | PRECONDITION |
| probe_import_binding | 1 | 100.0 s | FAIL: new duplicate stem(s) not in the baseline | HARNESS_BROKEN |

Skipped, never run (`SKIPPED_MUTATES` — they POST `/council/propose` and would pollute the record):
`bench_complex_tasks` (T1 proposes; also needs retired `:8099` and `:8596`), `pt_race` (concurrent proposals),
`pt_social` (proposes in category Testing), `phase1_relevance_v4` (12 proposals; needs `:8587` judge).

## REAL_DEFECT

**RD-1 — a proposal that must be rejected reaches consensus and is enacted.**
`tests/test_phoenix_ledger_schema.py::test_swarm_council_rejection_is_honest`, surfaced by `run_ci`'s unit stage and reproduced standalone.

> claim: "A proposal that cannot reach consensus must be REJECTED with a reason - never silently enacted. This is the asymmetric-veto property: nothing gets a phoenix seal it did not earn."
> assertion: `assert res["consensus_reached"] is False`
> observed: `assert True is False` — the cycle returns `phase=ENACTED` with a monad seal, in 95 s, every run.

In-process `SwarmCouncil.run_full_cycle` (not the HTTP API). Because it enacts, every run writes to the live
council: proposals **2658–2660**, topic `Automated Schema Enforcement Test`, proposer `Verify`, phase `ENACTED`.
The test is self-defeating while the defect stands — it pollutes the ledger it is meant to protect.

## HARNESS_BROKEN (7) — none is evidence the platform is broken

- **smoke_test_platform** — `:3001` expects marker `TRM Sovereign Companion Bridge`, but the proxy answers
  `{"service":"trm_companion_proxy","status":"ok", ... "council_8022": {"health":"HEALTHY"}}`; the string exists only on
  `:3002`. Separately `:8596` is gated in every profile even though its own entry is commented `Required=False` — there is
  no `required` field in `SERVICES`, the 5th tuple element is `expect_json`. Two small fixes (marker, and make 8596 optional).
- **pt_network** — asserts loopback `GET /kv/suite` needs a token. Reads are open by design; the gate is peer-based
  (`:8022` from the LAN IP returns **401** without the header, loopback returns 200). Its three "findings"
  (`unauthenticated /kv/suite returned 200`, `wrong token returned 200`, `token accepted from the query string`) are the design.
  Fix the model, not the server. Its "listens on loopback only" premise is also stale post-G321.
- **e2e_platform_test** — 15/17 arms pass. Arms 9/10 assert `trustworthy_answer == TRUE` but only add `corpus_fresh`
  when `evidence_index.stale` is false; today `stale=true` (`docs_newer_than_index: 1`), so the platform correctly answers
  `UNKNOWN` — which arm 11 asserts and passes. One-line fix: run 9/10 only when `corpus_fresh` is asserted.
- **pt_fuzz** — 57 "hostile-path acceptances", all HTTP 200. It never reads the body: the same request returns
  `{"error":"cannot open '../../../../Windows/win.ini': ... (os error 3)"}` and both `pt_privesc` (PT-325-3) and e2e arm 16
  report 0 out-of-tree markers. Status-only criterion; one-line fix to inspect the body (or accept 200+error).
- **phase0_gate_split** — hardcodes `data/council_evidence_index_v2.json`, which does not exist; the live index is
  `council_evidence_index_v22.json` (`:8593` and the platform are both up). One-line path fix.
- **run_ci** — `integration` and `integration_live` invoke pytest with `--timeout=120/180` and `pytest-timeout` is not
  installed (`error: unrecognized arguments`, rc 4, 5 s). The unit stage alone is 279 s, so a 300 s cap kills the ledger
  stage (workers rc=143). Real work: install the plugin or drop the flag, and give the suite a 900 s budget. It did find RD-1.
- **probe_import_binding** — `evidence/duplicate_stems_baseline.json` holds **0 stems**, so all 296 pre-existing duplicate
  stems are "NEW since baseline". Seed the baseline with `--write-baseline` once (and commit it), or treat an empty baseline
  as "no baseline yet". The per-stem detail is still useful: most bind correctly (`[ok]`), the rest are `staging/v20` shadow copies.

## PRECONDITION (4)

- **audit_ingest_ledger** — needs `<ledger.json> [...]`; exits 2 with usage.
- **fabric_audit** — needs file paths; exits 2 with usage.
- **platform_coherence** — needs a subcommand and `--canonical/--secondary`; exits 2.
- **train_scope_gate** — a gate on a training artifact, not a service. It refuses the candidate on its own pre-registered
  rule: recall **0.366** vs keyword **0.754**, false-block 0.099 vs 0.489, out-of-fold AUC **0.808 ± 0.032** against a served
  copy at **0.9257**; `deploy: False`, served model untouched. That is a research result, not a platform failure.

## ENV_MISSING (1)

- **`:8596` Instella-MoE** — connection refused; binary and GGUF live off-repo. This is the second reason `smoke_test_platform` fails.
- Not counted as a failure: `:8099` (retired, skipped by the gate) and the `:8025/:8027/:8028/:8030` old kernels are not
  touched by any of the 33.

## What the suite should include, ranked by what found something

1. **`test_swarm_council_rejection_is_honest`, with the council pointed at a temp ledger.** The only coverage in the 33 that
   found a real defect (95 s). As written it enacts into the live council, so it must not run unmodified in a sweep.
2. **`e2e_platform_test`, `sci_verify`, `domain1_endpoints_verify`, the 9 `ie_*` harnesses** — 15/17, 21/21, 47/47 and all
   nine pass, under 8 s each, and they cover end-to-end reasoning, independent science, domain1 and IE span resolution.
3. **`k3_label_audit`, `ledger_writer_proof`, `verify_k3_parity`** — cheap invariants (5.8 s, 19.7 s, 11.6 s): label ceiling,
   ledger sealing, and 300/300 trit agreement at 1.2e-6 max |dP| between Rust and PyTorch.
4. **`test_ledger_concurrency` (98 s) and `council_panel_test` (7.5 s)** — nightly, not per-commit.
5. Fix, then add: `smoke_test_platform`, `phase0_gate_split`, `probe_import_binding`, `run_ci`, and the e2e arms 9/10 guard.
6. Keep **out** until the criteria change: `pt_fuzz`, `pt_network` (they fail on correct behaviour), and the four
   propose-writing harnesses (never in a routine sweep).

## Footprint

- Harnesses wrote their own artifacts under `evidence/` and `data/` as designed (`sci_verify.json`, `pt_*.json`,
  `SCOPE_GATE_REPORT.json`, `agents584_triage*.json`, …).
- The failing unit test enacted proposals 2658–2660 in the live council (side effect of RD-1, not of a harness I chose to mutate).
- One empty `POST /council/propose {}` was sent from loopback while checking whether the token gate applies to writes;
  it did not persist a proposal (no empty-topic record exists), and the same request from the LAN IP returns 401.

---

## Correction to RD-1 (added 2026-12-06, verified against the live ledger)

The sweep labelled `test_swarm_council_rejection_is_honest` a **platform defect** ("a proposal that cannot reach
consensus was enacted"). Re-measured, that is wrong in two directions:

| the sweep said | the ledger says |
|---|---|
| proposals 2658-2660 enacted without consensus | **12 approve / 0 reject / 2 abstain, `consensus_reached: true`** on all three, mode `ssm+llm:8587` |

The council **did** reach consensus — 12 approvals is above the threshold of 10 — so `enact()` behaved correctly.
The test was wrong about the outcome because it assumed a protocol-housekeeping topic would fail, and it ran the
whole cycle against the **live** council (`swarm_v2/core/swarm_council.py:692` delegates to `:8022`), so a unit test
wrote three enacted proposals into the record of decisions.

So the finding is real but its class was mislabelled: it is a **HARNESS_SAFETY** defect, not a platform dishonesty.

**Fixed:** the test now exercises the invariant in-process — create a proposal, assert it is not in CONSENSUS, call
`enact()`, and require the `ValueError` naming the missing phase plus `monad_seal is None`. Verified: 1 passed in
0.5 s, and the ledger count was **1660 before and 1660 after**, so it can no longer write to production.

**Not deleted:** 2658, 2659 and 2660 stay in the ledger. They are legitimate decisions on a test topic, and removing
records to tidy a mistake is the thing this platform refuses to do. Read them as test artifacts.

**One recommendation from the sweep I am deliberately NOT taking:** gating `e2e_platform_test.py` arms 9/10 on
`corpus_fresh`. Those arms assert that a trustworthy answer *requires* a fresh corpus; the platform returning
`UNKNOWN` when the index is stale is the correct behaviour and the arm is right to fail. The fix is to rebuild the
index before the run, not to weaken the assertion. Noted in `docs/DATA-PATHS-2026-12-03.md` as the operational rule.

**Also fixed here:** `tools/phase0_gate_split.py` hardcoded `council_evidence_index_v2.json`, which no longer exists,
so it failed on a missing file rather than on a measurement. It now resolves the newest generation and reports a real
verdict: v1 0/4 FAIL, v2 **3/4 FAIL**, GATE B not run.

---

## Resolution (2026-12-06, later the same day)

All five repairable `HARNESS_BROKEN` entries are fixed and re-run green. The two `pt_*` harnesses were failing on
**correct platform behaviour**, which is the worse failure mode: a security check that cries wolf teaches you to
ignore it.

| harness | what was wrong | fix | now |
|---|---|---|---|
| `smoke_test_platform` | expected marker `TRM Sovereign Companion Bridge` on `:3001`; the python proxy serves `trm_companion_proxy` (the string only exists on `:3002`). Also gated `:8596`, whose entry is commented `Required=False` with no mechanism behind it | correct marker; new `OPTIONAL_PORTS` so an absent off-repo tier is SKIP, not FAIL | **PASS** |
| `pt_network` | asserted loopback `GET /kv/suite` needs a token, then reported the documented design as three findings. Premise "listens on loopback only" was stale | rewritten to assert the policy: loopback reads 200, loopback writes 200 (Jarvis exemption), LAN reads 200, LAN write no-token **401**, with-token **200**, wrong-token 401, token-in-query 401 | **PASS** |
| `pt_fuzz` | criterion was HTTP status only, so a 200 carrying `{"error":"cannot open …"}` counted as an acceptance. It also injected a new `"path"` key into endpoints whose schema has none (`/reason/abduce`, `/kv/consistency` reads `"paths"`) and reported the ignored field as a vulnerability | body-aware: 200 + error marker = refusal; path payloads only where the injected key exists in the schema | **PASS**, 632 requests, 0 defects |
| `run_ci` | passed `--timeout=120/180` to pytest; `pytest-timeout` is not installed, so rc=4 "unrecognized arguments" in 5 s was scored as failing tests | flags removed (the per-stage subprocess timeout already bounds a hang) | integration stage **PASS 78.6 s** |
| `probe_import_binding` | baseline file held 0 stems, so all 296 pre-existing duplicates read as "new" | seeded with `--write-baseline` and committed | **PASS**, 296 → 0 new |

`phase0_gate_split` returns `FAIL - plan stops, this artifact stays unwired` — that is its measurement, not a break.

### Two things the repairs surfaced that are NOT harness bugs

1. **Duplicate `Content-Length` headers are accepted (HTTP 200).** RFC 7230 §3.3.3 requires a 400. Harmless with no
   proxy in front — this is a request-smuggling shape, and `tiny_http` decides it, so the fix (if wanted) is at that
   layer. Recorded as an observation in `pt_network.py`/`pt_network.json`, not hidden.
2. **`trm7m.rs` exists twice** (`host_test/src/` 1,640 LOC, `src/` 1,635 LOC, both from commit `04f74f4`). Not divergence:
   the 36-line diff is comment encoding (em-dash, `≈`) plus the `include_bytes!` path each crate needs for its own
   relative `assets/`. Same behaviour, but two copies can drift silently — a CI check comparing them is the cheap guard.

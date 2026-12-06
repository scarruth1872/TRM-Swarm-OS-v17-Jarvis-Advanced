# Python and web layer audit — 2026-12-05

Measured 2026-12-06 on the live host. The tree moved during the audit: it was at
`9d71afa` when the task was issued and at `fe94a0f` (G319, docs+data only) when the
last command ran, so every count below names the command that produced it and is
re-runnable. Nothing was restarted, rebuilt or stopped.

Rule used throughout: **a 200 on `/` proves a listener, not an identity.** Every
service below was identified from its process command line (`Get-CimInstance
Win32_Process` on the listening PID), then confirmed against the body it serves.

---

## 1. What is actually serving on :3000, :3001, :3002, :5183

`netstat -ano | grep LISTEN` → PID; `Get-CimInstance Win32_Process -Filter 'ProcessId=…'`
→ command line; `curl -s -D - http://127.0.0.1:<port>/` → body.

| port | PID | process | entry file | what `/` returns |
|---|---|---|---|---|
| 3000 | 744392 | `node.exe` (tsx loader) | `Jarvis-Advanced-main/server.ts` (7,348 lines, Express + vite middleware) | 200 HTML with `@refresh` HMR hook, `X-Powered-By: Express`. `/health` → `{"service":"jarvis","pid":744392,"port":3000,"node":"v23.1.0"}` |
| 3001 | 132168 | `python.exe` (3.11.9) | `trm_uefi_kernel/trm_companion_proxy.py` | 200 JSON `{"service":"trm_companion_proxy","status":"ok","port":3001,"uptime_seconds":…,"monad_anchor":"0x4D4F4E4144000001","upstreams":{"council_8022":{"reachable":true,…}}}`. `Server: BaseHTTP/0.6 Python/3.11.9` |
| 3002 | 93972 | `trm_companion_bridge.exe` | `trm_uefi_kernel/trm_companion_bridge/target/release/trm_companion_bridge.exe` (Rust, `tiny-http`) | 200 JSON `{"service":"TRM Sovereign Companion Bridge","version":"v19.001","endpoints":["/companion/status",…7 routes]}` |
| 5183 | 553540 | `node.exe` (vite) | `dashboard/` dev server (`vite.js --port 5183 --host 127.0.0.1`) | 200 HTML, title `TRM SWARM OS \| LCARS INTERFACE`, vite HMR hook |

### One extra listener worth naming

`:3001` has **two** listeners. `127.0.0.1:3001` is the companion proxy above;
`100.93.191.43:3001` (Tailscale address) is `tools/tailnet_bridge.py --listen
100.93.191.43 --target 127.0.0.1 --port 3001` (PID 661476) — a tailnet forwarder
onto the loopback proxy, not a separate application.

### Platform membership

All four are **part of the platform** and all four are started by the documented
boot: `START_TRM_PLATFORM.bat` steps `[4/9] Jarvis (3000)`, `[2/9]`/`[3/9]`
companion bridge 3002 + proxy 3001, `[7/9] LCARS Dashboard (5183)`, and
`tools/smoke_test_platform.py` gates each with a body marker (`"jarvis"`,
`"TRM Sovereign Companion Bridge"`, `"react-refresh"`).

| repo directory | serving? | verdict |
|---|---|---|
| `Jarvis-Advanced-main/` | **yes, :3000** | platform front door; proxies `/api` to kernel `:8022` (`server.ts:2043-2045`), enforces the council scope gate at `:8022/council/scope_gate` |
| `dashboard/` | **yes, :5183** | platform UI (LCARS panels); `dashboard/public/` is its static asset dir, served through vite |
| `trm_uefi_kernel/` (`trm_companion_proxy.py`, `trm_companion_bridge/`) | **yes, :3001 and :3002** | platform companion stack |
| `swarm_v2/` | **no** | the retired Python FastAPI app; would bind 8099 — not listening |
| `trm-sovereign-portal/` | **no** | unrelated publishing artefact: a static site with its own git history (`eaece9a Publish article 281 (179 articles)`); no process serves it |
| `openfang/` | **no** | vendored third-party Rust agent framework, own git repo (`acf2587 bump v0.6.9`, Apache/MIT); installed, never started by any launcher |
| `dashboard-lcars-backup/`, `public_site/` | **no** | backups/static output |

---

## 2. Python layer (`swarm_v2/`) — verdict: **retired**

Counts:

```
find swarm_v2 -name "*.py" -not -path "*/__pycache__/*" | wc -l        → 334
grep -c "include_router" swarm_v2/app_v2.py                            → 22 routers
grep -rhoE "@router\.(get|post|put|delete|patch|websocket)\(" swarm_v2/routes/*.py | wc -l
                                                                       → 269 endpoints
grep -cE "@app\.(get|post|put|delete|patch)\(" swarm_v2/app_v2.py      →   9 app-level routes
```

22 routers, largest first: `swarm.py` 65 endpoints, `system.py` 21, `kanban.py` 21,
`mesh.py` 19, `untapped.py` 16, `batch_endpoints.py` 15, `changelog.py` 14,
`learning.py` 13, `council.py` 11, `artifacts.py` 11, `verification.py` 10,
`research.py` 10, `insights.py` 10, `evolution.py` 8, `memory_routes.py` 6,
`security.py` 5, `synthesis.py` 4, `orchestrator.py` 4, `coordination.py` 3,
`system_modules.py` 1, `remediation.py` 1, `coordination_respond.py` 1.

It is a complete-looking FastAPI surface. **None of it is live.** The evidence:

1. `START_TRM_PLATFORM.bat` — step 8 is a comment, not a start:
   `:: [8/9] RETIRED — the Python Council API (8099) is no longer part of the boot.`
   with a measured G48 note: with 8099 up a hardening directive approved A12/R1;
   with it down the old path rejected A1/R13; with the native in-process evidence
   index it approves A12/R1 again **with 8099 stopped**.
2. `tools/smoke_test_platform.py` puts 8099 in `UNMANAGED_PORTS`:
   `"not started by the launcher (app_v2 refuses a second instance)"`.
3. `docs/HANDOFF-TO-ANTIGRAVITY-2026-12-05.md` §1, port table:
   `8099 | down | retired Python council. Nothing started by the launchers; do not revive it to "fix" a 404`.
4. The live kernel says so itself: `GET :8022/health` → `"python_active": false`.
5. Last sign of life: `logs/app_v2_8099.err` final write **2026-11-11 11:14:53**.
6. `netstat` shows no listener on 8099 at audit time.

**Intended to return?** No. No launcher step, cron entry or supervisor rule starts
it; the only re-enable path is the manual line quoted in the bat comment
(`set SWARM_PORT=8099 && set PYTHONPATH=… && python -m swarm_v2.app_v2`). The
Rust kernel retrieves its own evidence in-process (`evidence_index.rs`, reads
`data/council_evidence_index.json`), so nothing is waiting for it.

### The leftovers that keep it looking alive

- `launcher.py:56-58` — `"Starting API via swarm_v2/app_v2.py"` and
  `subprocess.Popen([sys.executable, "swarm_v2/app_v2.py"])`. This root-level
  launcher is **not** called by `START_TRM_PLATFORM.bat`.
- `run_v2.ps1:30` and `ecosystem.config.js:6` — `uvicorn swarm_v2.app_v2:app --port 8021`.
  `:8021` is also dead.
- 17 executable files still point at `127.0.0.1:8099` (see §6).

---

## 3. Tools — 264 files, 60 harnesses, 27 exercised

```
ls tools/*.py | wc -l        → 264     (the handoff's "263" predates tools/platform_probe.py, added 2026-12-06)
```

Classification by AST + exit contract, not by filename: a **harness** is a file whose
process exit code is the verdict (`sys.exit(main())` / `sys.exit(0 if …)` where the
value comes from checks) **and** that prints a verdict vocabulary (`RESULT: PASS`,
`PASS`/`FAIL`, `MISMATCH`, `CHECK`); a **helper library** is imports + defs + constants
with no `__main__` guard and no module-level execution; everything else is a **one-shot
script**.

| class | count | note |
|---|---|---|
| (a) harness with pass/fail exit code | **60** | 27 of them are the ones `tools/run_571_600.sh` drives |
| (b) one-shot script | **194** | builds, migrations, probes, benchmarks that report but do not assert |
| (c) helper library | **10** | `arc_serialize`, `bindingdb_serialize`, `clinicaltrials_serialize`, `eskape_serialize`, `faers_serialize`, `pdbbind_serialize`, `tptp_serialize`, `router_evaldata`, `_arc_probe`, `_arc_real` |

Suite coverage: `tools/run_571_600.sh` names 27 tools (reasoning 7, reading 10, kv 10),
**all 27 classify as harnesses**, so 27/60 of the asserting surface is exercised on a
routine run. **33 harnesses assert something and are not in that suite** — unrun checks:

- information extraction (9): `ie_coref_verify`, `ie_entity_verify`, `ie_event_verify`,
  `ie_multilingual_verify`, `ie_negation_verify`, `ie_relation_verify`, `ie_suite_verify`,
  `ie_temporal_verify`, `ie_uncertainty_verify`
- security / penetration (8): `pt_fuzz`, `pt_network`, `pt_physical`, `pt_privesc`,
  `pt_race`, `pt_sidechannel`, `pt_social`, `pt_unsafe_audit`
- platform-level (12): `smoke_test_platform`, `e2e_platform_test`, `run_ci`,
  `ledger_writer_proof`, `audit_ingest_ledger`, `test_ledger_concurrency`,
  `probe_import_binding`, `phase0_gate_split`, `fabric_audit`, `k3_label_audit`,
  `build_module_graph`, `bench_complex_tasks`
- domain / science (4): `domain1_endpoints_verify`, `domain1_phase2`, `sci_verify`,
  `suite_leads_structure`

This does not mean they are broken — `docs/HANDOFF-TO-ANTIGRAVITY-2026-12-05.md` records
`python tools/e2e_platform_test.py` at 17/17 PASS on 2026-12-05. It means a green
`run_571_600.sh` is not a green tree: two thirds of the asserting tools are outside it.

---

## 4. Docs corpus — 131 files, 43 current, 33 historical, 22 research

```
find docs -maxdepth 1 -name "*.md" | wc -l      → 131
git ls-files docs | grep -c '^docs/[^/]*\.md$'  → 130 tracked + 1 untracked (AUDIT-RUST-2026-12-05.md)
```

The handoff's "129 docs" was the 9d71afa count; the tree gained the handoff itself and
the Rust audit while this audit ran. Classification is filename date → header date →
mtime, with four manual corrections (`PLATFORM-EXECUTIVE-SUMMARY`, `VOTE-QUALIFICATION`,
`KNOWLEDGE-VERIFICATION`, `PHASE-6-GAPS` are current despite old filename/mtime dates).

| class | count |
|---|---|
| current status / audit / handoff (2026-11-25 or later) | **43** |
| historical checkpoints and dated run records | **33** |
| research notes, specs, NotebookLM sources | **22** |
| residual pre-2026-11-25 plans and references | 33 |

### The five a new agent should read first

1. `docs/HANDOFF-TO-ANTIGRAVITY-2026-12-05.md` — the measured baseline: HEAD, build
   commit, 190 kernel tests, 27/27 harness, 17/17 e2e, live port table, open decisions.
   Supersedes every older status claim.
2. `docs/PLATFORM-EXECUTIVE-SUMMARY.md` — what the platform is: one Rust binary,
   193 routes on `:8022`, 14-agent council, ternary K3 heads, 2,403-chunk continuum.
3. `docs/DATA-PATHS-2026-12-03.md` — which state is truth (ledger, turbo memory, arenas,
   `docs/`, `evidence/`) and which is regenerable. Read before deleting or rebuilding anything.
4. `docs/PLATFORM-AT-WORK-2026-12-03.md` — the platform doing real work, including where
   it fails (14 agents = 14 prompts over one scorer; both proposals NO_CONSENSUS).
5. `docs/PHASE-6-GAPS.md` — the open gap register. Current, but see stale items below:
   its early gaps were written against `:8099` and are already closed.

### Known-stale documents

- `docs/V20-MIGRATION-STATUS.md` — body is the 2026-11-07 Python-era deployment
  ("`:8099` bound", `staging/v20` source). It carries a 2026-12-03 remediation section
  that corrects the current-state claims, so the top half is history and reads as status.
- `docs/GAP-REMEDIATION-PLAN.md` — derived from the 2026-11-03 module trace. Its G3 asks
  for `GET /system/modules` to be added to `swarm_v2/app_v2.py`, and line 357 discusses
  `SWARM_PORT=8099` binding — both fixes to a service that no longer runs.
- `docs/PORT-BOUNDARY.md` — lists `swarm_v2/app_v2.py` as "the FastAPI service on :8099
  (PID 18816)", one of four *live entrypoints* whose import closure defined "live" code.
  That premise is gone; the port-boundary table inherits it.
- `docs/COUNCIL-API-ASYMMETRY.md`, `docs/CODEBASE-COMPONENT-TRACE.md`,
  `docs/PRODUCTION-READINESS-PLAN.md`, `docs/PRODUCTION-GAP-ANALYSIS.md` — same
  2026-11-03 Python-council era.
- `docs/PHASE-6-GAPS.md` — current as a register, but G3/G13 reference
  `:8099/system/modules` latency and 31–33 KB payloads from a dead service. Read the
  gap, ignore the port.

---

## 5. Ollama — running, and reachable from nothing that is live

`ollama.exe serve` (PID 779784) answers 200 on `:11434`. `/api/tags` currently lists
`bonsai2-9b:latest` (modified 2026-12-06T14:38, 2.56 GB) and `qwen3:1.7b`
(modified 2026-12-04T14:15, 1.36 GB). Left untouched, as instructed.

Call sites found by `grep -rn "11434"` over `*.py *.ps1 *.bat *.ts *.js`, excluding
`node_modules`, `staging/v20`, `SwarmOS_v6_Snapshot_extracted`, `preserved_sources`,
`openfang`:

| where | what it is | live? |
|---|---|---|
| `swarm_v2/core/llm_router.py:546` | tertiary fallback `http://localhost:11434/api/generate` after local tiers | **no** — `swarm_v2` is retired |
| `swarm_v2/core/llm_brain.py:9-38`, `neural_wall.py:152,306` | `import ollama`, `ollama.list()`, `ollama.chat()` | no |
| `swarm_v2/core/mpu.py:14`, `skills/embedding_skill.py:23` | default `OLLAMA_BASE_URL` | no |
| `Jarvis-Advanced-main/server.ts:3134, 6510` | **comments recording the removal**: "gemma4:12b on :11434 … forbidden on this host"; VibeThinker now posts to `127.0.0.1:8595` (`JARVIS_TRAJECTORY_URL`) | yes — and it deliberately does **not** call it |
| `Jarvis-Advanced-main/vibe_consensus.py:26` | standalone VibeThinker that still posts to `:11434` | one-shot script, not imported by `server.ts` |
| `Jarvis-Advanced-main/build_*_dataset.py` | training text that *describes* the old fallback | dataset content, not a call |
| `initialize_all_modules.py:277`, `ollama_offline_test.py:20`, `CHECK_TRM_STATUS.bat:8` | `/api/tags` probes | one-shot diagnostics |
| `launcher.py:99` | prints "Ollama: http://localhost:11434" | dead launcher |

**Finding:** Ollama is *installed and running* but *unreachable from platform code*.
Every call site that would actually use it lives in the retired `swarm_v2` app, in a
standalone script, or in a diagnostic. The live boot path starts no Ollama step and
`docs/HANDOFF-TO-ANTIGRAVITY-2026-12-05.md` §7 records it as a flagged contradiction of
the standing no-Ollama rule awaiting an operator decision. Note separately that `:8593`
is **llama-server**, not Ollama — it happens to load a GGUF blob out of
`~/.ollama/models/blobs`, which is a file path, not an API dependency.

---

## 6. The honest gap — what still looks live and is not

A new agent reading this tree would reasonably conclude there is a FastAPI service with
334 modules and 269 endpoints backing the web UI. There is not. The specific files that
still present as authoritative:

1. `swarm_v2/app_v2.py` — a complete FastAPI app with lifespan, middleware, 22 routers.
   Nothing binds it. Its log stopped 2026-11-11.
2. `launcher.py` — prints "Starting API via swarm_v2/app_v2.py" and spawns it. Not on the
   boot path; running it would start the retired service.
3. `run_v2.ps1`, `ecosystem.config.js` — start `uvicorn … --port 8021`, a port that has
   been dead longer than 8099.
4. `tests/test_integration_live.py:179-181` — asserts `GET :8099/health` returns
   `status == "v5_online"`. This test fails by design now; it is the clearest trap in
   the test tree.
5. `tools/master_complex_task_8099.py` — header says "PORT TARGET 127.0.0.1:8099
   (swarm_v2.app_v2, pid 29368, v5_online)" and writes
   `evidence/MASTER_COMPLEX_TASK_8099.json`. Evidence-shaped, generated by a service
   that is off.
6. `tools/bench_platform.py`, `bench_complex_tasks.py`, `test_agent_chat*.py`,
   `test_agent_battery.py`, `probe_empty_body.py` — all default to `:8099`.
7. `tools/smoke_test_platform.py` — correctly marks 8099 unmanaged, but still probes it,
   so a run prints a red "Council API (app_v2)" row that is not a platform fault.
8. `docs/PORT-BOUNDARY.md`, `docs/GAP-REMEDIATION-PLAN.md`, `docs/V20-MIGRATION-STATUS.md`
   — described in §4; each treats the Python council as a live entrypoint.
9. `evidence/ROUTE_PARITY_8022_VS_8099.txt`, `evidence/COUNCIL_8099_*`,
   `swarm_v2_artifacts/verification_proofs.json` — measurements taken against 8099,
   still readable as current proof.

Counter-evidence that a new agent should trust over all of the above: the boot script's
`RETIRED` comment, `GET :8022/health → python_active:false`, and the handoff's port table.

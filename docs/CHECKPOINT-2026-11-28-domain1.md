# Checkpoint — 2026-11-28, Domain 1 complete

**Git tag:** `checkpoint-domain1-2026-11-28` · **Commit:** `bb8978e` (G266) · branch `snapshot`
**Kernel:** `host_council_server.exe` v19.1.0-sovereign, rebuilt 2026-11-28 19:xx EST, `/health` 200
**Verification:** `tools/domain1_endpoints_verify.py` → **47/47 checks pass**, including the negative control
(artifact damaged → FAIL/500 → repaired → PASS). Evidence: `evidence/domain1_endpoints_verify.json`

---

## What is live

18 domain-1 endpoints, every response carrying its source file, byte count and SHA-256:

```
GET /domain1/suite         task inventory + the 100-task matrix
GET /domain1/leads         the three TRM leads with descriptors
GET /domain1/docking       authoritative pose (-8.086) + supersession record
GET /domain1/qsar          R2 0.4554, RMSE 1.155, n 919
GET /domain1/analogs       150 analogues, 0/150 extrapolating
GET /domain1/pharmacophore dominant 6-feature model + match
GET /domain1/spectrum      6 ESKAPE organisms (NOT 1,000 strains)
GET /domain1/safety        Tox21 / hERG proxies, refuses to overclaim
GET /domain1/audit         structural self-audit, verdict PASS
GET /domain1/md            ligand MD, CONSERVING, is_task_2 false
GET /domain1/tox           Tox21 12 endpoints, Ames ABSENT
GET /domain1/pk            t1/2 1.386 h, F recovery 0.591, task 35 refused
GET /domain1/faers         421,405 reports, engine_validated false
GET /domain1/pathway       14/14 UniProt accessions, LpxC P0A725
GET /domain1/protocols     8 wet-lab protocols, 3 acceptance criteria each
GET /domain1/genomics      500 alignments, 53.8% identity, 37 conserved
GET /domain1/rules         biofilm heuristic, combination plan, PBPK refused
GET /domain1/regulatory    3 verified dockets, 1 recorded 404, 7/8 IND gaps
GET /domain1/analysis      12 waters (4 bridging), resistance fixation 0.55
```

## Final tally of the 100 tasks

**DONE 21 · DESIGN 9 · PARTIAL 19 · HEURISTIC 7 · REFUSED 7 · BLOCKED 13 · TODO 24**

Refusals: 2 (in-site MD), 28 (DILI engine failed controls + compound never marketed), 33 (PBPK), 35 (HED, no NOAEL),
57 (flux), 84 (EMA not fetched), 86 (no regulatory DB queried).

## Source documents

| file | purpose |
|---|---|
| `docs/NOTEBOOKLM-SOURCE-DOMAIN1.md` | high-level narrative source for audio / video / slides |
| `docs/DOMAIN-1-AUDIT-1-100.md` | full 100-row matrix, per-task status and reasons |
| `docs/DOMAIN-1-INTEGRATION-PLAN.md` | phased plan and the downloads that unblock work |
| `docs/DOMAIN-1-REGULATORY-DOSSIER.md` | tasks 81-90 with verified citations and the IND gap table |
| `docs/DOMAIN-1-WETLAB-PROTOCOLS.md` | tasks 92-99, 8 designs |
| `docs/VOTE-QUALIFICATION.md` | the quorum rule behind every published verdict |

## How to resume

1. `curl -s http://127.0.0.1:8022/health` → expect 200. If down: `schtasks /Run /TN SwarmKernel`.
2. `python tools/domain1_endpoints_verify.py` → expect 47/47. If not, read `/domain1/audit` first.
3. Kernel rebuild order: disable `SwarmKernel` → `POST :8022/platform/shutdown` with `X-Council-Token` →
   wait for process count 0 → `cargo build --release` **inside** `trm_uefi_kernel/host_council_server` →
   re-enable → run. Verify with `CARGO_TARGET_DIR=../target/verify cargo check` first so the live exe is not locked.

## Deliberately not committed

Other agents share this tree. These were left alone and are **not** mine:
`Jarvis-Advanced-main/user_data/**/semantic_graph.json`, `data/{ddr_scan_state,kanban_board}.json`,
`swarm_v2_federation/registry.json`, `trm_uefi_kernel.efi`, `trmboot/trmboot_pe.efi`,
`trm_uefi_kernel/host_tranche/src/{continuum_pbft,pbft_consensus}.rs` (deleted), and untracked
`datasets/`, `logs/gpu_watch*.jsonl`, `tools/gpu_watch*.ps1`, `openfang/`, `trm-sovereign-portal/`.

`docs/NOTEBOOKLM_SOURCE.md` was already modified before this session and was left untouched.

## Highest-value next step

The FAERS refusal is one standardised drug-name mapping (RxNorm) away from becoming a measurement. That single table
would convert task 28 from a refusal into a result, and it is the cheapest unblock on the list.

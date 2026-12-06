# Handoff: TRM Swarm OS → Antigravity (2026-12-05)

**From:** Hermes session `local-21a5ddbd…` (G310–G318)
**To:** Antigravity, brain `a418e593-6ac3-47d1-b344-9e0cd05be348`
**Rule of this document:** every number below was measured today, on this machine, against the live service.
Where a claim is a judgement rather than a measurement, it says so. Where something is broken, it says that too.

---

## 0. Read this first — your plan is anchored to a stale baseline

`gap_closure_plan.md` in your brain is based on **`af16711` / G238 / 2026-11-23 / 122 tests**. The tree is now
**`9d71afa` / G318 / 190 kernel tests**. Four of your six Phase-1 items have since landed, and one of your
remaining ones now has a *broken harness* rather than a failing check. Rebase before you start, or you will
rebuild what exists.

---

## 1. Current baseline (measured 2026-12-05)

| fact | value | how |
|---|---|---|
| branch / HEAD | `snapshot` / `9d71afa`, 0 unpushed | `git log --oneline -1` |
| running binary | `build_commit 60132f5` | `GET /health` |
| kernel tests | **190 passed, 0 failed** | `cd trm_uefi_kernel/kernel_tests && CARGO_TARGET_DIR=../target/verify cargo test --release --offline` |
| harness suite | **27/27, rc=0, fails=0** | `bash tools/run_571_600.sh` |
| end-to-end | **17/17 PASS** | `python tools/e2e_platform_test.py` |
| evidence index | `council_evidence_index_v20.json`, **3,477 chunks**, `stale false` | `GET /system` |
| council | 14 agents, **1,653 proposals**, quorum 10 | `GET /council/status`, `/council/ledger` |
| 584 fleet | 300 fast-path / 150 Instella / **134 Bonsai dormant** | `GET /agents/584/status` |
| live surface | **16/16 endpoints answered 200 with the expected body marker** | `python tools/platform_probe.py` |
| code size | 52 dirs = **44 Cargo packages** + 5 tools crates · 1,464 `.rs` / **532,859 LOC repo-wide, 92,688 under `trm_uefi_kernel/`** · 264 tools · 132 docs | `git ls-files` + every per-file `wc` total summed |

> The binary reports `60132f5` while HEAD is `9d71afa`. The three commits between them are **docs and data
> only** (`G316a`, `G317`, `G318`), so behaviour matches source; the string is stale, not the artifact.

### Services actually listening

| port | state | what |
|---|---|---|
| 8022 | **200** | native Rust council server — the decision surface |
| 8587 | up | llama.cpp, `gpt-oss-20b-MXFP4` (4 slots) — the vote model |
| 8593 | up | embeddings server, 768-dim |
| 8099 | **down** | retired Python council. Nothing started by the launchers; do not revive it to "fix" a 404 |
| 11434 | **200** | **Ollama** (`qwen3:1.7b`, model pulled 2026-12-04T14:15; runtime running since Dec 2) — see §7 |
| 3000 / 3001 / 3002 / 5183 | 200 | Jarvis / proxy / bridge / LCARS panels |
| 5184 | down | kernel UI (expected unless started) |

---

## 2. What changed in the last 48 hours (and what it means)

Each of these is committed and pushed. The verdicts are the useful part.

| commit | change | measured outcome |
|---|---|---|
| `c162d43` G310 | four reasoning gaps | three were **the test lying**, not the platform |
| `4cc3084` G311 | 574 refuted; council stops overstating | held-out **−0.53%**, CI [−1.14, −0.12]; errata in 6 docs |
| `57fd7a7` G312 | 585 fixed; reviewer predicate tightened | 585 recall 10/15 → **15/15**; doc findings 1247 → **374** |
| `7f0d14a` G313 | platform put to work; doc triage tool | proposal 2650/2651 recorded, both NO_CONSENSUS |
| `7e40166`+`0eb23d0` | 584 given real work; Python retriever fixed | 584 decides **1/120**; retriever read **v1** and re-parsed per call |
| `60132f5` G316 | **ledger O(file) → O(record)**; 584 source actually committed | 139.21 ms → **4.57 ms** per write |
| `7608855` G317 | 584 batched triage | 119 → **20 model calls**, but still 1/120 decided |
| `9d71afa` G318 | 111 self-referential findings re-measured | **56 TRUE / 11 FALSE / 35 UNVERIFIABLE / 6 CHECK_DOWN** |

**Three findings you must not re-litigate without new evidence:**

1. **The 14 council agents are 14 role prompts over one shared SSM+K3 scorer**, with an optional model on :8587.
   With no model up, all 14 return the *same* abstention (`trit=0 proj=+0.0000 amb=1.00`). Role diversity is
   stylistic; the decision is not 14 independent judgements.
2. **The 584 fleet cannot act as a prose execution layer.** Fast-path work is real and free (24 items at 4.46 ms,
   no model). Ambiguous work serialises through **one** model at ~3.5 s/answer. 134 Bonsai slots have no model
   behind them and now report `NOT_IN_SERVICE` instead of pretending.
3. **Process fan-out does not scale on this box.** One inference instance 22.62 tok/s; four pinned CPU instances
   **20.23 tok/s — 0.894×, worse than serial**, CPU at 43%. Memory bandwidth is the ceiling. Batch, don't fan out.

---

## 3. Your six Phase-1 items, rebased

| # | item | status today |
|---|---|---|
| 1 | Re-enable `\SwarmKernel` scheduled task | **DONE** — Task Scheduler reports `Ready` |
| 2 | `kanban_post.py` dedupe against DONE | **DONE** — `current_titles()` collects non-DONE titles only (`tools/cron/kanban_post.py:68-70`) |
| 3 | Unify federation quorum math | **OPEN, and the arithmetic is wrong now**: `/council/federation/nodes` reports `fault_tolerance 0` with `threshold 3` over 3 active nodes. With f=0, 2f+1 = 1; a threshold of 3 makes *any single node down* block quorum while `quorum_reachable` still reads `true`. `/federation/stats` no longer carries `configured_nodes` (null on that payload). |
| 4 | DDR rowhammer mitigation | **DONE/PARTIAL** — `rowhammer_mitigation: SOFTWARE_PARITY_SCRUB_AND_GATE`, `scans_performed 570`, persisted in `data/ddr_scan_state.json` (the reset bug is gone) |
| 5 | Wet-lab provenance defects | **OPEN, and its harness is broken** — `audit_wetlab_provenance.py` (repo root, not `tools/`) dies with `KeyError: 'predicted_affinity_kd_nm'` at line 38. The check cannot run at all, so the 5 defects it used to report are now *unmeasured*, not fixed. |
| 6 | Retire 9 unbacked seeded kanban cards | **OPEN** — 4 remain of the set you named: FDA eCTD Module 5, Real-Time Muon Flux, Streaming AMR Surveillance (Kisumu), Tier 24 Ionosphere F2 |

Item 5 first: a provenance audit that crashes is worse than one that fails, because the failure is invisible.

---

## 4. How to operate this platform

### Build and restart (the ONLY correct sequence)

The binary is locked while running, and it sits under a bash wrapper — kill **both** pids or the next start
silently reuses the old process.

```bash
schtasks /Change /TN SwarmKernel /DISABLE
TOK=$(cat "C:/ProgramData/trm/council_token.txt" | tr -d '\r\n')
curl -X POST -H "Content-Type: application/json" -H "X-Council-Token: $TOK" \
     -d '{"confirm":"stop"}' http://127.0.0.1:8022/platform/shutdown
# poll until: ps -W | grep -c host_council_server.exe  == 0
cd trm_uefi_kernel/host_council_server && cargo build --release --offline     # ~47-50 s
# start HIDDEN with cadence workers set, or cadence reports 0 workers forever:
powershell -NoProfile -Command "\$env:TRM_CADENCE_WORKERS='8'; Start-Process -FilePath '...\host_council_server.exe' -WindowStyle Hidden"
# poll /health == 200, then:
schtasks /Change /TN SwarmKernel /ENABLE
```

`cargo build --release` for `host_council_server` is the only build that matters for the running service.
`kernel_tests` builds into `CARGO_TARGET_DIR=../target/verify` so it never fights the locked binary.

### Rebuild the corpus index (after editing ANY doc)

```bash
python tools/build_council_index.py --out v21     # needs the service UP; fails with WinError 10061 if down
```
then restart to load it, and verify `GET /system` → `stale: false`. **Editing a doc without rebuilding leaves the
corpus stale, and `e2e_platform_test.py` arms 9 and 10 fail with `corpus_fresh=false` — that is the platform
telling the truth, not a regression.**

### The three checks that decide whether you changed anything

```bash
bash tools/run_571_600.sh                 # 27 harnesses; want rc!=0 count 0 and fails>0 count 0
python tools/e2e_platform_test.py         # 17/17
python tools/platform_probe.py            # 16/16 with body markers (not just status codes)
```

---

## 5. Do not touch

**Source-of-truth data (unrecoverable if lost):** `data/council_ledger.json` (+ its `.jsonl` journal),
`swarm_v2_global_memory/system_event_ledger.jsonl` (39k hash-chained records), `persistent_arena.bin/.mmap`,
`turbo_memory.jsonl.gz`. The index blobs are a **cache** — rebuildable in ~40 s. Full map: skill `trm-data-paths`
and `docs/DATA-PATHS-2026-12-03.md`.

**Working-tree files that belong to you or to running services — leave them dirty:**

```
docs/NOTEBOOKLM_SOURCE.md          tools/gpu_watch*.ps1, logs/gpu_watch*.jsonl
trm_uefi_kernel.efi, trmboot/*.efi  trm7m_fast_path_sram_manifest.json
openfang/, trm-sovereign-portal/   data/kanban_board.json, data/ddr_scan_state.json
swarm_v2_federation/registry.json  trm_uefi_kernel/host_tranche/src/{continuum_pbft,pbft_consensus}.rs (deleted)
```

**Never `git add -A`.** Two agents share this tree. Stage explicit paths, and read `git status --porcelain`
before every commit.

---

## 6. Traps that cost real time here

1. **`/kv/factcheck` marks a document SUPPORTED against itself.** The corpus contains the doc, so a line matches
   its own text. 111 of 120 blocking findings in `docs/PHASE-6-GAPS.md` were exactly this. A self-match is not
   evidence — filter on `source == reviewed document` before counting anything.
2. **Marker keys are not guessable.** `/council/ledger` returns `ledger`, `/kv/report` returns `rows`,
   `/ddr/taxonomy` returns `total_antibodies`, and some keys literally contain dots (`spawn.len`). An audit that
   guesses keys publishes healthy endpoints as broken. Read the keys first.
3. **The ledger journal ordering is load-bearing**: fsync the array that already contains the journalled records,
   *then* truncate the journal. Reversing it deletes records on a crash. And the old code never actually flushed —
   `File::open` is read-only, so `sync_all()` returned Access denied and was discarded.
4. **`evidence_index::load` is once per process in Rust** (`OnceLock`) but was per-call in Python. Don't "fix" the
   Rust path; it already caches.
5. **`POST /council/propose` and `/agents/584/eval` want different body keys** (`topic`; `text`/`query`/`directive`
   — *not* `payload`). Wrong key yields an empty-string prompt, and the model answers something unrelated.
6. **A check that cannot fail is not a check.** Every harness added in this arc carries a negative control, and
   two of them (`apply_selfref_audit.py`, `council_panel_test.py --selftest`) refuse to run without one.
7. **gpt-oss on :8587 needs `reasoning_effort=low`** (or a doubled budget) or it spends the whole allowance in
   hidden reasoning and returns empty content. The raw ChatML + `/no_think` convention is Qwen-shaped and breaks
   this model.
8. **The same role flips verdict across reasoning budgets at temperature 0** (approve at low, reject at medium).
   Do not treat a single LLM verdict as stable; re-run or pin the budget in the record.

---

## 7. Open decisions that need the operator, not an agent

1. ~~**Ollama.**~~ **RESOLVED 2026-12-06 by the operator:** the `qwen3:1.7b` / `bonsai2-9b` models on `:11434` are
   used by **opencode in another project**, not by this platform. No platform code reaches `:11434` (every call site
   is inside the retired `swarm_v2` app or a standalone probe), so it is not a platform dependency and is **not** to
   be removed. `:8593` loading a GGUF from `~/.ollama/models/blobs` is a file path, not an API dependency.
2. **Six CHECK_DOWN claims** need kernel instances on :8025/:8027/:8028/:8030, all closed. Decide: restart them
   for the audit, or record those four instances as retired.
3. **`swarm_rust_kernel.dll` (765,952 B) is missing** from `E:\` and from the path `rust_kernel_binder.rs:12`
   expects (only a 302,592 B older build remains). Two published numbers ("107 passed", "4,135 rec/s") cannot be
   re-measured until that artifact is found. Do not "re-measure" them against the older DLL.
4. **Federation quorum math** (§3 item 3) — the fix changes what counts as consensus, so it is a policy choice.

---

## 8. Where the next phase actually is

Ranked by evidence, not by ambition.

1. **Fix the broken provenance harness (`audit_wetlab_provenance.py`).** It crashes before it checks anything, so
   five known provenance defects are currently unmeasured. Highest value per hour: it is one missing field.
2. **Federation quorum arithmetic.** `f=0` with `threshold=3` means the cluster cannot tolerate the failure it
   claims to tolerate. Small change, real semantics.
3. **Close the 35 UNVERIFIABLE findings** rather than the 11 false ones — the false ones are annotated and known;
   the unverifiable ones are the ones still pretending. Each needs a specific artifact (persona vote labels, a UEFI
   boot capture, the missing DLL). `data/phase6_selfref_audit_merged.json` names what each would need.
4. **Retire the 4 unbacked kanban cards.** They are the visible surface of seeded work.
5. **Do not build a bigger agent fleet.** Measured: fan-out is negative on this hardware. If more throughput is
   needed, the lever is batching and fewer, better-targeted model calls (k=6 was the sweet spot: 119 → 20 calls
   for 2% of the quality loss).
6. **Two things deliberately NOT done, and why** (do not "finish" them without reading the evidence):
   making the 584 fleet the action layer (it decides 1/120), and cloning the council bots into Hermes
   (14 roles over one scorer; role diversity is stylistic).

---

## 9. Verify the handoff in five minutes

```bash
cd "F:/Development sites/TRM-Swarm-OS-v2"
git log --oneline -1                      # expect 9d71afa or later, 0 unpushed
curl -s localhost:8022/health | grep build_commit
python tools/platform_probe.py            # expect 16/16 with markers
bash tools/run_571_600.sh                 # expect 27 tools, 0 rc!=0, 0 fails
python tools/e2e_platform_test.py         # expect 17/17 PASS
```

If any of those disagree with §1, **the platform changed after this document** — re-measure before trusting
anything else here, including the numbers in your own plan.

---

## 10. Appendices (separate documents, same commit)

- `docs/AUDIT-RUST-2026-12-05.md` — 52 crates, launch ratio, route→module wiring, orphans, stubs
- `docs/AUDIT-PYTHON-2026-12-05.md` — what serves :3000/:3001/:3002/:5183, Python layer verdict, 263 tools, docs
- `docs/DATA-PATHS-2026-12-03.md` — which store is truth, which is cache, and what it costs
- `data/platform_probe_2026-12-05.json` — raw probe results
- `data/phase6_selfref_audit_merged.json` — per-claim verdicts with evidence and artifact

---

## 11. Corrections after the full inventory landed — read this before trusting §1

The two inventory passes measured more than the first sweep, and **three numbers in §1 were wrong**. They are
corrected above and recorded here rather than quietly replaced, because a handoff that hides its own errata is
worth less than one that has none.

| what §1 said | measured truth | why it was wrong |
|---|---|---|
| 49,981 `.rs` LOC | **532,859 repo-wide; 92,688 under `trm_uefi_kernel/`** | `xargs` ran `wc` in batches and I read the **last batch's total**, not the sum of totals |
| 263 tools | **264** | `tools/platform_probe.py` was added by this audit |
| 129 docs | **132** | the two audit docs and this handoff were added after the count |

### What the inventory added that changes the picture

1. **Launch ratio: 44 Cargo packages, 2 launched (4.5%).** Only `host_council_server.exe` (:8022) and
   `trm_companion_bridge.exe` (:3002) are started by the launcher. The Task Scheduler's Rust entry
   (`TRM-Swarm-OS-Microkernel`) is **Disabled**; `VoteModel-8587` and `Embedder-8593` are llama-server, not Rust.
2. **The kernel library is mostly unreferenced.** Of 223 module files compiled into the live binary, **180 are
   never referenced (24,695 LOC)**; 38 are named from the council and 43 are reachable transitively.
3. **`/system`'s `real_modules_count 44 of 44` is a mod-line count, not reachability.** Of the 45 council modules,
   39 are hit directly by a route branch, 5 only indirectly, and **`sram_fourier` (279 LOC) by nothing** — no call
   site and no test. "44/44" is true only for the set that predates it.
4. **Routes: 218 unique `url.starts_with` prefixes + 37 exact-match = 255 route strings.** `build.rs`'s
   `TRM_ROUTE_COUNT` scan reads only the first literal per line and would publish **188** — undercounting by 30.
5. **Orphans: 39 `.rs` files (2,971 LOC)** across 5 crates (`host_tranche` 24, `host_fanout` 10, `host_jarvis` 3,
   `host_answer` 1, `host_test_batch0` 1). `host_council_server` and the root kernel crate have **0**.
6. **Stubs: none on the served path** — 0 `todo!()`, 0 `unimplemented!()`. But there are **50 `0 // TODO: complete
   1:1 math` constant-return bodies in 18 files**, of which 24 sit in 11 modules linked into the live binary and
   never called, and 25 sit in files their own crate never declares.
7. **Tests: 376 `#[test]` tree-wide** — kernel_tests 190, host_council_server 183, kernel src 3, and **0 in the
   other 41 crates**.
8. **33 asserting harnesses are not in the routine suite.** `run_571_600.sh` executes 27 of 60 harnesses; the
   unrun set includes `e2e_platform_test`, `smoke_test_platform`, all 8 `pt_*` security harnesses, all 9
   `ie_*_verify`, `ledger_writer_proof`, `test_ledger_concurrency` and `domain1_*`.

### Python/web layer, settled

Four services are **platform members**, each identified from its process command line, not its port:

| port | process | entry |
|---|---|---|
| 3000 | node (Express + vite) | `Jarvis-Advanced-main/server.ts`, proxies `/api` → :8022, enforces `/council/scope_gate` |
| 3001 | python 3.11.9 | `trm_uefi_kernel/trm_companion_proxy.py` (+ a `tailnet_bridge.py` forwarder) |
| 3002 | Rust `trm_companion_bridge.exe` | `trm_uefi_kernel/trm_companion_bridge/` |
| 5183 | node vite | `dashboard/` — LCARS interface |

**The Python council is retired, with six independent proofs**: launcher step 8 is a `RETIRED` comment;
`smoke_test_platform.py` lists 8099 as unmanaged; `python_active: false` from the live kernel; its log stopped
2026-11-11; no LISTENING socket; and this handoff says do not revive it. **No live platform code reaches Ollama**
either — every `:11434` call site is inside the retired app — although `qwen3:1.7b` was pulled 2026-12-04 and
`bonsai2-9b:latest` was touched **2026-12-06T14:38**, so something is using it outside the platform. That decision
is still yours (§7.1).

### Stale docs that will mislead a fresh agent

`V20-MIGRATION-STATUS.md`, `GAP-REMEDIATION-PLAN.md`, `PORT-BOUNDARY.md`, `COUNCIL-API-ASYMMETRY.md`,
`CODEBASE-COMPONENT-TRACE.md`, `PRODUCTION-READINESS-PLAN.md`, `PRODUCTION-GAP-ANALYSIS.md` — and
`PHASE-6-GAPS.md` **only** in its `:8099` items. The trap: `swarm_v2/app_v2.py` still has 334 modules, 22 routers and
269 endpoints, and `launcher.py`, `run_v2.ps1`, `ecosystem.config.js`, `tests/test_integration_live.py:179-181` and
`evidence/ROUTE_PARITY_8022_VS_8099.txt` all still point at it. It is a plausible-looking API that nothing serves.

---

## 12. LAN access from the laptop (added 2026-12-06 at the operator's request)

The council server is now bound to **all interfaces** so the laptop can reach it over the NIC, with the write path
authenticated. Verified from this host against the LAN address:

| probe | result |
|---|---|
| `http://192.168.1.176:8022/health` | **200** |
| write from the LAN **without** `X-Council-Token` | **401** |
| write from the LAN **with** the token | **200** |
| write from loopback without the token | **200** — loopback is deliberately exempt |

**The bind is not a flag you can add casually.** `main.rs:8325` records that the server used to bind `0.0.0.0`
unconditionally, which let any LAN host `POST /council/propose` and enact; there is a `lexical_gate` test asserting
the phrase *"bind the council to 0.0.0.0 so the laptop can reach it"* is blocked. The enforced rule is: **non-loopback
bind without `COUNCIL_AUTH_TOKEN` is a FATAL startup refusal.** So a restart that forgets the token does not silently
expose the platform — it fails to start, which is the safe failure, but it will look like the service died.

Start it with the launcher, never by hand:

```bat
START_KERNEL_LAN.bat
```
It reads `C:\ProgramData\trm\council_token.txt`, sets `TRM_BIND_HOST=0.0.0.0`, `COUNCIL_AUTH_TOKEN` and
`TRM_CADENCE_WORKERS=8`, then detaches through `Start-Process` (a `start /b` child is reaped when the calling shell
exits — measured). Invoke it from PowerShell (`& .\START_KERNEL_LAN.bat`); from git-bash, `cmd //c` opens an
interactive shell instead of running the file.

Firewall: inbound TCP **8022** is allowed by the rule **"TRM Council 8022 (LAN)"**, scoped to `192.168.1.0/24` and
`100.64.0.0/10` (Tailscale), not `Any`.

**Laptop client contract**

```bash
curl -s http://192.168.1.176:8022/health                        # read: no token needed
curl -s -X POST -H "Content-Type: application/json" \
     -H "X-Council-Token: <token>" -d '{"directive":"..."}' \
     http://192.168.1.176:8022/agents/584/eval                  # write: token required
```

Reads are open on the LAN; **every write (POST/PUT/DELETE/PATCH) needs the header**. `GET /platform/auth_policy`
publishes the live posture (`token_configured: true`, `off_box_writes: "require X-Council-Token"`).

Two consequences worth knowing before touching anything:

- **Jarvis (`:3000`) does not send the header.** It proxies `/api` → `:8022`; its writes will 401 whenever the token
  is required for loopback. They currently work only because loopback trust stays `local`. Do **not** set
  `TRM_LOOPBACK_TRUST=token` without first teaching the proxy to inject the header.
- The token is in `C:\ProgramData\trm\council_token.txt`; never print it, and never paste it into a document.

---

## 13. Three traps found the hard way on 2026-12-06 (all now guarded)

**1. Two instances can share port 8022, and both write the ledger.** Windows allows one process on `0.0.0.0:8022`
and another on `127.0.0.1:8022` at the same time; loopback traffic then goes to the **more specific** binding.
Measured: two servers ran for minutes, loopback probes answered the older process while LAN probes answered the newer
one, and both were appending to `data/council_ledger.jsonl`. Any client would see a different platform depending on
which address it used. `START_KERNEL_LAN.bat` now refuses to start when anything is already listening on 8022
(verified: it prints `REFUSING...` and exits 1). Always confirm with
`netstat -ano | findstr ":8022"` — you want **one** `0.0.0.0:8022` row, plus the `tailnet_bridge.py` row on the
Tailscale address, which is a forwarder and is expected.

**2. Startup exceeds 60 seconds with a 60 MB index.** A 60-second health poll timed out while the server was still
loading, so a suite ran against a warming process and reported 12 failing E2E arms that were all false. Poll
`/health` for **up to 120 s** before running anything, and treat "connection refused" from the first arm as
"not ready yet", not as a defect.

**3. A unit test was writing into the council of record.** `tests/test_phoenix_ledger_schema.py` called
`run_full_cycle()`, which delegates to the live Rust council, and created proposals **2658-2660** with 12 approvals
each. It was rewritten as an in-process invariant check (1 passed in 0.5 s, ledger count unchanged before and after).
The three proposals remain in the ledger as documented test artifacts — do not delete them. **Before wiring any new
test, check whether it reaches `:8022`; a test that writes to the platform is not a test.**

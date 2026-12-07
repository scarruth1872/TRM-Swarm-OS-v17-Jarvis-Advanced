# Stub decisions — the eight remaining kernel stubs, 2026-12-06 (G339)

Each of these was a `0 // TODO: complete 1:1 math` body with no caller. The question asked of every one was
*what was it created FOR* — answered from the module, its Python oracle and the docs, not from the filename.
Verdicts are **WIRE** (real behaviour that needs a surface), **PORT** (real maths worth porting) or **LABEL**
(a spec/constant table, or a claim the platform has already withdrawn).

The rule applied throughout: a value is *measured*, *declared constant*, or *null with a reason*. A module whose
oracle is a literal is not a measurement, so porting it would manufacture a number — the failure G337 refused for
the Infinity Cache.

## Labelled, with the evidence that decides it

| module | what it is | why it is not ported |
|---|---|---|
| `neuro_continuum` (30) | self-styled "Neuro-Dynamic Evolution Engine" + "blockchain-style" ledger | The oracle's state is three literals — `generation = 201`, `total_steps = 1_414_035`, `plasticity = 0.000581` (`swarm_v2/core/neuro_continuum.py:16-19`); `evolve()` states in its own comment that it does not perturb weights ("For now: track the evolutionary state"), and the "blockchain-style" ledger stores plain dicts with no hash or prev-link. `docs/PHASE-6-GAPS.md:6344` already forced its dashboard to be stamped **SIMULATED**. Nothing measured exists to port. |
| `hf_brain` (25) | transformers inference wrapper, "executive layer in CognitiveStack" | The docstring says `google/gemma-3-270m-it` (`hf_brain.py:3`) while the code pins `microsoft/phi-4` (`:24`) — two different models, and transformers is not installed for the agent interpreter. A no_std kernel cannot host torch; the only portable content is two booleans. The docstring's "used as the executive layer" claim is also false: no `hf` backend exists in `llm_router`. |
| `lobster_shell` (58) | command whitelist + approval-gated pipelines | The "human-in-the-loop" gate unconditionally returns True (`lobster_shell.py:68` — "Default: auto-approve (queue is for audit trail)"), so it is an audit log, not a gate; and `subprocess.run(shell=True)` has no UEFI equivalent. The Rust copy had also zeroed all three tables (11 allowed commands, 6 blacklisted paths, the queue path). `docs/PORT-STATUS.md` already classifies it HOST-ONLY. |
| `meta_orchestrator` (15) | supervisor over proactive loop + task/resource arbiters | The task-execution branch is a bare `break`: `while active_tasks_count < concurrency_limit:` then `break` with the comment "Dequeue and execute next task" (`meta_orchestrator.py:57-61`) — the work was never written. Nothing in `swarm_v2/` ever calls `.start()`, so its status route reports a singleton that never ran. There is no behaviour to port, only host asyncio. |
| `microkernel_chat_bridge` (52) | "routes all chat through THz K3 → Radix-Trie → engine_team" | It imports only `time, asyncio, json, hashlib, pathlib, dataclasses, typing` (`:5-8`) — THz, radix and engine_team are never imported or called; the pipeline is asserted in the reply text (Tier 5) rather than executed. Its numbers are canned strings ("14 agents online, 227 commits", "13.9M steps/s"), and `docs/AGENT-CHAT-INTELLIGENCE.md:53` shows that sentence is boilerplate emitted after the question is stripped. Dead, and duplicated live at `routes/swarm.py:132`. |

## Wired

| module | what was wired | what it replaced |
|---|---|---|
| `resource_arbiter` | the nine-entry `MODEL_SIZES` table (was `MODEL_SIZES: u64 = 0`), `estimate_size_gb` (substring match in declaration order, 4.0 fallback as the oracle), `fits_budget`, `headroom_gb` — and an honest answer where the platform used to publish a figure | `/system/resources` and `/mesh` published **`vram_used_gb: 1.12`** and `allocated_gb: 1.12 / utilization 9.33 %` as if measured (`main.rs:6724`, `:6758`, `:6625`). Nothing on this host reads VRAM allocation: the oracle parses `ollama ps` (not installed, and Ollama is excluded by doctrine) and HWiNFO64 SM2 carries voltage rails only. Those are now `null` with that reason, and the 12 GB total is marked `declared_constant`. `acquire_slot()`'s unconditional `return True` was **not** ported — a kernel that cannot evict must not grant a slot. |
| `reconnaissance_daemon` | `POST /native/reconnaissance/score` over `fnv1a_fold` / `word_hashes` / `topic_relevance` | The only genuinely computed maths among the eight: FNV-1a 64 over case-folded whitespace tokens, Jaccard over sorted hash sets. It already existed but was reachable only through `GET /parity/probe`, so it could not be used. Live: `ternary logic` scores 1.0 / 0.5 / 0.0 against identical / partial / disjoint docs. The **daemon** around it (thread, 24 h loop, web search) stays host-only: its "research" is one search call and its `sources` are the query string. |

## Refused, and why the distinction matters

`cognitive_stack` is the one that could go either way, so it is held: the bounded `h_cycles` tuning
(1..6, thresholds 5.0 s latency / 0.5 harmony) is real integer arithmetic, but its only harmony source is a default
of 1.0 — `tune_recursion_depth` has no caller — so wiring it would publish a tuning loop that never tunes. Its
"TRM reasoning" output is `ord(c) % 12` (`cognitive_stack.py:129`, `:144`), a character-code lookup labelled as
recursive reasoning; that is not portable as anything but a stub. Wire it when a real harmony score exists.

## Registry corrections

`module_registry_generated.rs` called `neuro_continuum`, `hf_brain` and `lobster_shell` **PORTED** while every body
returned 0 and every table was a zero literal. The classifier only asked whether a file carried `// MANUAL`
markers. It now also requires that no body is a `TODO: complete` stub and that no `pub const TABLE: u64 = 0;`
has replaced a data table. Those three are now SKELETON; `resource_arbiter` is REAL; `reconnaissance_daemon` stays
PORTED, which is now true.

## Literal figures on served paths — fixed in G340

Each of these was a fixture presented as telemetry. All are now a measured number or a `null` with the reason,
and `tools/e2e_platform_test.py` arm 23 fails if one comes back:

| endpoint | was | now |
|---|---|---|
| `/infrastructure` | `self_healing: "ACTIVE"`, `watchdog: "ARMED_ZERO_DRIFT"`, `uptime: "100%"` on three components, two history rows (a 0.48 ms check and "1,801 patterns" against `/ddr/stats`' 7 distinct rules) | `self_healing` and `watchdog` are `null` with reasons — no self-healing state machine and no in-process watchdog exist; uptime is `process_uptime_secs()`, the same clock `/health` uses; nodes are `IN_PROCESS` with that shared uptime, because they are components of one process, not three hosts; history is empty with a note that no event log is kept |
| `/infra/health` | `cpu_temp_c: 44.5`, `vram_allocated_mb: 1120.0`, `fan_rpm: 1200`, `restarts: 0`, one restart-history row | all `null` with the sensor path named: HWiNFO64 SM2 is read for voltage-unit labels only, no VRAM or fan telemetry is wired, and this process does not count restarts. Uptime is measured |
| `/mesh` | `ping_ms: 0.12` on every node | `null` with `ping_source` — these are in-process agents; there is no hop to time |
| `/system/resources` | `optical_phonon_thz: 15.53` with no provenance | unchanged value, now `optical_phonon_source: declared_constant` — a silicon phonon frequency is a material constant, not something this host measures |

`POST /infra/toggle` also answered `{"status": "TOGGLED", "running": true}` while changing nothing. It now returns
**501 NOT_IMPLEMENTED** with the reason: a write that reports success without an effect is worse than one that
refuses, and there is no watchdog or self-healing loop in this process to toggle.

`GET /swarm/spatial/entanglement` published `coherence` 0.998 / 0.995 / 0.999 with states like
`BELL_STATE_PHI_PLUS`, attributed to `Archi`/`Shield`, `Logic`/`Verify`, `THzGateway`/`Pulse` — three pairs chosen
by hand, three numbers with no source. **Fixed in G342.** Agents cannot be entangled in any sense this host can
measure, but their *decisions* can be correlated, and that is measurable from `data/council_votes.jsonl`: for every
pair, over the proposals **both** voted on (minimum 3), the endpoint now reports raw agreement, the agreement two
independent agents with the same marginals would score, and the chance-corrected excess (`kappa`), ranked by
`kappa` because raw agreement is dominated by the base rate.

Live, from 40 proposals × 14 agents (91 pairs scored): `Archi`–`Verify` raw **0.9737** against expected
**0.3359** → **kappa 0.960**; the same for `EventLedger`–`Shield`; `Orchestra`–`Pulse` 0.9474 / 0.3518 → 0.919.
An independent Python implementation written from the kappa definition reproduces all 91 pairs identically.

That number is worth reading as a finding about the council, not a success: **the 14 agents agree on ~97 % of
proposals with kappa ≈ 0.96**, so a council vote is close to one vote repeated fourteen times. It is consistent
with `docs/AGENT-CHAT-INTELLIGENCE.md`'s "one 1.5B model wearing 15 name badges" and with council verdicts not
being validation. Coupling that high is a property to investigate (shared prompt, shared decision path), not a
fabric to celebrate.

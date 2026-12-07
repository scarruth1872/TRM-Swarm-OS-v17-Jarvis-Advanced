# Node inventory and combined capability — 2026-12-07

Four nodes, four different builds, each set up to prove the platform runs on that hardware. This records what each
one **is**, what it **actually serves**, and what the federation gets that no single node has. Every row is a
measurement from today; a claim without one is marked *declared*.

Method: `tools/node_inventory.py` probes 30 read-only introspection paths on every node and classifies each answer
by **body shape**, not status code. That distinction is the whole reason the tool exists — see NODE-002.

## The nodes

| | NODE-001 desktop | NODE-002 mac | NODE-003 station | NODE-004 laptop |
|---|---|---|---|---|
| identity it reports | `Native Rust Sovereign Kernel v19.1.0-sovereign` | `Native Rust Sovereign Kernel v19.001` | `TRM-Swarm-OS Enterprise bridge (v20-compatible surface; identity is the bridge, not a v20 kernel)` | `Native Rust Sovereign Kernel v20.0.0` |
| hardware | Ryzen 9 3900X, 32 GB, RX 6700 XT 12 GB | Mac Pro 5,1 (reported), `tiny-http` | unknown (bridge) | Ryzen 9 5900HX, 15.4 GB, RTX 3070 Laptop 8 GB |
| real endpoints (of 30 probed) | **12** | **9** | **1** | **not reachable today** |
| catch-all answers | 0 | **21** | 0 | — |
| honest refusals (404/405/501) | 18 | **0** | 29 | — |
| place in the federation | **authority** | fixture-grade — *currently* misreporting | protocol bridge | **newest kernel + GPU worker** |

### NODE-001 — desktop: the authority node

12 real endpoints among those probed, and 168 GET routes in its catalogue. Unique to it, measured:

- **voltage rails** from HWiNFO64 SM2 (`v_core 1.424`, `v_gpu 1.161`, `v_soc 1.025`) with per-rail provenance;
- **DDR code gate** `ARMED_WITH_REGISTRY`, 7 distinct rules, `prevented_corruptions` from disk state;
- **persona matrix** — 14 identity kernels, compiled prompts byte-identical to the Python oracle, enforcement live;
- **reconnaissance relevance** — FNV-1a + Jaccard, ranked;
- **584-slot fleet** — 6-item fast path at 4.0 ms with no model, offload path at 1.77 s;
- `/kernel/modules`, `/cadence/evidence`, `/system/resources` with values marked measured / declared / null.

### NODE-002 — mac: an older kernel whose payloads are fixtures, and a catch-all that hides it

`Server: tiny-http (Rust)`. **9 real, 21 catch-all, 0 refusals** — it returns `200 {"status":"ok"}` to ANY path,
including `/definitely-not-a-route-xyz`. So a status-code health check reports it offering every route in the
catalogue, and my own first matrix did exactly that before the bodies were classified.

Its real payloads are fixtures, not measurements:

- `/health` → `uptime_seconds: 3600` on every single call (three samples minutes apart, unchanged), `memory_kb: 32768`;
- `/ddr/stats` → `antibodies_loaded: 1801`, `last_scan: "Just now"` (a string, not a timestamp);
- `/federation/peers` → the **synthetic tier table**: `100.93.191.1`, `100.93.191.2`, … named
  `"Tier 1: Core Host & Ingestion #01"` — the 100-address plan this desktop falls back to when no config exists.

Its place today is **display/demo**, not compute: it cannot be trusted in quorum, and any monitor reading its
status codes is being lied to.

### NODE-003 — station: a bridge, and an honest one

One real endpoint (`/health`) and 29 refusals. It says what it is in the identity string and refuses to pretend:
`memory_kb: null` with `"null on purpose: this process does not measure its own RSS, and a staged number is worse
than none"`. Its place is **protocol translation** — a v20-compatible surface in front of something else — and it
should carry no quorum weight.

### NODE-004 — laptop: the newest kernel, currently unbound

`v20.0.0`, the richest surface of the four: `/tiers/admission`, `/tier2/state`, `/agentq/status|modules`,
`/k3/status|retrieve|verdict|shard/status`, `/monad/purpose|experience`, `/models`, `/storage/admission`,
`/hardware/pinning`, `/ready`, and `/selfcheck/routes` — a self-describing **route contract** that counts
advertised vs exercised paths and lists what is never called, with reasons for what it refuses to probe
("probing POST /tiers/warm would start the 4.7 GB coder load it exists to make deliberate").

It is the only node with **admission control**: `tier2_admission` = `insufficient_ram` (3,471 MB free vs 5,140 MB
needed; VRAM fine at 6,923 MB). That is a real capability — the machine knows what it cannot run.

**Why it is unreachable today, measured:** its `config/trm_binds.json` declares
`peer_bind: 100.123.215.119` — the tailnet address — but the kernel was bound to `127.0.0.1` and
`169.254.206.219` (link-local) only, because `bind_host_2` held the link-local address and `peer_bind` drives the
dashboard listener, not the council port. The declared peer address was never bound. Corrected today:
`bind_host_2` → `100.123.215.119` (backup kept). **Takes effect on the next kernel restart; none was forced
because the laptop is running active Hermes work.**

An earlier attempt used a tailnet relay on `:8022`; it worked, and it also revealed a real defect — the laptop's
supervisor treats any other listener on 8022 as a stale kernel, logs `DUPLICATE listeners`, and starts
kill/restart cycles. The rebind removes the relay and that conflict together.

## Combined capability — what the union buys

Intersection (all three reachable nodes): `/health`, `/system`, `/federation`, `/federation/peers`,
`/council/status`, `/ddr/stats`, `/artifacts/stats`.

Capabilities that exist on **exactly one** node:

| capability | only on | why it matters to the others |
|---|---|---|
| measured voltage rails (SVI2/SM2), DDR code gate | desktop | the only **physical** telemetry in the federation; nothing on the other three measures silicon |
| persona enforcement (identity kernels, forbidden lexicon) | desktop | can screen text produced on **any** node — the guard travels, the compute does not |
| reconnaissance relevance (FNV-1a + Jaccard) | desktop | a scorer any node's findings can be ranked through |
| 584-slot fleet with a no-model fast path | desktop | the execution layer; work items need not originate there |
| tier admission + `/tier2/state` | laptop | tells the federation **where a job can run**; it is the only node that refuses on measured RAM/VRAM |
| `k3/retrieve`, `k3/verdict`, `k3/shard/status` | laptop | ternary retrieval/verdict surface the desktop does not expose |
| `monad/purpose`, `monad/experience`, `/ready` | laptop | purpose/experience record + readiness distinct from liveness |
| `/selfcheck/routes` route contract | laptop | a node that audits its own advertised-vs-exercised routes |
| sealed artifact ledger (`/artifacts/stats`) | mac | a record of EFI/ledger artifacts, fixture-grade today |
| v20-compatible surface | station | lets a v19 client talk to whatever the station fronts |

The practical shape: **the desktop decides and enforces, the laptop admits and computes, the station translates,
and the mac displays** — which matches the operator's split (different swarms per hardware, each proving the
platform on that box). What the federation can do that no node can alone: a decision made on measured rails
(desktop) dispatched as work executed on the 584 fleet (desktop), gated by persona enforcement (desktop), with
placement decided by measured VRAM/RAM admission (laptop) and retrieval consulted across both kernels.

## Defects this inventory exposed

1. **NODE-002's catch-all 200** — every path answers `{"status":"ok"}`, so status-code monitoring over-reports it.
   Until it refuses unknown paths like the other two, its "9 real" is only knowable by reading bodies.
2. **NODE-002's fixtures** — frozen `uptime 3600`, DDR `1801 / "Just now"`, and a federation view built from the
   synthetic tier table rather than the four real nodes.
3. **NODE-004's declared-but-unbound peer address** — fixed in config, pending a restart.
4. **Version skew across four nodes** — v19.001 / v19.1.0 / bridge / v20.0.0. Cross-node calls must be
   capability-checked; the laptop holds routes the others lack and vice versa (its 405s on
   `/native/persona/*` show it does not have this desktop's persona surface).
5. **Supervisor vs relay on 8022** — resolved by removing the relay in favour of the kernel binding the tailnet
   address itself.

## Recommended next steps

1. Restart the laptop kernel **when its Hermes work is idle** — one action, applies the bind fix, and the peer
   comes back with 4/4 reachable and no relay in the path.
2. Make the mac refuse unknown paths (404) and delete its canned `/health` uptime, or demote it explicitly to a
   display node so nothing counts its answers as telemetry.
3. Feed the station's identity into `/federation/peers` as a *bridge* tier rather than a council peer.
4. Only after (1) and (2): test a real cross-node job — desktop decision → placement by laptop admission → 584
   fleet execution — and record the latency and the refusal paths.

> **Status 2026-12-08 — dated build log, kept as recorded.** This document covers G352–G360. It is not
> rewritten as later work lands; the current state is `docs/WORK-LEDGER-2026-12-08.md`. The platform's own document
> reviewer (`POST /kv/report`) still reports blocking findings in this file; they are left as recorded rather than
> quietly reworded.

# Unified fabric — first real cross-node transport (2026-12-07, G352)

Goal: the four nodes operate as **one** platform, not four platform-shaped services that can ping each other.

## The prior-art check, because "we have achieved this before"

The record says otherwise, and it is worth stating plainly:

- `/council/federation/dispatch` used to return `"DISPATCHED ... 100 federation workers ... ML-KEM-1024-VERIFIED ...
  PASS (67/100)"` **while sending nothing anywhere** (documented in `docs/FEDERATION-SYNC-2026-12-06.md:85`).
- `docs/CONSENSUS-TASKS-712-720.md:179` already restated that as `Measured Peers: 3 configured / 3 active |
  Byzantine Faults Tolerated: f = 0`, and `docs/KANBAN-AUDIT.md:15` marks `67/100` as a real threshold against a
  fictional 100-node scale.
- No journal, ledger row or evidence file records a real cross-node request; the "achievement" was a canned string.

So this is the **first** transport, not a restoration. Its refusal message listed what it needed — "a task envelope
(id, payload, deadline, signature)", "a receiver route on the peer", "an ack path so dispatch can be verified rather
than announced" — and this ships the ack path and the receiver, not the envelope.

## Voltage doctrine applied to the fabric

The doctrine (`CHANGELOG.md:276`): Φ_V = (V_core/1.25)² × (f_actual/4000) × (V_ddr/1.35) × max(0.5, 1 − mem%/200),
computed from **measured** rails, with `measured:false` on any fallback so a constant cannot pass as a reading. Its
companion rule — *"Catch-all masked every missing endpoint: any path returned 200 {"status":"ok"} … now an honest
404"* — is applied here to **other machines**:

- every row carries the peer's own status code and a **measured** `latency_us`;
- `answered_by_peer` is false for a catch-all 200 and for anything that is not 200;
- `answerable` counts only peers that answered; a peer that answers everything is counted as `catch_all`, not as
  healthy.

Measured now: **NODE-002 is `catch_all: true`**, and it is detected with a request to a path that cannot exist
(`/__fabric_catchall_probe__`), because its `/health` is a structured payload while *every other path* is the
catch-all. A health-only probe would have called it healthy.

## What shipped

| route | answer |
|---|---|
| `GET /fabric/status` | every configured node: identity (**the peer's own kernel string**), `reachable`, `catch_all`, `latency_us`, then `configured` / `answerable` / `catch_all_nodes` |
| `POST /council/federation/dispatch` `{"path": "…", "node": "NODE-004"}` | one GET per target from this process, returning that peer's body; without `node` every peer is asked |
| refusals | 400 for a path outside the read-only allowlist (`/platform/shutdown` → `REFUSED`), 404 for an unknown node |

Deliberately **not** in v1, and labelled in every dispatch response: POST dispatch (no envelope, so a peer cannot
authenticate origin), retries, queueing, and any "workers dispatched" count. A dispatch that cannot fail is not a
dispatch.

## Measured

```
GET /fabric/status
NODE-001  Native Rust Sovereign Kernel v19.1.0-sovereign   reach=True   catch_all=False   1,239,475 us
NODE-002  Native Rust Sovereign Kernel v19.001             reach=True   catch_all=True      474,975 us
NODE-003  TRM-Swarm-OS Enterprise bridge (v20-compat)      reach=True   catch_all=False     100,133 us
NODE-004  Native Rust Sovereign Kernel v20.0.0             reach=True   catch_all=False      26,395 us
configured 4 / answerable 4 / catch_all_nodes 1
```

```
POST /council/federation/dispatch {"path":"/k3/retrieve?q=voltage doctrine phi_v&k=2","node":"NODE-004"}
status ANSWERED | asked 1 | answered 1 | 51,867 us
trit 0 Unknown — "best 0.3561 leads runner-up 0.3543 by 0.0018, inside band 0.0329 (… over 207,364 documents)"
top: src/swarm_v2/core/trm_council_models.py#9
```

That is the fabric behaving as one: a question asked at this kernel was answered by the laptop's ternary corpus, with
the laptop's own verdict and its own band arithmetic, in 51.9 ms.

Known artefact: NODE-001 dispatching to itself through its own tailnet address costs ~1.2 s, because the request
handler waits on a second connection that the same server must accept. Useful to know before building a loop that
dispatches to self.

## What "operate as one" still needs

1. **A signed envelope for writes** — HMAC over `(id, path, body, deadline)` with the federation secret, verified by
   the receiver, so a peer can dispatch work and not only questions. `ofp_wire::hmac_sha256` and the frame codec
   already exist in this crate.
2. **Capability routing** — a table from capability → owning node (`k3.retrieve → NODE-004`, `rails → NODE-001`,
   `bridge → NODE-003`), so a caller names the capability and the fabric picks the node, instead of naming a node and
   hoping the capability is there.
3. **One workspace identity across nodes** — the monad anchor is already the same on every node
   (`0x4D4F4E4144000001`); the ledger, however, is per-node. Unifying it is a merge of three journals with different
   clocks, and it must be done as a union with provenance, never by picking one.
4. **The self-directed loop** (from the platform note): the fabric gives the loop its hands; the loop still needs a
   plan template per card domain, and the REVIEW gate must file a follow-up card instead of closing when evidence
   names a boundary.

Item 1 is the next measurable step: `ofp_wire` already has the HMAC and the frame format, and the receiver route can
be added to `fabric_dispatch` behind the same allowlist.

---

# Signed envelopes (G353) — and what the peers actually authenticate

Reads were half the fabric. This adds provenance: a dispatch can now be **signed, deadline-bounded and single-use**,
and a reply is only trusted when the peer signs it back.

## The envelope

```
{ "v": 1, "id": "<32 hex>", "from": "agent:hermes@NODE-001",
  "path": "/fabric/status", "deadline_unix": <now+60>, "sig": "<64 hex>" }

sig = HMAC_SHA256(federation_secret, "v1\n{id}\n{from}\n{path}\n{deadline}")
```

Built on the platform's own primitives: `ofp_wire::federation_secret()` (env, then the on-disk secret; **fails
closed** with no default) and `ofp_wire::hmac_sha256`. The receiver enforces, in this order: version → required fields
→ signature → deadline (past = `408`, more than 300 s ahead = `400`) → single-use id (`409`) → read-only allowlist
(`400`, even with a valid signature).

| route | behaviour |
|---|---|
| `POST /fabric/inbound` | verify, execute the allowed read **on this node**, sign the answer over `(id, status_code)` |
| `POST /fabric/send` | sign, POST to a peer, **verify the peer's reply signature**; an unsigned or substituted reply is `REPLY_UNVERIFIED`, not trusted |
| `GET /fabric/journal` | append-only `data/fabric_journal.jsonl`: every outbound, inbound execution and refusal |
| `GET /fabric/status` | now also lists `participants` — who has crossed this boundary, from the journal |

## Measured

```
signed send  agent:hermes@NODE-001 -> NODE-001 /fabric/status   ANSWERED_VERIFIED  verified=True  peer executed here
replay of the SAME envelope                                    409  "envelope id already executed here (replay)"
signature valid, path tampered to /council/ledger              401  "signature does not verify against the federation secret"
signature valid, path /platform/shutdown                        400  "not in the read-only dispatch allowlist"
signed send to NODE-004 (no /fabric/inbound there)              404  classified REPLY_UNVERIFIED
journal                                                         inbound_executed + outbound rows, participant agent:hermes@NODE-001
```

Self-dispatch through the node's own tailnet address costs **~1.6 s** (the handler waits on a second connection the
same server must accept). Loopback-to-self inside `inbound` measured **1,588,203 µs** for the nested `/fabric/status`
fan-out; a single-path self-call is far cheaper. Worth knowing before building a loop that dispatches to itself.

## What the peers really authenticate — two measured defects, one fixed

**1. Token drift on NODE-004 (fixed).** `POST /federation/sync` answered **401** with the documented shared token. The
node's v20 gate reads `COUNCIL_AUTH_TOKEN` from its *process env*, which its supervisor populates from the first
readable file in `TRM_COUNCIL_TOKEN_FILE` → `C:\ProgramData\trm\council_token.txt` → `council_token.txt` (in `%ProgramData%\trm`). The
ProgramData file is ACL'd and unreadable to the unelevated supervisor, so it used the user-scoped one — which had
**drifted**: `sha256[:8] c1fa9e21` vs the documented `26ff8bc2`. Aligned to the documented value (backup
`~/.trm/council_token.txt.bak-20261207`), supervisor restarted (pid 14352), and the same request went **401 → 200**.

**2. NODE-004 cannot verify a signature at all.** Its reply says it plainly:

```json
{"auth": {"mode": "anchor_only",
          "note": "no shared secret configured: only the Monad anchor was checked, and that constant is published in
                   every response, so this is NOT authentication", "verified": false}}
```

Confirmed in its source: **no** `SWARM_FEDERATION_SECRET` reference anywhere, and `X-TRM-Signature` is captured and
passed into `federation_sync_payload` but never checked. So peer authentication on that node is a constant every
caller can read — the envelope is not a refinement of what exists there, it is the first authentication in the fabric.

Cross-node signed dispatch therefore needs NODE-004 to run `fabric_dispatch`. Until it does, a signed send to it is
reported as `404 / REPLY_UNVERIFIED`, which is the honest answer.

## Where this leaves "operate as one"

| capability | state |
|---|---|
| one route to any node, with that node's own answer and measured latency | **live** (arm 30/31) |
| signed, deadline-bounded, single-use dispatch with a verified reply | **live here** (arm 32); peer adoption pending |
| catch-all nodes labelled rather than counted healthy | **live** (NODE-002 flagged) |
| shared token consistent across nodes | **fixed on NODE-004**; drift found by writing the check, not by reading the docs |
| peer authentication at NODE-004 | **absent by construction** — needs the module ported |
| capability routing (`k3.retrieve → NODE-004`) | next |
| ledger union with provenance | after that |

---

# Capability routing (G354) — name the capability, not the node

A caller should not have to know that K3 lives on the laptop and the antibody store lives on the Mac. `POST
/fabric/route` takes a capability and an args object; the fabric picks the node.

| capability | candidates (in order) | basis, measured |
|---|---|---|
| `k3.retrieve` | NODE-004 | 207,364 docs at dim 768; `/k3/retrieve` is 404 on NODE-001 |
| `k3.status` | NODE-004 | 200 with `engine,fabric,ipc,kernel,route` |
| `rails.current` | NODE-001 | the only node with a voltage reader (HWiNFO64 SM2 → `voltage::rails_snapshot`); `measured:false` when HWiNFO is down |
| `tiers.admission` | NODE-001, NODE-004 | each admits against **its own host**; the answering node is named in every reply |
| `ddr.stats` | NODE-002 | measured `antibodies_loaded 1801`, `prevented_corruptions 279` |
| `council.status` | NODE-001, NODE-002 | NODE-001 preferred: its ledger is the one this process writes |
| `bridge.health` | NODE-003 | the bridge's only real route (29 of 30 probe paths not offered) |
| `fabric.status` | NODE-001 | the fabric view itself |

Rules the router enforces:

- **A catch-all 200 does not satisfy a capability.** NODE-002 answers `{"status":"ok"}` to unknown paths, so
  `verdict` is computed from the body shape, not the status code; a catch-all candidate is recorded and skipped.
- **Required args are checked before any network call** — `k3.retrieve` without `q` is a `400 MISSING_ARG`, not a
  request to the laptop with an empty query.
- **Unknown capability is a `404`** that lists what does exist.
- **Every attempt is kept**, including the failed ones, so `NO_CANDIDATE_ANSWERED` can say why each node was rejected
  instead of just 503-ing.

## Measured — one route, four different machines

```
POST /fabric/route {"capability":"k3.retrieve","args":{"q":"voltage doctrine phi_v","k":2}}
   ROUTED  answered_by=NODE-004   41,497 us   trit 0 Unknown — band 0.032, "does not separate the top two"
POST /fabric/route {"capability":"rails.current"}
   ROUTED  answered_by=NODE-001    2,080 us   phi_v 0.4578, measured true        <- voltage doctrine, live
POST /fabric/route {"capability":"ddr.stats"}
   ROUTED  answered_by=NODE-002  124,956 us   antibodies_loaded 1801, IMMUNE_ARMED
POST /fabric/route {"capability":"bridge.health"}
   ROUTED  answered_by=NODE-003   52,925 us   "the bridge is the surface, not a kernel"
refusals: unknown capability 404 · k3.retrieve without q 400 (no request sent)
journal:   routed rows for all five, with the answering node and the measured latency
```

`rails.current` costing 2 ms while `k3.retrieve` costs 41 ms is the honesty of the design: the fast one is a local
read of the rails this host actually measures, the slow one crosses a tailnet to a 4.6 GB corpus on another machine,
and neither is described as the other.

## Remaining for "operate as one"

1. **Capability rows should be discovered, not declared.** They are measured by hand today; the honest next step is a
   per-node `/fabric/capabilities` advertisement that the peers publish, so this table is verified against the peers
   rather than maintained by me. NODE-004 cannot currently advertise anything — it has no `/fabric/*` at all.
2. **Ledger union with provenance** — four journals, four clocks, one identity. A union must keep the origin of each
   row and the node's own monotonic order, and must never pick one journal as "the" truth.
3. **Signed dispatch for writes** needs the peer module ported; reads already work over plain GET.

---

# Ledger union (G355) — four journals, and a refusal to pretend they are one

Measured before writing anything:

| node | ledger surface | what it actually gives |
|---|---|---|
| NODE-001 | `data/council_ledger.json` + `system_event_ledger.jsonl` | **1,651 records** (ids 1001–2651) and **39,129 hash-chained rows** (seq 1–39129) |
| NODE-004 | `/council/ledger` | `latest_block_index`, `latest_block_hash`, `byzantine f=4 of N=15 (quorum 9)` — a **block header, no rows** |
| NODE-002 | `/council/ledger` | `{"status":"ok"}` — a **catch-all**, so there is no ledger route |
| NODE-003 | — | `/council/ledger` → 404, **no ledger surface** |

A merge of these is not a union, it is a guess. What ships is `GET /fabric/ledger`: every origin's own numbers with
the **verification class kept distinct**, and `GET /fabric/ledger/rows` so a peer running the same route gives a future
union actual rows to union.

## Two numbers, never one

The local leg is scanned **in this process**: 39,129 rows, `linkage.breaks = 0`, `torn_lines = 0`, seq 1–39129. That
proves **continuity**, not content — recomputing each hash needs the writer's exact serialisation
(`sha256(json.dumps(payload, sort_keys=True))`, with Python's spaced separators, which serde will not reproduce byte for
byte). So recomputation is cited from the platform's own auditor with its source:

```
HASH RECOMPUTE    39129/39129   bad 0   chain breaks 0   genesis ok   torn 0
CLAIM REDERIVE    38976/39129   bad 153 (phoenix_status vs the V_PHOENIX rule)
                  errata: historical, 0 offenders after 2026-11-12T03:30:58Z
                  by source: cognitive_ingestion 149 · app_v2_lifespan 4
```

A perfect chain over a wrong claim field is the failure mode a chain cannot catch, so the union reports both and names
the 153 as historical errata rather than rounding them into "verified".

| origin | class reported |
|---|---|
| NODE-001 | `LOCAL`: linkage scanned here; recomputation + claim re-derive cited with source |
| NODE-004 | `PEER_REPORTED_UNVERIFIED`: it states a block index and hash; it exposes no rows, so nothing about those records is checkable from here |
| NODE-002 / NODE-003 | `NO_LEDGER`: a catch-all and a 404 are named as such, not counted as ledgers |

## A defect the union found in itself

The first version asked **NODE-001 as a peer**. The nested request waited on a connection the same server had to
accept, came back as `unknown_shape`, and NODE-001 appeared **twice** in the union — as if there were two machines.
Fixed by naming this node in `trm_uefi_kernel/host_council_server/config/federation_peers.json` (`"self": "NODE-001"`) and skipping it. Cold call went
from **5,841 ms → 2,713 ms**; the cached call is **1 ms** (30 s TTL, because scanning 39k linked rows is not free).

## Comparability, stated instead of implied

```
comparable: false
why: one node exposes rows, one a block header, one a catch-all, one nothing.
     Selecting one journal as "the" ledger would be picking a truth, not computing one.
needs: a rows endpoint per node · a shared row identity (block index and council id are unrelated counters) ·
       a clock basis per node (UTC ISO-8601 for events, unix seconds for council records)
```

## Where this leaves the fabric

| capability | state |
|---|---|
| one route to any node, measured latency, catch-all labelled | live (arms 30/31) |
| signed, single-use envelope with verified reply | live here; peer adoption pending |
| capability routing (`k3.retrieve → NODE-004`) | live (arm 33) |
| ledger union with per-origin provenance | **live (arm 34)** — one verified leg, three honest gaps |
| a *merged* ledger | **not possible yet, by measurement** — needs rows endpoints on the peers |

---

# Porting the fabric to NODE-004 (G356) — the peer now speaks the same protocol

Cross-node *reads* worked; cross-node *signed* work did not, because v20 had no fabric surface. This ports it: the same
`fabric_dispatch.rs` and `fabric_ledger.rs` this desktop runs, plus a node-specific `fabric_crypto.rs` and a 40-line
`fabric_port.rs` glue, wired into v20 with **two insertions** (four `mod` lines, one early-return block after the auth
gate). The 5,000-line route chain is untouched.

## What blocked it first, and what that cost

| gate | measured | fix |
|---|---|---|
| `cargo` on the laptop | **every rustup shim 0 bytes** (`cargo.exe` 0 B) — "No application is associated" | quarantined the 0-byte shims, wrote `cargo.cmd`/`rustc.cmd`/`rustdoc.cmd` launchers at the intact toolchain (`cargo 1.98.0`, `rustc 1.98.0`) |
| primitives | v20 has **no `ofp_wire`** — no `federation_secret`, no `hmac_sha256` | `fabric_crypto.rs` built on v20's own `council_expiry::sha256_hex`, pinned by the NIST `"abc"` vector and RFC 4231 case 2 |
| peer config | v20 had **no `federation_peers.json` at all** | created it with the four real peers and `"self": "NODE-004"` |
| deployment | supervisor verifies `current.json` (in `bin/`) sha256 and falls back to the flat binary | built, staged to `bin/releases/<sha8>/`, rewrote `current.json` with `prev_path`/`prev_sha256` |

## Two defects my own code shipped, found by running it on the other machine

1. **`local()` hardcoded `"NODE-001"`.** The ported laptop published its own ledger under the desktop's name. Now it
   calls `self_node()`, which reads `"self"` from the peer config.
2. **A 5 s probe timeout downgraded a real ledger.** The desktop's union asked the laptop for `/fabric/ledger`; a cold
   union on that node probes *its* peers and exceeded 5 s, so the desktop silently fell back to `block_header_only`.
   Now `probe_with_timeout(…, 25)` for a ledger view, and the class is `peer_running_fabric_ledger`.

Also fixed: routed journal rows said a capability ran without saying **who** asked — `route_as(cap, args, from)` now
records the participant, and `token()` falls back to `council_token.txt` (in `%ProgramData%\trm`) because the documented ProgramData file
is unreadable to an unelevated kernel.

## A deployment trap worth naming: the BOM

`Set-Content -Encoding utf8` in PowerShell 5 writes a **UTF-8 BOM**. Both `current.json` (in `bin/`) and
`trm_binds.json` (on NODE-004) got one, and the supervisor refused both: *"unreadable (Unexpected UTF-8 BOM)… falling back to
the flat deploy path"*. The build had succeeded, the release was staged, and `/fabric/*` still answered 404 — because
the running binary was the **old flat one** and the tailnet bind had silently dropped to loopback. Fixed by rewriting
both files with `UTF8Encoding($false)` (and, afterwards, by doing the deployment in Python where `json.dump` cannot
emit a BOM).

## Measured after the port

```
desktop -> NODE-004  signed send /k3/status     ANSWERED_VERIFIED  verified=True   32,386 us   peer executed_here=true
NODE-004 -> desktop  signed send /fabric/status ANSWERED_VERIFIED  verified=True 1,913,636 us  (self-addressed via tailnet)
fabric status        NODE-004 reachable, catch_all=False, identity "Native Rust Sovereign Kernel v20.0.0"  36,498 us
capability route     k3.retrieve -> NODE-004    ROUTED  21,778 us / 57,210 us  top: k3_retrieval.rs#73
ledger union         NODE-001 LOCAL (39,129 chained, 0 breaks) · NODE-004 peer_running_fabric_ledger (43,472 chained, 0 breaks)
                     NODE-002 / NODE-003 no_ledger_route
existing routes      /health 13 ms · /k3/status 76 ms · /council/ledger 67 ms · /federation/inbound 55 ms — unchanged
supervisor           0 strikes since the deploy (last warnings 12:37, from that node's own rebuild)
```

## Rollback, because this is someone else's tree

`main.rs.bak-fabric-20261207-125020` sits beside the patched file, `current.json` names the previous release
(`prev_path`, `prev_sha256`), and the port is additive: reverting `current.json` alone returns the node to its previous
kernel. The four new modules stay dormant if the two insertions are removed.

## What "operate as one" now means, measured

| capability | state |
|---|---|
| one route to any node, measured latency, catch-all labelled | live on both nodes |
| signed, single-use envelope, verified reply | **live in both directions** |
| capability routing by name | live; `k3.retrieve → NODE-004` |
| ledger union with per-origin verification | two real legs (one LOCAL-verified, one PEER_REPORTED), two honest gaps |
| a merged ledger | still not claimed — the two legs have different row identities and clocks |

---

# The fabric measures itself (G357) — scorecard, and three errata it produced

`GET /fabric/scorecard` asks **every configured node** every capability path (default args, once), classifies the answer
by body shape and reports the measured latency. 8 capabilities × 4 nodes = **32 checks**.

```json
{"checks": 32,
 "tally": {"ANSWERED": 18, "CATCH_ALL": 5, "NOT_SERVED": 9, "REFUSED": 0, "UNREACHABLE": 0},
 "broader_than_declared": [],
 "disagreements": 0}
```

`disagreements` counts capabilities where a **declared** candidate did not answer. `broader_than_declared` names rows
where a node answered but the table had not credited it — the failure mode a static capability list has.

## What it caught, on first run

| finding | measured | correction |
|---|---|---|
| `ddr.stats` was declared unique to NODE-002 | **three** nodes answer it: NODE-001 (7 antibodies, gate enforcing), NODE-002 (1801), NODE-004 (its own `ddr_antibody_count`) | row rewritten as HOST-LOCAL with three candidates and an errata naming the old claim |
| `rails.current` was declared NODE-001-only | NODE-004 answers `/system/voltage` too (28,013 us) | second candidate added; basis states a rails reading from another machine is not this machine's temperature |
| `bridge.health` | all four nodes answered — the path is `/health`, i.e. liveness | renamed **`node.health`**, basis says it proves a listener answers, nothing more |
| `council.status`, `fabric.status` | NODE-004 answered, undeclared | candidates added |

`broader_than_declared` went `["council.status","fabric.status"]` → `[]` after the corrections, which is exactly what
that field is for: it fires when the table drifts behind the machines again.

## Two deployment hazards, both real, both fixed in the deploy script

1. **The watchdog resurrects a supervisor mid-restart.** Stopping only `TRM-Swarm-Supervisor` let
   `TRM-Swarm-Supervisor-Watchdog` relaunch one, so **two supervisors ran**: one with stale binds (loopback only)
   driving the *old* release while `current.json` named the new one. The deploy now stops the watchdog first, holds it
   down for the whole window, and starts it last.
2. **A stale glue file looks exactly like a missing route.** The laptop served `/fabric/ledger` but 404'd
   `/fabric/scorecard`, because `fabric_dispatch.rs` had been re-shipped while `fabric_port.rs` (the route glue) had
   not. Both files now ship together, and the deploy script asserts the new route answers before calling the stage done.

## Both nodes, same measurement

```
desktop  /fabric/scorecard   32 checks · 18 ANSWERED · 5 CATCH_ALL · 9 NOT_SERVED · broader []
laptop   /fabric/scorecard   32 checks · 18 ANSWERED · 5 CATCH_ALL · 9 NOT_SERVED · broader []
desktop → laptop signed send of /fabric/scorecard    ANSWERED_VERIFIED  verified=true  32,579 us
```

Two independent measurements of the same fabric agreeing, and a signed envelope carrying one node's scorecard back to
the other with its signature checked.

## What the scorecard proves about "operate as one"

Only two capabilities are **node-unique** (`k3.retrieve`, `k3.status` → NODE-004). The rest are **host-local reads**
(rails, antibody store, admission, council) that every node can answer *about itself*, plus liveness. That is the honest
shape of this federation: one shared retrieval corpus on the field laptop, and four machines each reporting its own
hardware truth. A capability call must therefore name the node it means for host-local data — the router reports which
node answered, and `tiers.admission` / `ddr.stats` say so in their basis.

---

# The fabric watches itself (G358) — and caught a real outage within the hour

`GET /fabric/drift` is backed by a thread that re-measures the scorecard **5 s after boot, then every
`TRM_FABRIC_WATCH_SECS`** (default 300; this desktop sets 120 in `START_KERNEL_LAN.bat`). Each run is appended to
`data/fabric_scorecard_history.jsonl` — including runs with no changes, so *"nothing changed"* is evidence rather than
silence — and only the **differences** are reported:

| event | meaning |
|---|---|
| `answer_lost` / `answer_gained` | a capability stopped / started being answered, naming the capability **and** the node |
| `node_degraded` | a node's unreachable-check count rose |
| `broader_than_declared` | a row grew past its declaration |
| `disagreements_rose` | a declared candidate went silent |
| `capability_removed` | a row disappeared from the scorecard |

## What it caught, same session

Run 1 (after a peer restart) recorded **18 ANSWERED → 10 ANSWERED, 8 UNREACHABLE, 8 disagreements**: NODE-004 was
unreachable for every capability. That was not a synthetic test — the field laptop had come back **loopback-only**:

```
log: "Port 8022 for Native Rust Sovereign Kernel is already active, marking as ONLINE (adopted PID 18396)"
listeners: 127.0.0.1          <- no tailnet address, so no peer could reach it
```

**Root cause:** a stale loopback-only kernel still held 8022, so the correctly-bound replacement never got the port and
the supervisor adopted the stale process. The deploy now **refuses to start until 8022 is actually free** (kills the
holder, re-checks up to 30 s) and asserts **both** listeners afterwards, because "health 200 on loopback" is exactly
the false green this node produced.

**Recovery, recorded by the same monitor:**

```
run 3: ANSWERED 18 · CATCH_ALL 5 · NOT_SERVED 9 · UNREACHABLE 0 · disagreements 0
changes_recent: answer_gained NODE-004 × k3.retrieve, k3.status, rails.current, tiers.admission, node.health, fabric.status
```

Outage detected, cause found, fix applied, recovery logged — with no human query in between.

## A port that serves but does not monitor

The laptop answered `/fabric/drift` with `watching: false` because the port's **third insertion was missing**: the route
glue and modules came across, but `spawn_watch` is called from `main()`, and the apply script only inserted mods and the
request block. Fixed as a third idempotent insertion, and the script's "already applied" guard now requires all three
markers — otherwise a partially applied port reports success.

```
laptop  /fabric/drift   watching true · runs 1 · interval 300 s · checks 32 · disagreements 0
desktop /fabric/drift   watching true · runs 5 · interval 120 s · checks 32 · changes 8 → 0
```

## Where the fabric stands

| capability | state |
|---|---|
| one route to any node, measured latency, catch-all labelled | live |
| signed single-use envelope, verified reply, both directions | live |
| capability routing by name | live |
| scorecard: the table measured per node | live on both nodes |
| drift watch: self-measuring on a clock, history on disk | **live on both nodes** |
| ledger union with per-origin verification | two legs; merge still refused by measurement |

The fabric now notices when it stops being the thing its own table describes, which is the difference between a
federation that is unified and one that was unified the last time someone looked.

---

# The platform files its own work (G359) — self-filing loop + an enforced termination policy

## The gap, measured before anything was built

| what | before |
|---|---|
| `/kanban/board` on this desktop | 200 with **0 cards** |
| `/autonomy/status`, `/autonomy/tick`, `/goals` | **404** — no loop in this kernel |
| `/platform/cadence` | **17,086,668 jobs, 0 errors** — real measurement work, never a task |
| `/evolution/proposals` | **1,660** proposals with no path to work |
| the drift watch | detected a peer outage, recorded it, **stopped at a JSONL line** |

Meanwhile the laptop (NODE-004) had a loop that filed 671 motions with real states (`expired 449 · sealed 165 ·
rejected 25 · unrecorded 14 · blocked 12 · open 6`) from findings like `goals_overdue`, `isolated_domains`,
`graph_static` — and its own receipts admitted the limits: remediation actions carry `"executed":false` with the note
*"execution belongs to the target's own route"*. So the two halves were: **a mind with no hands here, hands with a
narrow view there.**

## What was built

1. **Filing and sealing in the durable ledger** (`swarm_v2_artifacts/council_proposals.jsonl`). A seal is a *new row
   for the same id* — history is never edited — and `load_ledger` now folds by id (first row fixes the filing time,
   newest row fixes the phase), so a sealed motion appears once.
2. **The termination policy, enforced by the store.** `motion_ledger::seal(id, evidence)` returns **409** when the
   motion's own record names a non-empty `boundary` and the evidence does not name a `resolves_boundary`. A motion
   closes by its stated gap being resolved, not by being worked on.
3. **`self_filing`** — a pure derivation (`findings_from(drift, scorecard, me)`) plus `tick`. Every finding carries
   the event that produced it as `basis` and the part it does not settle as `boundary`; filings are deduped **by topic**
   against the ledger, bounded at 5 per pass, and recorded in `data/self_filing_ticks.jsonl`.
4. **The loop is wired to the monitor**: after each drift pass with changes, `watch_once` files motions (up to 3
   passes). Plus `POST /fabric/drift/run` to measure on demand instead of waiting for an interval.
5. **The view stops hiding the claim**: `/council/motions` now exposes `proposer`, `basis`, `boundary` and
   `can_seal_now` per motion.

## The bug the first live run exposed

The first wired run recorded `findings=0` at the **exact timestamp** that eight `answer_lost` events were produced.
Cause: the watch published its new state *after* calling the loop, so the loop read the previous (empty) change list —
a monitor that acts on stale evidence. Fixed by publishing first, then acting; the ordering is now commented in the
code because it is not obvious and it silently produced nothing.

## The live proof, on a real outage

The peer was parked deliberately; the platform did the rest:

```
measure     tally ANSWERED 10 · UNREACHABLE 8 · disagreements 8  ->  9 events
filed       #1016 Investigate NODE-004: its unreachable-check count rose …
            #1017..#1019 Restore tiers.admission / rails.current / node.health on NODE-004 …
            (proposer SelfFiling@NODE-001, each with its event as basis and its boundary written down)
seal        POST /council/motions/seal {id}            -> 409, boundary quoted
restore     peer restarted by its own supervisor; /fabric/drift/run -> ANSWERED 18, UNREACHABLE 0
seal        {id, resolves_boundary: "…measured it ANSWERED again on the next pass…"}  -> 200 sealed
again       {id, …}                                    -> 409 "already sealed; a second verdict on one motion"
view        #1015 sealed · rows for the id = 1 · filing time unchanged · by_state {open 4, sealed 17}
recovery    8 x answer_gained  ->  filed 0  (recovery is not work)
```

`can_seal_now=false` on every open self-filed motion is the honest state of the remaining four: NODE-004 is back, but
the *cause* of its disappearance is still unread, so the motions stay open until someone names why.

## What is still missing, stated rather than implied

| gap | measured state |
|---|---|
| goal decomposition (a card becomes a plan) | not built; the loop files findings, it does not decompose goals |
| 1,660 evolution proposals → work | still no path; converting them blindly would flood the ledger, so the gap is named, not papered over |
| the laptop's loop and this one | not federated: its findings are its own, ours are the fabric's |
| the four open restore-motions | need a cause from the peer's log, which is exactly why they cannot be sealed from here |

---

# One loop, whole federation (G360) — and the note the other agent left

## `GET /fabric/autonomy`

Every node is asked its own `/autonomy/status`, **read-only**. This node's entry is read **in process**; peers are read
over the fabric. A peer is graded honestly: unreachable, catch-all, or "answered but published no ticks/findings/filings"
all mean **not running a loop** — never "quiet and healthy".

```
NODE-001  loop=YES (in-process) ticks=9  filed=8  open=4  findings=0
NODE-002  NOT-A-LOOP  catch_all=true   "answers every path with a constant payload"
NODE-003  NOT-A-LOOP  "answered, but not with an autonomy status"
NODE-004  NOT-A-LOOP  "connect: connection timed out"   <- loopback-only, see below
reporting 1 · loops_running 1 · endpoint answers in 1.68 s
```

Peer findings become **one ownership motion per node**, not copies: *"Decide ownership of N findings on NODE-004: it
reports goals_overdue, isolated_domains… and its own loop owns them"*, with the boundary saying that acting from here
would need that node's routes and that copying them here would give one platform two ledgers for one problem.

## Two defects this cost, both silent

1. **A node cannot ask itself over HTTP from inside its own handler.** The self entry never connected (`A connection
   attempt failed…`) and reported **this node** unreachable. Fixed by composing the local entry in process.
2. **`std::sync::Mutex` is not reentrant.** The first in-process version held the federation cache lock while the local
   entry called `findings()`, which reads the same cache — the endpoint **hung for 120 s** (`curl http=000`, no body).
   Fixed by computing unlocked and publishing afterwards; the ordering is commented in the code.
3. **A catch-all was accepted as a loop.** NODE-002 replies `{"status":"ok"}` to everything, and the first version read
   that as a healthy node with no findings — a manufactured clean bill of health from a node that never measured. It is
   now rejected by body shape.

## The note from the laptop's Hermes: `FABRIC_UNIFICATION_MAP.md` (on NODE-004) (13:55)

Written so the two agents do not collide on the vector stores. Its operative constraints, taken as given because every
number in it is a real call or file read:

- **Canonical store:** `swarm_v2_nand_fabric.turbovec`, **51,380,686 B / 206,739 vectors**, written 03:01. `.k3` is
  **767,616,965 B** and `/k3/overlap` cannot read it, so **neither is authoritative until a k3-aware reader exists**.
- **13 encoder variants share 101 MB with the canonical store and have zero unique vectors** — they are history of an
  encoder experiment, not domains.
- **`swarm_v2_bioassay.turbovec` (597,430 vectors, jaccard 0.0) is genuinely separate** and stays.
- **Do not re-embed.** And do not let `k3_retrieval.rs`'s fallback land on a **2,180-vector** variant: it answers in the
  same shape as a 206,739-vector store, i.e. a plausible answer from 1% of the corpus.

Nothing in this desktop's work touches those files; `/fabric/autonomy` only reads a peer's route.

## The collision that is happening anyway (not from my side)

The laptop rebuilt at **14:39:46** (`eb209553`, source `bindingdb.rs` touched 14:36) and launched the kernel **directly**
at **14:39:49** — the supervisor log has nothing after 14:00:48 — so it listens on **127.0.0.1 only**. Its `current.json`
and `trm_binds.json` (on NODE-004) are both correctly written (no BOM) and name the tailnet bind; the process simply was not
started through the supervisor that applies them.

Consequence, measured: the fabric reports NODE-004 **NOT-A-LOOP / timed out**, so its five findings
(`goals_overdue`, `isolated_domains`, `voltage_unavailable`, `modules_unreachable`, `graph_static`) cannot be filed as
ownership motions from here yet.

**I did not restart it**: their Hermes was at 2.08 s CPU / 5 s with a fresh build, and killing a peer's process mid-work
is the collision this note exists to prevent. The repair when their agent is idle is the documented port-free restart,
which rebinds loopback **and** the tailnet.


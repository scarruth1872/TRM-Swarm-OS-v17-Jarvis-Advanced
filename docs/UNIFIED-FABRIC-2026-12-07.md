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

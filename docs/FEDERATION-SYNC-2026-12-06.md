# Federation sync: desktop ⇄ laptop (2026-12-06)

Measured on the desktop, against the live service. Do not treat any line here as intent — each is a probe result.

## Current state

| item | value | how |
|---|---|---|
| desktop council | `192.168.1.176:8022` (LAN), `100.93.191.43:8022` (Tailscale), `127.0.0.1:8022` | `netstat -ano \| findstr :8022` |
| laptop | **NODE-004 `nspiredfitness`** — `192.168.1.148` / `100.123.215.119`, RTX 3070 | `tailscale status` |
| laptop council listener | **not running** — TCP 8022 unreachable from the desktop today | `curl http://192.168.1.148:8022/health` → no connection |
| council peers | 3 configured, 3 active (`NODE-001/002/003`) | `GET /council/federation/nodes` |
| quorum | `unanimous (N < 4: byzantine tolerance impossible)`, **3 of 3** must answer | same |
| companions | NODE-004 (laptop), NODE-005 (S25 Ultra) — reported, never counted into quorum | same |
| federation secret | present, 64 chars, `%LOCALAPPDATA%\hermes\swarm\federation_secret` | `ofp_wire::federation_secret()` |

So federation is **configured and reachable on three council nodes**; the laptop is a **companion client**, not a
council peer, because it runs no listener. That is a real distinction the endpoint now states instead of hiding.

## What the laptop needs, and which secret is which

There are **two different secrets** and they are not interchangeable:

| secret | file on the desktop | what it unlocks |
|---|---|---|
| `COUNCIL_AUTH_TOKEN` | `C:\ProgramData\trm\council_token.txt` | **API writes** to the desktop (`POST /council/propose`, `/agents/584/eval`, …). Reads need nothing. |
| `SWARM_FEDERATION_SECRET` | `%LOCALAPPDATA%\hermes\swarm\federation_secret` | the **OFP handshake** (HMAC-SHA256 over nonce+node_id) if the laptop runs a peer. The council token is *not* used for federation. |

Both are live credentials. **Neither is reproduced in this document** and neither should be pasted into a chat,
a ticket, or a commit. Copy the file itself:

```powershell
# ON THE DESKTOP — copy to a USB stick or a share you control, never to the repo
Copy-Item 'C:\ProgramData\trm\council_token.txt' 'E:\handoff\council_token.txt'
Copy-Item "$env:LOCALAPPDATA\hermes\swarm\federation_secret" 'E:\handoff\federation_secret'
```

```powershell
# ON THE LAPTOP — put them where the client/server reads them
New-Item -ItemType Directory -Force 'C:\ProgramData\trm' | Out-Null
Copy-Item 'E:\handoff\council_token.txt' 'C:\ProgramData\trm\council_token.txt'
New-Item -ItemType Directory -Force "$env:LOCALAPPDATA\hermes\swarm" | Out-Null
Copy-Item 'E:\handoff\federation_secret' "$env:LOCALAPPDATA\hermes\swarm\federation_secret"
```

## Two ways to sync the laptop, in order of cost

### A. Laptop as a companion client (works today, no build)

The desktop already accepts it; the laptop only needs the token.

```powershell
# smoke test from the laptop
curl.exe -s http://192.168.1.176:8022/health                       # reads: 200, no token
curl.exe -s -X POST -H "Content-Type: application/json" `
  -H "X-Council-Token: <contents of council_token.txt>" `
  -d '{"directive":"return 1"}' http://192.168.1.176:8022/agents/584/eval   # writes: 200
```

A write **without** the header returns 401 — verified from the LAN. If it returns 200 without the header, the
desktop is not running the token build and that must be fixed before the laptop is trusted with anything.

### B. Laptop as a council peer (needs the desktop build + both secrets)

Only worth doing if the laptop should deliberate or hold quorum. Requirements, in order:

1. Build the same commit on the laptop (`cargo build --release --offline` in `trm_uefi_kernel/host_council_server`).
2. Copy `federation_secret` to the laptop (table above) — without it `/federation/ofp` cannot verify a handshake.
3. Start on the laptop with `TRM_BIND_HOST=0.0.0.0` and `COUNCIL_AUTH_TOKEN` set, or it binds loopback and the
   desktop's probe will show it unreachable.
4. **Move NODE-004 from `companion_clients` into `peers`** in
   `trm_uefi_kernel/host_council_server/config/federation_peers.json`. That is what changes the arithmetic:
   4 council servers ⇒ `fault_tolerance 1`, `threshold 3` (`2f+1`) and the payload flips to
   `mode: byzantine (2f+1 of N)`. A companion entry never affects quorum, by design.
5. Verify from the desktop: `GET /council/federation/nodes` → `active_nodes 4`, `quorum_reachable true`, and
   `NODE-004.status REACHABLE`.

## What was wrong and is now fixed (measured before/after)

1. **Quorum arithmetic.** `threshold = N − f` coincided with `2f+1` only when `N ≡ 1 mod 3`; at `N=6` it demanded 5
   of 6 while claiming `f=1`, so it stalled on two failures it said it tolerated. Now `threshold = 2f+1` when
   `N ≥ 4`, and for `N < 4` the payload says `bft_possible: false` and `mode: unanimous` instead of presenting
   `f=0, threshold=3` as a normal quorum.
2. **`POST /council/federation/dispatch` was fiction.** It answered `DISPATCHED`, "across Laptop node and 100
   federation workers", `PASS (67/100)`, `ML-KEM-1024-VERIFIED` — sending nothing anywhere. It now answers
   `NOT_IMPLEMENTED`, `dispatched: false`, the real counts (`configured_council_peers: 3`,
   `configured_companion_clients: 2`), and the three things a real transport would need.
3. **Companions were invisible.** The config was loaded and the entries discarded, so the laptop appeared nowhere in
   the API. `GET /council/federation/nodes` now returns `companion_clients` + `companion_count`, labelled, never
   counted into quorum.

## Still not built (do not assume it works)

- **No cross-node dispatch transport.** There is no task envelope, no receiver route, no ack. Federation today means
  *peer reachability + quorum arithmetic*, not *work distribution*.
- **`GET /council/cadence` is also canned** — it returns hardcoded figures (`muon_timing_fs 15.92`,
  `optical_phonon_thz 15.53`, `dynamic_energy_recovery_pct 21.6`) with no measurement behind them. Same class of
  defect as the dispatch route, not yet fixed.
- **The laptop is registered by Tailscale address.** The `lan_ip` field is informational; the probe uses the tailnet
  IP. If Tailscale is down, the LAN path is available but nothing probes it yet.

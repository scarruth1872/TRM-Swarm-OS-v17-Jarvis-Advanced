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

---

# 2026-12-07 — NODE-004 (the laptop) is connected

## How it was reachable, and how it wasn't

| path | result |
|---|---|
| LAN `192.168.1.148` ping / name | **up** — 0 % loss, `nspiredfitness.lan` resolves |
| LAN `:8022` | closed (the kernel binds loopback only) |
| Tailscale `100.123.215.119:22` | **open, key auth works** (`~/.ssh/id_ed25519`, user `shawn`, elevated session) |
| Tailscale `:8022` before the bridge | closed |
| WSL as a second host | not installed on the desktop (`HCS_E_HYPERV_NOT_INSTALLED`) |

`known_hosts` already carried three entries for the laptop, so SSH had been used before; the key needed no setup.

## What runs on the laptop

`Native Rust Sovereign Kernel **v20.0.0**` — **newer than this desktop** (v19.1.0-sovereign) — from
`C:\Users\shawn\Downloads\TRM-Swarm-OS-v19-Sovereign-Private-main\...\bin\releases\004fb9e1\`,
listening on `127.0.0.1:8022` and `169.254.206.219:8022` (link-local) only. Ryzen 9 5900HX, 15.4 GB RAM,
RTX 3070 Laptop. Its own `/health` reports:
`tier2_admission.state = insufficient_ram` (free 3,471 MB RAM against 5,140 MB needed; VRAM fine at 6,923 MB free),
and `route_contract.ok = false` because `/ready` answers 503.

## What was done

1. Copied `tools/tailnet_bridge.py` to `C:\Users\shawn\trm\tailnet_bridge.py` (the same relay this desktop uses:
   binds the tailnet IP, forwards bytes to `127.0.0.1`, injects the token on writes).
2. Registered the scheduled task **`TRM Tailnet Bridge`** on the laptop —
   `Python313\python.exe` + `--listen 100.123.215.119 --target 127.0.0.1 --port 8022`, at logon, `RunLevel Highest`.
   It survives this SSH session and reboots; no firewall rule for 8022 was needed (the bind is on the tailnet
   interface).
3. Promoted **NODE-004** from `companion_clients` to `peers` in
   `trm_uefi_kernel/host_council_server/config/federation_peers.json` (backup: `federation_peers.json.bak-20261207`),
   with the note corrected from ":8022 council server not running" to the measured v20.0.0 relay.

Result: `GET /federation/stats` → **active_nodes 4, configured_nodes 4, offline_nodes 0**, every peer `REACHABLE`:

```
NODE-001 desktop-mep4vqn   100.93.191.43    v19.1.0-sovereign (this host)
NODE-002 carruth-macpro5-1 100.76.102.6     v19.001
NODE-003 desktop-vb1t79v   100.82.16.43     Enterprise bridge (v20-compatible surface)
NODE-004 nspiredfitness    100.123.215.119  v20.0.0 via tailnet bridge
```

## The bug this exposed

`federation_probe::init_probe` was guarded by a `OnceLock`, so the **first host list to arrive pinned the probe
set for the life of the process** — and three routes call it with different lists (quorum, `/federation/peers`,
telemetry). A peer added after startup was never contacted and was reported `CONFIGURED_UNREACHABLE`: measured
against NODE-004, a TCP connect completed in **8–54 ms** while the endpoint said it was unreachable.

Fixed: the probe is keyed on the host list and re-probes when the set changes; `peer_reachable` returns `None`
for a peer that was never in a set, and the endpoint now says **UNPROBED** with `reachable: null` — three states
that mean three different things. One test pins it (live listener must read `Some(true)` after a set change; an
index outside the set must read `None`). 173 host tests.

## Version skew, now measured across four nodes

v19.001 (mac) · v19.1.0-sovereign (this desktop) · v20.0.0 (laptop) · an Enterprise bridge (station). The
federation tolerates the spread because every peer answers `/health`, but a v20 peer holds routes this desktop
does not have (`/tiers/admission`, `/agentq/*`, `/monad/experience`), so cross-node calls must be capability-checked
rather than assumed.

---

# NODE-004 bound natively — and the supervisor that hid it (2026-12-07)

Option C of the K3 decision required the laptop's declared binds to take effect. They did, but only after a second
restart, because the first one changed nothing:

**The failure mode:** `Stop-ScheduledTask` ended the task, not the process. The supervisor started on 2026-12-06
19:38 was still alive (pid 10996), and when the kernel it owned was stopped the *old* supervisor re-launched it from
its **in-memory copy of `config/trm_binds.json`** — so the kernel came back on `169.254.206.219`, the value that had
just been replaced on disk. The log made it explicit: `Auto-restarting … (attempt 5/10)`, then
`adopted PID 15996`.

**The fix:** stop the supervisor *process* (`Get-CimInstance Win32_Process | ? CommandLine -match 'swarm_supervisor'`
→ `Stop-Process`), then the kernel, then start the scheduled task so a **new** supervisor reads the file. After
that:

```
supervisor pid 29884   started 12/07/2026 12:05:59     (new generation)
127.0.0.1:8022        pid 28708  host_council_server
100.123.215.119:8022  pid 28708  host_council_server  <- the kernel itself, no relay
```

Rule for next time: **a supervisor restart is a process restart, not a task restart.** Verify the generation by
printing each supervisor's `CreationDate` before trusting that a config change took effect.

## K3 over the federated link, measured

With the kernel bound, `/k3/*` is callable from this desktop with no relay and no duplicate corpus:

| query | latency | K3 verdict | top hit |
|---|---|---|---|
| `ternary logic consensus` | 236 ms | Unknown (band 0.0365, top two 0.3375 vs 0.3223 — "the ranking does not separate the top two") | `src/trm_uefi_kernel/src/coordination_protocol.rs#6` |
| `DDR gate rowhammer antibody` | 304 ms | +1 True | `src/swarm_v2/routes/kanban.py#2` |
| `federation peer reachability probe` | 372 ms | 0 Unknown | `src/swarm_v2/routes/mesh.py#7` |
| `voltage rails SVI2` | 392 ms | +1 True | `src/trm_uefi_kernel/host_council_server/src/hw_rails…` |

`/k3/status` from the desktop: engine `native-ternary`, corpus `swarm_v2_artifacts/kernel_knowledge_index.json`,
dim 768, over **207,364 documents** (quoted by the verdict's own band calculation), fabric 0.77 GB, tercode 49.7 MB.

Federation after the change: **active 4 / configured 4 / offline 0**. E2E arm 25 confirms `reachable=4`.


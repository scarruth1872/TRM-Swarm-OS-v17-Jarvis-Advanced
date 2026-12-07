# NIC exposure of :8022 — measured, 2026-12-06

## What is listening

```
TCP  0.0.0.0:8022          LISTENING  pid 410900  host_council_server.exe   (started 2026-12-06 21:32)
TCP  100.93.191.43:8022    LISTENING  pid  78884  python tools/tailnet_bridge.py (started 2026-11-21)
```

Two listeners, one port, different addresses — and **not** duplicates:

- The kernel binds `0.0.0.0`, so it answers on loopback and on the LAN address.
- `tools/tailnet_bridge.py` binds **only** the Tailscale address and relays bytes to `127.0.0.1:8022`,
  injecting the council token on writes. Measured: `http://100.93.191.43:8022/health` returns **200** with the same
  `build_commit` as loopback, so it is relaying to the kernel rather than serving its own answer.

Windows allows a specific-address bind to coexist with `0.0.0.0`, so the bridge wins the Tailscale address and the
kernel takes the rest. Both are live, neither shadows the other.

## Firewall

```
TRM Council 8022 (LAN) | Inbound | Allow | True
Domain / Private / Public profiles: enabled, DefaultInboundAction = NotConfigured (block by default)
```

So inbound reach to 8022 depends on that one enabled Allow rule, which exists.

## Contradiction worth a decision

`tailnet_bridge.py`'s own docstring says it binds only the tailnet IP *"so the LAN gets nothing"*. That rationale
is **obsolete**: the kernel binds `0.0.0.0` and an explicit inbound Allow rule for 8022 is enabled, so the LAN does
get the service. One of two intents is true and the files disagree about which:

- **LAN exposure intended** (`START_KERNEL_LAN.bat`, and the earlier requirement to reach the platform over the
  NIC with authentication): then the bridge is redundant — the kernel already covers the tailnet address — and the
  docstring should stop claiming the LAN is excluded.
- **Tailnet only intended**: then the kernel must stop binding `0.0.0.0` (bind loopback + the Tailscale address
  explicitly) and the firewall Allow rule must be removed, otherwise the bridge's exclusion is fiction.

Nothing was changed here: closing the LAN unilaterally would cut off whatever already relies on it, and widening
it needs no change. This is the operator's call.

## What is verified, and what is not

| claim | status |
|---|---|
| kernel listens on all interfaces | **verified** (`0.0.0.0:8022`, LISTENING) |
| inbound allow rule for 8022 exists and is enabled | **verified** (firewall query) |
| off-box writes require the token | **verified earlier** — `POST /native/persona/council/check` from `192.168.1.176` without `X-Council-Token` → **401**, while the read returned 200 |
| tailnet path reaches the same build | **verified** (bridge relays; identical `build_commit`) |
| a *different physical machine* can reach 192.168.1.176:8022 | **UNVERIFIED** — no second machine is available and WSL is not installed (`HCS_E_HYPERV_NOT_INSTALLED`), so the only off-loopback tests came from this host. Consistent with reachability, not proof of it |

To close the last row: one `curl http://192.168.1.176:8022/health` from a phone or another laptop on the same
network. If it fails while the rule is enabled, the next suspect is the router's client isolation, not Windows.

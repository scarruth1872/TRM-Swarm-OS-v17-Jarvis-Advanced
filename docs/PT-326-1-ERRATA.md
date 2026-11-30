# PT-326-1 ERRATA — the council API is not unauthenticated

**Finding as written (2026-11-22):** *"CRITICAL — API unauthenticated (`/kv/suite` 200 with no/wrong/query token;
`/council/propose` accepts unauthenticated writes)."*

**Measured 2026-11-30, against the live server, from the tailnet address and from loopback separately:**

| request | token | result |
|---|---|---|
| `POST http://100.93.191.43:8022/council/propose` (off-box) | none | **401 unauthorized** |
| `POST http://100.93.191.43:8022/council/propose` (off-box) | correct | 200, proposal created |
| `POST http://127.0.0.1:8022/council/propose` (loopback) | none | 200, proposal created |
| `GET /kv/suite` (loopback) | none | 200 — **reads are unauthenticated by design** |
| `POST /platform/shutdown` (loopback) | none | **401** — the token is required even locally |

**Correction.** The auth check is peer-scoped (`main.rs`, `if from_loopback && !is_shutdown`):

- **off-box writes require `X-Council-Token`** and fail closed with 401 — measured above;
- `/platform/shutdown` requires the token **from loopback too**, by explicit exception;
- **GET/read endpoints are open by design**, which is what `/kv/suite 200` was actually showing — the finding read a
  read-only endpoint as a write path;
- the one real residual is that **any local process may issue a write without a token** in the default
  `TRM_LOOPBACK_TRUST=local` mode. That is a *declared* boundary, not an oversight: it is counted
  (`loopback_writes_authorized_since_start`), named in `/platform/auth_policy`, and closable with
  `TRM_LOOPBACK_TRUST=token`, which requires local clients — including the dashboard's own proxy — to send it.

**Residual severity: not CRITICAL.** A local process on a single-operator box is inside the same trust domain as the
operator's shell. It is recorded here rather than simply deleted, per the standing rule: re-measure, errata, never
delete.

**Not done deliberately:** strict mode was not switched on. It would 401 the dashboard (same-origin :5183 → Vite proxy
→ 127.0.0.1:8022) unless the proxy is taught to send the token, and that is a UI change with its own blast radius —
not a security fix to slip in under a ladder-recall task.

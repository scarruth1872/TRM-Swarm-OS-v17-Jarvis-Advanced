# What the laptop kernel has that this one does not — 2026-12-07

The laptop runs `v20.0.0`; this desktop runs `v19.1.0-sovereign`. Measured by extracting route registrations
from **both source trees** (`starts_with`, `== "/…"`, and match-arm forms) and reading the handlers, not by
probing — the laptop is loopback-bound today, so every claim below comes from its source at
`…\Downloads\TRM-Swarm-OS-v19-Sovereign-Private-main\TRM-Swarm-OS-v19-Sovereign-Private-main\` plus live loopback
queries over SSH.

| | laptop | desktop |
|---|---|---|
| route registrations | **351** | **244** |
| only on that side | **279** | **172** |

Of the 279, **24 are not capabilities**: `dead_paths.rs` is an honesty layer that turns unimplemented paths into
`302` aliases or `501` refusals with the owning module named. Real asymmetry: **~255 routes**.

## The five gaps that matter

### 1. The K3 retrieval engine — the largest, and it is data as much as code

`/k3/retrieve`, `/k3/answer`, `/k3/hybrid`, `/k3/dense`, `/k3/tercode`, `/k3/shard/*`, `/k3/stores`,
`/k3/terms`, `/k3/provenance`, `/k3/verdict`, `/k3/evidence` — 12 routes in `k3_retrieval.rs` (**3,674 lines**,
66 fns) plus `k3_shard.rs` (**939 lines**).

Live `/k3/status` (loopback over SSH):

```
corpus        dim 768, documents 199,218, source "corpus_shards/10 files"
fabric        767,616,965 B  swarm_v2_nand_fabric.k3, 1,535,233,930 trits at 2/byte
tercode       49,721,774 B
ipc ring      3,934,144 B    swarm_mailbox.ring
parity oracle swarm_rust_kernel.dll 816,128 B — PRESENT there
content audit first 4 KiB: 8,192 trits legal, 0 illegal, "not a whole-store audit"
```

That last line is the house style: the audit states its own scope. The monad anchor mismatch is explained the
same way — the seal stores the anchor's trit projection, so `0x4E` reads back `0x4D`.

What we already have: `k3_logic.rs`, `k3_ternary.rs`, `k3_ternary_sram.rs`, `/k3/sram/bench`, `/k3/sram/patterns`.
What we lack: **the query surface and the corpus**. Deps are only `crate::packed_ternary` — a self-contained port —
plus `native_encoder.rs` for the model-free encoder. So the code port is tractable; the **732 MB fabric + 47 MB
tercode** is a transfer, and per the convergence rule it is a shipment, not a recomputation.

**Oracle note:** the 816,128 B DLL (`sha256 6D8DA0AD…`) is a *third* build. Locally we hold 765,952 B
(`c9137464…`, staged, two parity tests already pass against it) and 302,592 B (no exports). Porting
`k3_retrieval`'s own parity test would want the 816,128 B one; it is 816 KB, so it is a copy, not a project.

### 2. Council motion ledger with expiry, and measured tier admission

`council_expiry.rs` (**822 lines**, 30 fns) serves `/council/motions`, `/council/motions/sweep`,
`/council/motions/verify`, `/tiers/admission`. Live: **665 motions**, each with `anchor`, `created_at`,
`deadline`, `category`. We keep `council_votes.jsonl` (541 votes / 40 proposals) and `/council/status`, but no
motion objects with deadlines and no sweep/verify.

`/tiers/admission` is the one that matters for placement, and it publishes its basis:

```
commit_basis: "GlobalMemoryStatusEx page-file fields; pagefile is C:\\pagefile.sys (init 8192 MB, max 24576 MB)"
commit_free_mb: 2932, commit_limit …
```

That is a **measured** admission number with the API and the pagefile named — the closest thing in the federation
to "where can this job actually run".

### 3. Per-module introspection — `/system/modules` and 10 named sub-routes

`module_handlers.rs` (403 lines): `/system/modules`, plus `/system/modules/<name>` for
`hardware-voltage-binder`, `k3-kleene`, and others. We have `/kernel/modules` and the generated registry
(231 modules) but no per-module detail surface, no `hardware-voltage-binder` or `k3-kleene` entries.

### 4. A 404-honesty mechanism — cheap, and worth adopting before any porting

`dead_paths.rs` (89 lines) is the pattern our kernel lacks: unknown paths are either **302 to the route that
really serves it** or **501 naming the owning module and why it has no HTTP surface**. Ours returns a bare `404`,
which — as that file argues — says "this does not exist" when the truth is "served elsewhere" or "exists with no
surface". Adopting it costs one module and makes every future gap legible.

### 5. Experience ledger and the shared-memory mailbox

`/monad/purpose`, `/monad/experience` (with `?limit=`), `/ledger/monad/blocks|commit`, and
`/mailbox/ring?detail=1` over a 3.9 MB shared-memory ring bus. We journal decisions (`ledger_journal.rs`) but have
no experience/purpose surface and no ring-bus IPC.

## Also present there, lower priority

`/api/continuum/*` (genomics presets/refract, PBFT ledger — 26 routes in `state_handlers.rs`, 2,181 lines),
`/aura/*` (6 routes, 123 lines — thin), `/humanistic/*` (198 lines), `/sensory/mesh/*`, `/mesh/*` (153 lines),
`/ui/chat` (`chat_handlers.rs` 1,323 lines), `/embed` (374 lines), `/services/catalog|provision`,
`/agent/harness`, `/generative-architect/synthesize`, `/discovery/pipeline/*`, `/replay/*`, `/sram/execute|relax`
(387 lines), `/bindingdb/*` (9 routes, 221 lines — `regression_routes.rs`).

## The reverse asymmetry — what the laptop lacks from us

172 routes, and they are not noise: **`/agents/584/*`** (status/bench/eval — the execution layer),
**`/native/persona/*`** (the identity kernels; the laptop answers **405** on these),
**`/council/federation/*`** (dispatch/nodes/tasks), `/council/cadence*`, `/council/ssm*`, `/gpu/compute/*`,
`/k3/sram/*`.

So the split is real in both directions: the laptop owns **retrieval, admission and the motion ledger**, the
desktop owns **enforcement, execution and federation dispatch**. Neither is a superset, which is why the
convergence rule says pick direction by measurement, never by version label.

## Ranked plan

| # | item | why now | cost |
|---|---|---|---|
| 1 | `dead_paths` (302/501 honesty) | no data, 89 lines, makes every later gap self-describing | one module + route wiring |
| 2 | `/system/modules` + named sub-routes | registry already generated (231 modules) | `module_handlers.rs` (403 loc) + names |
| 3 | `/council/motions` + sweep/verify | 665 motions exist on the laptop; we have votes only | `council_expiry.rs` (822 loc) + motion data |
| 4 | `/tiers/admission` | the only measured placement answer in the federation | inside `council_expiry.rs` |
| 5 | K3 retrieval | biggest capability gain; also the biggest dependency | 4 source files + 780 MB of stores |

Nothing above is deployed; this is an inventory. Item 1 and 2 need no data transfer and no restart of the laptop.

---

# Ported the same day (G348)

The two cheapest items from the ranked plan are now live here. Both were ported as **mechanisms**, not as copies —
the peer's tables name modules and routes this tree does not have, so importing them verbatim would have aliased
paths we do not serve and claimed owners we do not hold.

## 1. `dead_paths.rs` — three answers instead of one

The peer's file was read in full and its pattern adopted: a path that names a capability served elsewhere gets a
**302 with a `Location` header**, a path whose capability exists with no HTTP surface gets a **501 naming its
owner**, and a typo still gets **404**. Every entry here is ours:

| short path | answer | target / owner |
|---|---|---|
| `/council` | 302 | `/council/status` |
| `/ledger` | 302 | `/council/ledger` |
| `/agents` | 302 | `/agents/584/status` |
| `/brain` | 302 | `/brain/status` |
| `/sram` | 302 | `/council/sram` |
| `/cadence` | 302 | `/cadence/evidence` |
| `/native` | 302 | `/native/persona/council/agents` |
| `/wetlab` | 501 | `tools/audit_wetlab_provenance.py` — the provenance audit blocks dispatch (5 defects) |
| `/testing` | 501 | `tools/e2e_platform_test.py` — a harness, not a route |
| `/platform` | 501 | platform controls are per-resource |
| `/research` | 501 | research text lives in committed evidence files, read by named routes |

Each alias pair was measured on this host before being written: short path `404`, target `200`. `GET
/system/dead-paths` returns the whole table so the mechanism is inspectable rather than folklore.

## 2. `/system/modules` — per-module reads, one source each

The peer's defect was specific and worth naming: it answered *every* `/system/modules/<name>` sub-path with the
`/system` overview, so each module panel rendered the same global numbers. Here:

- `GET /system/modules` → the generated registry: **231 total, REAL 119, PORTED 55, SKELETON 48, EXCLUDED 9**, plus
  `counts_agree` computed by summing the tier map and comparing to `TOTAL` (a check that can fail), and all 231
  names.
- `GET /system/modules/<name>` → that module only: tier, what the tier means, `in_generated_registry`, and a read
  where one exists. Two do:

| module | read | source |
|---|---|---|
| `k3_logic` | `k3_from_counts(0,0,0)` → `k3_and 0, k3_or 0`, i.e. UNKNOWN on both operators | `host_council_server/src/k3_logic.rs` |
| `voltage` | `rails_snapshot()` → `v_core: null` with *"HWiNFO shared memory not enabled"* | `host_council_server/src/voltage.rs` |

`voltage` is deliberately reported with `in_generated_registry: false`: the registry scans only the two kernel
trees, and saying so beats both a 404 for state we can serve and a false claim that it is counted.

An unknown name is **404**, never the overview — that was the peer's bug.

## Not ported, and why

The peer's `hardware-voltage-binder` and `k3-kleene` module ids do not exist in this registry; serving them here
would have manufactured modules. Their contents live under this tree's own names (`voltage`, `k3_logic`).

## Verification

`174` host tests (new: `dead_paths::tests::alias_and_owner_and_typo_are_three_different_answers`), `204` kernel tests
(`registry_guard` still passes against the regenerated 231-module table), E2E **27/27** with two new arms: one that
proves 302+`Location` / 501+owner / 404-typo are three distinct answers, and one that checks the module list length
equals `TOTAL` equals the registry constant, the two real reads answer, and an unknown module is a 404.

---

# Ported next: motion ledger + measured admission (G349)

The laptop's `council_expiry.rs` is 822 lines and pulls in two modules this tree does not have (`host_probe`,
`intelligence_router`), and its tier table describes models it serves. So the **semantics** were ported into
`motion_ledger.rs` against this tree's own ledger and this host's own measurements — not a copy of its figures.

## Motion expiry

| rule | how it is kept |
|---|---|
| history is not edited | `swarm_v2_artifacts/council_proposals.jsonl` is read, never written; expiry is a snapshot |
| the deadline is re-derivable | `deadline = created_at + 86400`, from the motion's own timestamp and nothing else |
| a terminal phase is closed | `CONSENSUS→sealed`, `REJECTED`, `WITHDRAWN`, `BLOCKED`; the clock cannot reopen them |
| a missing row is not "open" | `verify` reports `missing[]` ids, and the doc for `/council/motions/verify` says a motion with no row is `unrecorded` |
| a refusal elsewhere cannot expire a motion | state depends on the clock and the motion's timestamp only — unit-tested |

Routes: `GET /council/motions` (states + counts), `POST /council/motions/sweep` (write-once snapshot
`swarm_v2_artifacts/council_motion_expiry_<unix>.json`), `POST /council/motions/verify` (recompute every row;
`409` when it does not match).

**Measured here:** 13 motions in the ledger, all `CONSENSUS → sealed`; sweep wrote
`council_motion_expiry_...796658760.json`; verify returned `ok: true`, `rows 13/13`, no missing, no mismatched.
This is *our* ledger — the laptop's 665 motions are its own history and importing them would have claimed work
this council never did.

## Tier admission, with the missing half named

`GET /tiers/admission` decides each model in `resource_arbiter::MODEL_SIZES` against **measured** free memory:

```
total_ram_mb   32,678.0   measured: Get-CimInstance Win32_ComputerSystem.TotalPhysicalMemory
free_ram_mb    13,689.0   total x (1 - measured memory_percent 57.80%)
decisions      ram_only 9 | refused_ram | unknown
vram_ok        null       "no VRAM sensor is wired on this host"
```

No tier is reported as fully admitted, because the GPU half cannot be measured here: the payload says
`vram_ok: null` with the reason, and `decision` distinguishes `ram_only` from `refused_ram`.

## Two literals removed on the way through

`/system` published `memory_total_mb: 32768.0` and derived `memory_used_mb` from that constant, and `/health`
published `memory_kb: 32768`. **Measured, this host has 32,678 MiB** — the same class of defect as the VRAM `1.12`
that G339 removed. Both now come from the measurement; `/health` keeps its `memory_kb` key with the same unit it
always used (MiB), adds `memory_total_kb` (the exact KiB) and a `memory_kb_source` string so the misnamed key
cannot mislead twice.

## Verification

`178` host tests (four new: deadline arithmetic with saturation, terminal phases closed, an open motion expiring
only past its own deadline, recompute stability), E2E **29/29** with two new arms — one doing the sweep→verify
round trip and checking every motion's `deadline == created_at + 86400`, one checking that admission's total equals
`/system`'s measured total, that free RAM is a positive number, and that every tier reports `vram_ok: null` with a
reason rather than a guess.

## Still outstanding

K3 retrieval (item 5 of the ranked plan): 4 source files plus a 732 MB fabric store and 47 MB tercode to ship, and
a `packed_ternary` / `native_encoder` closure to build. Not started — it is a transfer-sized job, not an edit.


# Work ledger, and the store work that came before it — 2026-12-08 (G361–G367)

This is a dated measurement record. The 2026-12-07 documents it follows are **left frozen**:
`docs/UNIFIED-FABRIC-2026-12-07.md` (fabric transport, drift watch, self-filing) and
`docs/K3-STORE-AUDIT-2026-12-07.md` (the store audit and the dedupe execution). Editing their numbers would turn a
recorded result into a fresh claim; this file records what happened after them.

---

## 1. The stores: what they are, and what was wrong with them

Measured with `tools/k3_store_audit.py` and `tools/store_audit.py`, which parse each format from its own writer
(`packed_ternary.rs::load`, `packed_ternary.rs::TerStore`, `nand_append.rs`) rather than from a guess.

| store | size at audit | vectors/rows | keys | what it actually holds |
|---|---|---|---|---|
| `.turbovec` | 51,380,686 B | 207,364 | 207,364 | min..max 2-bit codes, 200 B/row, 48.2 % of trits are zero |
| `.tercode` | 49,721,774 B | 207,364 | 207,364 | engine-trit **signs** (`-1→0, 0→1, +1→2`), 192 B/row, **0.00 % zero trits** |
| `.k3` | 767,616,965 B | 157,422 rows written | **none** | 4-bit nibble trits, 60,450,128 B written, **707,166,837 B are zeros (92.1 %)** |

Four findings, each a measurement rather than an inference:

1. **The two keyed stores carry the same documents.** Key-set jaccard **1.0** over 206,739 distinct ids, `only_a 0`,
   `only_b 0`. A key-set join was always possible between them; only the `.k3` has no keys, which is why `/k3/overlap`
   refuses that file. See `tools/store_audit.py`.
2. **`.tercode` is the sign of the engine's trits, not the trits.** Its zero-trit marginal is **0.00 %** while the
   packed store's is **48.19 %**, and its own writer docstring says a 4-level code "cannot carry the engine's zero
   trit". Key-matched content agrees **0.5156** against a **0.2556** chance baseline, so the two stores are related but
   are not the same representation — see `docs/K3-STORE-AUDIT-2026-12-07.md` §1–§3.
3. **`.k3` is independent of both.** At matched indices it agrees **0.1581** vs chance **0.1596** with `.tercode`
   (both trits, no quantizer bridge) and **0.3537** vs **0.3541** with `.turbovec`. Independent, not offset: a shift
   sweep at 0, ±1, ±10, ±1,000 and ±49,942 never beat chance.
4. **The surplus rows were duplicate ids, not duplicate chunks.** 207,364 rows for 206,739 ids = 275 duplicate ids and
   799 surplus rows, of which **217 were byte-identical copies** and **582 were not** — one document id naming two
   different vectors, median agreement 0.755 (+0.25 over chance). Measured with
   `tools/dedupe_store_rebuild.py --conflict-policy refuse`.

## 2. The rebuild, executed in a quiesced window

Policy **`last`** (keep the newest append), approved by the store's owner. Era evidence from
`tools/dedupe_era_analysis.py`: copies written within 64 rows of each other agree **0.9076**, copies 65–1,000 rows
apart **0.7357**; and when one copy is the outlier it is the **oldest** 62 times versus the **newest** 16 times.

| | before | after |
|---|---|---|
| `.turbovec` | 243,611 rows · 60,592,008 B | **242,812 rows · 60,149,501 B** |
| `.tercode` | 207,669 rows · 49,798,830 B | **206,870 rows · 49,398,845 B** |
| duplicate ids | 275 (799 surplus rows) | **0** |
| query `duplicate ids in the store` | 17 distinct of 20 | **20 of 20** |
| query `k3 shard append trits…` | 18 distinct of 20 | **20 of 20** |
| query `build the kernel with cargo` | 19 distinct of 20 | **20 of 20** |

The worst pre-fix answer returned `FULL_RUST_GAP_ANALYSIS_20261204.md#3` **four times at ranks 16–19** — four top-k
slots carrying one document. Originals are kept as `swarm_v2_nand_fabric.{turbovec,tercode}.pre-dedupe`.

Two operational facts that cost time and are worth keeping:

- `swarm_supervisor.py` **respawns the kernel**. Killing the kernel alone brought it back within seconds; the rebuild's
  precondition check refused the swap rather than writing under a live process.
- A kernel launched from `start_platform.bat` **over SSH dies with the session**. The restart that held was
  `Start-ScheduledTask TRM-Swarm-Supervisor`.

## 3. The work ledger: a dispatch is not execution

`/council/federation/tasks` had been serving a **canned payload**: invented task ids, a `NODE-002-LAPTOP-3070` that is
not in `trm_uefi_kernel/host_council_server/config/federation_peers.json`, and a `work_stealing` block claiming `desktop_queue 14 / laptop_queue 6 /
delta 8.0%`. Every field was a literal. It now serves `work_ledger::federation_view()` (`trm_uefi_kernel/host_council_server/src/work_ledger.rs`), which
answers `NO_WORK_FILED` with `count 0` and `work []` when nothing is filed.

The ledger's transitions are `FILED → DISPATCHED → EXECUTED/FAILED`, stored append-only in `data/work_items.jsonl` and
folded by id:

- **dispatch records the peer's answer** — status code, latency, and the peer's own words. A 200 is not execution.
- **`EXECUTED` only comes from the owning node**, with a non-empty evidence object. Ownership is validated **before**
  item state: checking state first answered `409 "dispatch it first"` to a stranger and never named the real objection
  (found by E2E arm 39 expecting 403 and getting 409).
- Routes: `GET /council/work`, `POST /council/work/file`, `POST /council/work/dispatch`, `POST /council/work/report`.

### The finding this produced

The first real dispatch — work filed for NODE-004 → `/autonomy/tick` — came back:

```
HTTP 200 · REPLY_UNVERIFIED
{"code":400,"status":"REFUSED",
 "why":"path /autonomy/tick is not in the read-only dispatch allowlist"}
```

So the envelope transport is **read-only by construction**. `fabric_dispatch::ALLOWED_PREFIXES` admits only health,
system, k3, tiers, motions, council status, federation, fabric, selfcheck and ready — **no unit of work can cross a
node boundary today**. And a refusal arrives wrapped in a **200** with no reply signature, which a client reading only
the status code would take as success. `/health` over the same channel answers `ANSWERED_VERIFIED` in 18 ms
(`POST /fabric/send`, `trm_uefi_kernel/host_council_server/src/fabric_dispatch.rs`), so the signing works; the
allowlist and the status wrapping are what block work.

The ledger now stores `peer_said`, so the item reads
`#1 NODE-004 -> /autonomy/tick (DISPATCHED) REFUSED: path /autonomy/tick is not in the read-only dispatch allowlist`
instead of looking like progress. Filed as card `t_86383fdb`.

## 4. Where the platform stands after this work

- `/fabric/scorecard`: **32 checks**, `{ANSWERED 18, CATCH_ALL 5, NOT_SERVED 9, REFUSED 0, UNREACHABLE 0}`,
  `disagreements 0`, `broader_than_declared []`.
- `/fabric/autonomy`: `reporting 2, loops_running 2`; NODE-004 reads `ticks 3179, findings 4`; NODE-002 is graded
  `NOT-A-LOOP` (catch-all) and NODE-003 `NOT-A-LOOP` (no autonomy status).
- Council motions: `{open 2, sealed 34}`. The two open motions (`#1024`, `#1034`) both ask **who owns NODE-004's
  findings** — its own loop does, so they are a real federation-ownership decision, not a cleanup.
- Tests: host suite **202** passing (2 in `trm_uefi_kernel/host_council_server/src/work_ledger.rs`), end-to-end **39/39** with arm 39 added in
  `tools/e2e_platform_test.py`, evidence index `v63` with `stale false`.
- NODE-004 now binds `127.0.0.1` **and** `100.123.215.119` because the supervisor applies
  `TRM_PEER_BIND`/`TRM_BIND_HOST_2`; direct launches bind loopback only, which is why the fabric saw it down while its
  own `curl` answered `HEALTHY`.

## 5. Open, and named

| Item | Where |
|---|---|
| Work cannot cross nodes — the transport is read-only and a refusal is a 200 | card `t_86383fdb` |
| `.tercode` is ~36k rows behind `.turbovec` and frozen since 03:02 | card `t_2080d611` |
| Who owns a peer's findings | motions `#1024`, `#1034` |
| `.pre-dedupe` backups still on NODE-004 | `swarm_v2_nand_fabric.{turbovec,tercode}.pre-dedupe` |

## 6. Limits of this record

- Every count is a **snapshot**. The stores were being appended to during the audit — `.turbovec` grew from 207,364 to
  243,611 rows in the course of the work, which is why the rebuild was done in a quiesced window rather than from an
  earlier candidate.
- `last` is **evidence-supported, not proven**. Within-era agreement was 0.91, so the copies were not deterministic
  re-encodes; an earlier build that embedded with a different encoder would need its rows dropped wholesale rather
  than resolved id by id.
- The `.k3` "only copy of pre-rewrite vectors" question is **not settled**: its content is unique against both keyed
  stores, but it has no keys, so nothing in it can be cited or joined.

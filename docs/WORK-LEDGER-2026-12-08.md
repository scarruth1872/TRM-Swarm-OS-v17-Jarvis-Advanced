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
   different vectors, median agreement 0.755 (+0.25 over chance) —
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

---

## 7. G369 — a unit of work now crosses the boundary (and a refusal is signed)

This section was added the same day. The sections above record G361–G367; this one records what changed after them and
supersedes their "no write route is reachable" claim, which was true of the v1 transport (`trm_uefi_kernel/host_council_server/src/fabric_dispatch.rs`).

### 7.1 The reboot put the peer back on loopback — the documented failure, reproduced

The field laptop rebooted at 17:54. Its supervisor came up at 17:54:28 and logged
`Port 8022 ... already active, marking as ONLINE (adopted PID 23204)` — something had started the kernel directly,
13 seconds earlier, so the supervisor inherited a process that never received `TRM_PEER_BIND`. From here, 17:54–18:00:


```
ping 100.123.215.119            4–11 ms
GET http://100.123.215.119:8022/health    http=000 after 8.0 s
GET http://127.0.0.1:8022/health (on the laptop)   200
```

A kernel that is running, healthy on loopback, and unreachable on the tailnet. The repair was not a kill and a re-run:
stop the **supervisor** (it respawns the kernel), stop the kernel, prove port 8022 free, then `Start-ScheduledTask
TRM-Swarm-Supervisor` so the launch carries the binds. Tailnet health answered **200 after 14 s**, listeners on
`127.0.0.1:8022` **and** `100.123.215.119:8022` from one pid, exactly one supervisor.

### 7.2 The transport: method and payload inside the signature

v1 signed `(id, from, path, deadline)` and always executed `GET`. v2 signs
`(id, from, path, deadline, method, body_tag)`, where `body_tag` is an HMAC of the payload under the federation secret —
so a payload edit invalidates the envelope (`401`) before any allowlist is consulted. `method` is taken from the signed
canonical string, never from the request line: a v1 envelope with `method`/`body` added is still a `GET` (unit-tested).

Two allowlists, deliberately different:

| list | contents | what it means |
|---|---|---|
| `ALLOWED_PREFIXES` | health, system, k3, tiers, motions, council status, federation, fabric, selfcheck, ready | a peer may **read** this |
| `ALLOWED_WRITE_PREFIXES` | `/autonomy/tick` | a peer may ask this node to **run its own loop now** |

The write list holds one entry on purpose: `/autonomy/tick` acts on the node's own state and nothing else. Signature is
authenticity, not authority — a signed `POST` to a read path is refused `400` naming the list it checked.

### 7.3 Measured, end to end

| item | what happened | classification |
|---|---|---|
| `#2 NODE-004 /autonomy/tick` | peer executed the tick | **`EXECUTED_VERIFIED`**, transport `200`, **4.51 s**, `method POST`, `executed_here true`, reply `resp_v 2` |
| peer's own loop afterwards | `ticks_recorded 3264 → 3265`, `last_tick_iso 23:26:47Z`, body `action: recorded`, `findings: 2` | the work ran on that machine |
| `#3 NODE-004 /k3/status` as a signed `POST` | refused by the peer | **`REFUSED_VERIFIED`**, transport **400**, `why: path /k3/status is not in the write allowlist ["/autonomy/tick"]` |
| `#1` (first dispatched under v1) | its first row is `REPLY_UNVERIFIED` with the peer's refusal text; the same item was dispatched again after v2 and its **newest** row is `EXECUTED_VERIFIED` | both rows are kept — the ledger folds to the latest and never rewrites the earlier one |

The ledger stayed at `{DISPATCHED 3, EXECUTED 0}` throughout. That is the invariant working: a dispatcher can record
what the peer answered and cannot close the item. `EXECUTED` requires a report from the **owning** node with evidence,
and the peer has no route back to file one — named in §7.5, not hidden.

### 7.4 Three defects found while doing it

1. **A refusal carried no signature** (`trm_uefi_kernel/host_council_server/src/fabric_dispatch.rs`), so `REFUSED_VERIFIED` was unreachable and a correct refusal
   arrived as `REPLY_UNVERIFIED`/`502`. Fixed by signing the refusal with the same key and shape as any other answer;
   the arm now proves the refusal carries `resp_v 2` and a 64-hex `resp_sig`.
2. **The reply signature covered only `(id, code)`** (`trm_uefi_kernel/host_council_server/src/fabric_dispatch.rs`), so a swapped body under the same code would have
   passed. It now covers the reply's own content: the sender strips the three signature fields, re-serialises,
   recomputes the tag, and compares. Unit test: editing `why`, editing `status`, changing the code, or using another
   secret each fail. Residual
   limit stated honestly: this relies on both sides serialising maps in the same order; a build with `preserve_order`
   would fail **closed** (`REPLY_UNVERIFIED`), not open (`trm_uefi_kernel/host_council_server/src/fabric_dispatch.rs::reply_verifies`).
3. **`/fabric/status` asked itself.** It iterated every configured peer including this node, probing its own tailnet
   address: **2,030,037 µs** spent waiting on a connection the same server had to accept, and the host reported as a
   peer of itself. Self is now composed in process (`self: true`, `source: in-process`, `latency_us: null`), and the
   peers answer at 25 ms – 333 ms on the same call (`tools/e2e_platform_test.py` arm 30).

### 7.5 What this does not settle

- **Closing the item.** The peer needs a signed way to report execution back (`POST /council/work/report` is not in its
  firmware). Until then every dispatched item ends at `DISPATCHED` with `EXECUTED_VERIFIED` recorded — true, and
  incomplete. Card filed for the report-back leg.
- **One write path.** `/autonomy/tick` is the only thing a peer may ask for, and the list is one line long (`trm_uefi_kernel/host_council_server/src/fabric_dispatch.rs::ALLOWED_WRITE_PREFIXES`). That is a need with a measurement behind it, not a design.
- **Replay across nodes.** Each node remembers envelope ids it executed; there is no shared id store, so a captured
  envelope replayed to a *different* node is a fresh request for that node.

### 7.6 Test and deploy state

- host unit tests **203** (one new: `a_reply_signature_covers_its_content_not_just_its_code`)
- end-to-end **40/40** (`tools/e2e_platform_test.py`, arm 34 added; arm 30 updated for the in-process self entry)
- desktop kernel rebuilt and restarted in the documented order; peer deployed as a pinned release `725b5114` with the
  previous release named in its `current.json` under `bin\`, first bytes `123,13,10` (no BOM)
- `/fabric/scorecard` 32 checks, `disagreements 0`, `broader_than_declared []`
- `/fabric/autonomy` `reporting 2, loops_running 2`; NODE-004 `ticks 3266, findings 2`; NODE-001 `ticks 45, filed 31`

---

## 8. G370 — the DDR gate was blocking the platform's own sources

`cargo test --test ddr_gate` failed at HEAD before any of this work: `own sources must not block, got 2`.

```
SRC-HIT src\council_personas.rs [dangerous_execution_primitive] compile
SRC-HIT src\main.rs [dangerous_execution_primitive] compile
```

Both hits were the word `compile` in shapes that execute nothing: `pub fn compile(name: &str)` (a declaration) in
`council_personas.rs:60`, and `crate::council_personas::compile(agent)` (a namespaced Rust call) in `main.rs:4364`. The
detector's bare-builtin needle matched `compile(` wherever the preceding character was not an identifier character — so a
Rust path separator and a `fn` keyword both passed the test.

`has_call` now excludes three shapes, each measured (trm_uefi_kernel/src/ddr_scan.rs):

| shape | example | why it is not a sink |
|---|---|---|
| `.` (already there) | `re.compile(p)` | a method on another object; 271 of 571 flagged files in an earlier sweep were this |
| `::` | `crate::council_personas::compile(agent)` | a Rust path, not Python's builtin |
| `fn` / `def` preceding the name | `pub fn compile(...)`, `def compile(...)` | a declaration executes nothing |

**Proven through the platform's own route** (`POST /ddr/scan`, after a rebuild and restart):

| input | result |
|---|---|
| `co = compile(payload, "<f>", "exec")` | **blocked**, `dangerous_execution_primitive` |
| `out = eval(request.body)` | **blocked**, `CWE-95` |
| `pub fn compile(name: &str) -> Option<String> {` | not blocked |
| `let prompt = crate::council_personas::compile(agent);` | not blocked |

**Tests.** `cargo test --test ddr_gate` (`trm_uefi_kernel/host_council_server/tests/ddr_gate.rs`) now passes: `attacks caught 14/15`, `sources: 0 blocking findings across 55 files`,
`prose: 0 blocking findings over 512 directives`, `antibody 7/7 caught · 0/9 safe flagged`,
`sql 2/2 interpolation caught · 0/3 bound forms flagged`. The one miss is `subprocess.run(["ls", "-la"])`, which the gate
misses **on purpose** — list-args with `shell=False` is the correct pattern, and that is documented in the matcher. Three
new unit tests pin the narrowing and keep a true positive: `a_declaration_named_compile_is_not_a_sink`,
`a_namespaced_rust_call_is_not_the_python_builtin`, `the_python_builtin_is_still_caught`.

**Limit, unchanged and disclosed where the code lives:** DDR still has no rules for Rust-shaped dangers
(`Command::new`, `std::fs` writes). This fix narrows a Python-shaped rule; it does not add Rust coverage.

---

## 9. G371 — the owner closes its own work

§7 left every item at `DISPATCHED` and said why: `EXECUTED` may only be set by the owning node, and the peer had no way
to say it. That leg is built.

### 9.1 The loop, measured

A work item naming a write route now travels with `work_id` and `report_to` **inside the signature**. After the peer
executes it, the peer signs a report of its own and posts it to `/council/work/report` on the node that filed the item —
on its own thread, so the peer's answer never waits on a callback.

| step | measurement |
|---|---|
| dispatch `#2 NODE-004 → /autonomy/tick` | `EXECUTED_VERIFIED`, transport 200, **4.56 s** |
| the peer's own report arrives | `inbound_executed /council/work/report POST code 200` from **`agent@NODE-004`**, 5 s later |
| the item afterwards | **`state: EXECUTED`**, `reported_by: NODE-004` |
| its evidence | `latency_us 4,509,908`, `reply.at_iso 2026-12-08T23:51:08Z`, `reply.action recorded`, `findings[]` — measured on that node, not here |
| a second report for the same item | `ALREADY_EXECUTED`, `appended: false` |
| rows for item 2 in `data/work_items.jsonl` | **exactly one** `EXECUTED` row, `reported_by NODE-004` |

The ledger moved from `{DISPATCHED 3, EXECUTED 0}` to `EXECUTED` on the item the peer actually ran, and the pass word is
the owner's. That was the whole point of refusing to let the dispatcher close it in §7.

### 9.2 Two defects found while building it

1. **A report could speak for any node.** The report body carried `by`, and the route trusted it — so any peer holding
   the federation secret could close another node's work by typing that node's id. `inbound` now rewrites `by` to the
   **signer's** identity, taken from the envelope's `from`, before the route runs (`trm_uefi_kernel/host_council_server/src/fabric_dispatch.rs`, `inbound`). Measured by arm 41 (`tools/e2e_platform_test.py`): a signed report
   claiming `by: NODE-004` while sent by `agent:hermes@NODE-001` is refused `403` naming `NODE-001`, and the same
   report sent unsigned is `403` too.
2. **NODE-004 had never journalled a thing.** Its tree has no `data/` directory, so every `let _ = open(...)` in
   `journal_append` failed and the error was discarded: a node answering normally while recording nothing, which reads
   exactly like a node with nothing to report. `journal_append` now creates the parent directory, retries once, and
   **prints** `FABRIC JOURNAL UNWRITABLE` if it still cannot write. The peer's earlier fabric history is genuinely
   absent — that is a loss, not a gap to backfill.

### 9.3 What is still not settled

- **One route.** The peer may be asked for `/autonomy/tick` and may report to `/council/work/report`. Nothing else.
- **No retry.** If the report is lost in flight the item stays `DISPATCHED`; the owner can re-report (idempotent) but
  nothing re-drives it automatically.
- **Trust in the report's content.** The evidence object is the peer's word, signed by it. This platform does not
  re-derive a tick from another node's receipt.
- **Attribution is a claim, not proof.** The federation secret is **one shared key**, so a node can set the
  envelope's `from` to another node's id and the signature still verifies. Rebinding `by` to `from` removes the
  second, easier place to spoof and leaves the claim in exactly one field — it does not make the claim
  cryptographic. Per-node keys (each node signs with its own, the receiver verifies against that node's public
  key) are what would. Filed as a card rather than described as done.

### 9.4 The fold stopped burying an execution

Measured on the live ledger (`/council/work`; rows in `data/work_items.jsonl`, folded by `trm_uefi_kernel/host_council_server/src/work_ledger.rs::fold_rows`): item `#7` reached **`EXECUTED`** (the owner reported it) while its only dispatch answer read
`REPLY_UNVERIFIED` — the peer had answered before it was ready. The fold keeps the last try's answer, which is honest
about the last try and misleading about the item, because an earlier successful row is still in the history.

`fold_rows` (`trm_uefi_kernel/host_council_server/src/work_ledger.rs`) now derives `dispatch_attempts`,
`best_dispatch_answer`, `best_dispatch_rank`, `best_dispatch_at` and `executed_on_a_previous_attempt` from the rows it
already has. It **never** promotes `state` — the word that closes an item is still the owner's report. Unit test
`a_failed_retry_does_not_erase_an_earlier_execution` pins exactly the live case: `EXECUTED_VERIFIED` then
`REPLY_UNVERIFIED` folds to `state: DISPATCHED`, `answer: REPLY_UNVERIFIED`, `best_dispatch_answer: EXECUTED_VERIFIED`,
`executed_on_a_previous_attempt: true`.

### 9.5 The DDR gate's own fix had a hole

`dba900d` stopped the gate from blocking the platform's own sources by skipping `fn compile(` / `def compile(` and a
Rust path before the name. It also skipped **any** character before the name that happened to be `:`, so a Python colon
counted as a Rust namespace:

| payload | before `dba900d` | after `dba900d` | now |
|---|---|---|---|
| `compile(src,'f','exec')` | blocked | blocked | **blocked** |
| `D={'k':compile(src,'f','exec')}` | blocked | **allowed** | **blocked** |
| `F=lambda:compile(src,'f','exec')` | blocked | **allowed** | **blocked** |
| `D = {'k': compile(...)}` (with a space) | blocked | blocked | blocked |
| `re.compile(pattern)` | allowed | allowed | allowed (policy: attributed call) |
| `a::compile(x)` | allowed | allowed | allowed (Rust path) |

The spaced form still blocked, which is why the change looked correct: the hole needed no space after the colon.
`namespaced_rust` now requires **two** colons (`prefix.chars().rev().nth(1) == Some(':')`), and
`trm_uefi_kernel/src/ddr_scan.rs`'s matcher tests pin both no-space cases. Measured live through `POST /ddr/scan` (`trm_uefi_kernel/host_council_server/src/main.rs`) on
the rebuilt kernel: the two bypass forms return `blocked: true, dangerous_execution_primitive`, and `re.compile` /
`a::compile` / `x = 1 + 2` stay open. Gate test still passes: 15 attacks, >=14 caught, 0 benign flags, 0 own-source
hits.

### 9.6 The CPU is the model, and its operating point was being read as "no signal"

The 584-agent bitboard runs on the CPU, so the clock term in Phi_V is not decoration - it is the operating point of
the thing doing the work. Two sources disagree, and the platform had been resolving that disagreement the wrong way.

| source | reading | what it is |
|---|---|---|
| WMI `CurrentClockSpeed` = `MaxClockSpeed` | **3800 MHz** | the BIOS nominal; static by construction |
| PDH `% Processor Performance` | **105.0 %**, flat | a LEVEL, not a range: 1.05 x nominal |

`voltage::probe_clock_sources` treated the counter as informative only when its RANGE moved more than 5 %, an
inference from 2026-11-12 when the level sat at 99-100 % against a 4000 MHz nominal (ratio 1.00 - nothing to learn).
On this machine the level is 105 %, so the cores run **3990 MHz** and a range test discards exactly the number that
answers the question. `frequency_signal` therefore read `false` and `clock_static` read `true`: "static, therefore
uninformative" about a clock that is 5 % off its nominal.

`voltage::effective_clock_mhz(nominal, level)` now derives the operating point from the LEVEL (inside 2 % of nominal
claims nothing), `ClockProbe` carries `effective_clock_mhz` + `effective_basis`, and `voltage_block()` in
`trm_uefi_kernel/host_council_server/src/main.rs` publishes it beside the nominal term instead of replacing it.

Measured live after rebuild and restart (`GET /aura/spectrum`, `voltage`):

```
clock_mhz               3800.0   clock_term              0.95
clock_effective_mhz     3990.0   clock_term_effective    0.9975
phi_v                   0.7157   phi_v_at_effective_clock 0.7515
frequency_signal        true     perf_percent_samples    [105.0]
basis  "wmi nominal 3800 MHz x pdh %ProcessorPerformance 105% = 3990 MHz (the counter is a level, not a range)"
```

So the dated claim "pinned 40x / 4000 MHz" was **right about the operating point and wrong about its source**: the
machine is not pinned at 40x any more, it boosts to 3990 MHz against a 3800 nominal, and the WMI field that read 4000
on 2026-11-12 now reads the nominal. Both numbers are published with their basis; `phi_v` keeps using the nominal term
so no existing series changes meaning, and the effective-clock value sits beside it.

The rails half is unchanged and still says so: `v_core_svi2: null`, `phi_v_basis: "wmi_current_voltage (no third-party
feed)"` - HWiNFO64 is running, but `TRM_HWINFO_CSV` is unset and its CSV logging was never configured, so
`voltage::hwinfo_csv_path()` (`voltage.rs:891`) finds nothing.

### 9.7 Per-node keys: attribution stops being a claim

One shared HMAC secret authenticates every node, so "NODE-004 reported this" meant "some holder of the shared secret
said so". `fabric_dispatch::verify_envelope` now resolves a key **per claimed sender** and refuses to fall back:

| step | rule |
|---|---|
| resolve | `TRM_FED_SECRET_<NODE>` env, else `trm_uefi_kernel/host_council_server/config/federation_keys.json` `{"NODE-004": "<secret>"}` |
| registered | only that node's key verifies it; a shared-secret signature claiming that node is **refused** |
| not registered | the shared secret still works, and the reply says `sig_class: "legacy_shared"` |
| no node in `from` | `400`, refused - never defaulted |

Measured through `POST /fabric/inbound` on the rebuilt kernel, with a throwaway node registered and then removed:

| envelope | result |
|---|---|
| `agent@NODE-099` signed with NODE-099's registered key | `200 ANSWERED`, `sig_class: per_node:NODE-099` |
| `agent@NODE-099` signed with the SHARED secret | `401 REFUSED` |
| `agent@NODE-004` signed with the shared secret (not migrated) | `200 ANSWERED`, `sig_class: legacy_shared` |
| `from: "agent"` (no node) | `400 REFUSED` |
| NODE-099 after its key file was deleted, signing with the old key | `401 REFUSED` |
| NODE-099 after deletion, signing with the shared secret | `200`, `sig_class: legacy_shared` |

The last two rows are the important ones: the keyring is read per call, not cached at boot, so removing a registration
takes effect immediately - **and that is also the limit**: deleting the file silently downgrades a migrated node to
`legacy_shared` rather than failing closed at the node level. File access is local-admin on the platform, but a
`require_per_node` pin would be the stronger form and is not implemented.

Reply signing is unchanged: replies and refusals still verify under the shared secret, so the sender's view of a reply
does not yet distinguish a per-node-signed answer from a legacy one. Requests are attributable; answers are
authenticated but not attributable. That asymmetry is stated rather than papered over.

Nothing is migrated yet: NODE-004 still signs with the shared secret, which is why every live row reads
`legacy_shared`. Rolling it over means giving that node its key and deploying one release to both ends together.

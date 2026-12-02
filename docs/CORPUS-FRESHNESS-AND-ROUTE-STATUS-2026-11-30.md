# Two more things the platform had to learn about itself — 2026-11-30

Both came out of tasks 571–600, where two "capability failures" turned out to be the platform describing itself wrongly.
Sources: `trm_uefi_kernel/host_council_server/src/evidence_index.rs` (freshness) and
`trm_uefi_kernel/host_council_server/src/served.rs` (route status).

## 1. A stale corpus was invisible, and it cost two tasks

`/system` had nothing to say about the evidence index. So when 585 (claim verification) and 591 (fact checking) failed,
the visible symptom was a run of UNKNOWN verdicts — which reads as a cautious checker and was really an index built
before the documents being asked about. `data/council_evidence_index_v4_meta.json` held 2,403 chunks from 191 files and not
one of this session's documents.

`GET /system` now carries an `evidence_index` block, computed at request time in `trm_uefi_kernel/host_council_server/src/evidence_index.rs`:

```json
{"index_file":"council_evidence_index_v5_meta.json","chunks":2994,"files":228,
 "index_age_s":1972,"docs_on_disk":111,"docs_newer_than_index":1,
 "newest_doc":"TASKS-571-600-RUN-2026-11-30.md","stale":true,   // v5, captured before the rebuild
 "rebuild":"python tools/build_council_index.py --out v<N+1>; evidence_index.rs discovers the highest vN"}
```

That sample is v5, captured before the rebuild. After `--out v6` the same block reads
`index_file: council_evidence_index_v6_meta.json`, `chunks: 3005`, `files: 229`, `docs_on_disk: 112`,
`docs_newer_than_index: 0`, `stale: false`.

The first time it ran it reported `docs_newer_than_index: 1` — the report written minutes earlier — so the check works on
its first opportunity rather than being a field that can only ever say `false`.

Two rules went into it:

- `stale` is `docs_newer_than_index > 0`, not an age threshold. An index is stale when a document exists that it cannot
  cite, and nothing else.
- The rebuild command travels in the response, because the person who sees `stale: true` is the person who needs it.

The companion fix was in `evidence_index.rs`'s loader: it listed `v4 → v3 → v2 → v1` as literal filenames, so a v5 build
would have been silently ignored and the retriever would have kept answering from the older corpus while its manifest
said otherwise. It now discovers the highest `council_evidence_index_vN.json` in `data/`.

## 2. "Present" meant "a file exists", not "the route is served"

`GET /kv/suite` reported task 600 as `status: "present"` while `POST /kv/report` answered `NOT_FOUND`. The status came
from a filesystem test for the module file; the route had no branch in the router. The suite's own `note` admitted
`module_present` was a filesystem check, but `status` still read as "served".

Fixed by deriving the route set from the router's own source at build time. `build.rs` scans
`trm_uefi_kernel/host_council_server/src/main.rs` for the `url.starts_with("...")` lines the matcher uses and records
them in `TRM_ROUTES`; `served.rs` exposes `serves(path)` and `status(module_present, endpoint)`. All three suites
(`/reason/suite`, `/reading/suite`, `/kv/suite`) now report one of four honest states:

| status | meaning |
|---|---|
| `served` | module file exists **and** the router dispatches the path |
| `module_present_route_missing` | the file exists, the endpoint would 404 |
| `route_served_module_missing` | dispatched but its implementation file is gone |
| `module_missing_route_missing` | neither |

After deploy, `GET /kv/suite` and the other two suites report all 30 rows `served` with `route_served: true` (checked against `trm_uefi_kernel/host_council_server/src/served.rs`).
A future task cannot be advertised as present unless the matcher actually dispatches it, because both facts come from
the same source lines.

## 3. Task 600 got the harness it was missing

`/kv/suite` had listed `tools/kv_suite_verify.py` as 600's harness, which tests the suite, not the report.
`tools/kv_report_verify.py` now checks both directions:

- FIRES (`tools/kv_report_verify.py`) — a document asserting a result with no provenance must come back `blocking >= 1` and `passes_review: false`
  (result `blocking=1`, from `tools/kv_report_verify.py`).
- PASSES (`tools/kv_report_verify.py`) — a document whose claims all carry a path must come back `blocking == 0` (result `blocking=0`,
  `missing=0/12`, from `tools/kv_report_verify.py`).
- SHAPE — `documents`, `rows`, `totals`, `verdict` present, verdict in `CLEAN|FINDINGS`.

Three of three pass. A reviewer checked only against documents written to pass it would be a check that cannot fail,
which is why the self-test document is written, used and deleted inside the harness.

## 4. Where this leaves 571–600

26 harnesses run by `tools/run_571_600.sh`, **26 PASS, 0 FAIL, 0 missing**. That count includes the fixed 585 and 591
and the new 595 and 600 harnesses. 574 reaches parity (+0.23 %) with the caveat recorded in its own section of
`docs/TASKS-571-600-RUN-2026-11-30.md`: parity is not capability, and the threshold was chosen on the folds it is scored
on.

> **Errata 2026-12-03:** the (+0.23 %) parity figure above is in-sample, measured on the folds the threshold was chosen on; held out it is −0.53 % (95 % CI [−1.14 %, −0.12 %]), with the gate abstaining on 87.9 % of compounds (`docs/EVAL-574-HELDOUT-2026-12-03.md`). Parity itself did not survive the held-out fold split.

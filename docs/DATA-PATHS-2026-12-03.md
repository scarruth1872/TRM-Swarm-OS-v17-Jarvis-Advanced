# Logical Data Paths — TRM Swarm OS v2 (2026-12-03)

Scope: where state actually lives, who writes it, who reads it, what it costs per write and per read,
and what is lost if it disappears. Writer/reader references are `file:line` in this working tree at
commit `7f0d14a`; `trm_uefi_kernel/host_council_server/src/main.rs` is being edited by another agent,
so line numbers there are as-of this snapshot.

## Verdict in one screen

- SOURCE OF TRUTH (no regeneration path, deletion is data loss): `swarm_v2_global_memory/system_event_ledger.jsonl` (39,129 hash-chained lines), `swarm_v2_global_memory/turbo_memory.jsonl.gz` (126,153,556 bytes, 168,429 records), `swarm_v2_global_memory/persistent_arena.bin` / `persistent_arena.mmap` (67,108,864 bytes each), `docs/` and `evidence/` (human-authored corpus), and `data/council_ledger.json` (19,182,734 bytes of accumulated proposal history).
- GENERATED, rebuildable from code + corpus: `data/council_evidence_index_v16.json` (59,629,814 bytes, 3,363 chunks from 243 files), `data/turbo_memory_index.jsonl` (57,342,789 bytes), `logs/` (171 MB), `backups/` (2.4 GB).
- DERIVED, disposable: `data/archive_indexes/` (220,339,024 bytes of superseded index generations), `data/council_votes.jsonl` (123,533 bytes write-ahead journal), `data/*_meta.json` sidecars.

## Store: `data/council_ledger.json`

| Item | Kind | Writer | Reader | Regeneration | Safe to delete? |
|---|---|---|---|---|---|
| `data/council_ledger.json` (19,182,734 bytes, 1,651 records) | SOURCE OF TRUTH (accumulated history; no rebuild path) | `trm_uefi_kernel/host_council_server/src/main.rs:590` `save_ledger()`, called at `main.rs:705`, `main.rs:3152`, `main.rs:3211`, `main.rs:3222`, `main.rs:8149` | `trm_uefi_kernel/host_council_server/src/main.rs:719` `load_ledger()`; route `/council/ledger` at `main.rs:4739`; `trm_uefi_kernel/host_council_server/src/kanban_verifier.rs:140`; `swarm_v2/routes/council.py:188` | none; restore only from `backups/council_ledger.pre-timestamp-migration-20261202.json` (16,779,457 bytes) | NO |

Every settle rewrites the whole array: `main.rs:591` serializes all 1,651 records, `main.rs:594` writes
`data/council_ledger.json.tmp`, `main.rs:596` fsyncs, `main.rs:598` renames over the live file. The
per-proposal cost is therefore proportional to the entire 19,182,734-byte file, not to the one record
(~23,033 bytes) that changed.

Python writers exist but are one-shot migrations: `tools/migrate_ledger_timestamps.py:21` rewrites the
array with `--apply`; `tools/collect_ssm_labels.py:32` and `tools/reasoning_temporal_verify.py:39` read it.

## Store: `data/council_votes.jsonl`

| Item | Kind | Writer | Reader | Regeneration | Safe to delete? |
|---|---|---|---|---|---|
| `data/council_votes.jsonl` (123,533 bytes) | DERIVED (crash-recovery journal of individual votes) | `trm_uefi_kernel/host_council_server/src/main.rs:617` `journal_vote_at()` | `trm_uefi_kernel/host_council_server/src/main.rs:638` `load_vote_journal_at()` | none needed; append-only, rebuilds itself as votes land | YES, with loss of in-flight vote recovery |

This is the pattern the ledger should copy: `main.rs:627` opens with `append(true)` and `main.rs:629`
calls `sync_data()` on one line, so its cost is bounded by one vote rather than one array.

## Store: live evidence index

| Item | Kind | Writer | Reader | Regeneration | Safe to delete? |
|---|---|---|---|---|---|
| `data/council_evidence_index_v16.json` (59,629,814 bytes, 3,363 chunks, sha256 `05bbcb68…a5c32` matching its meta) | GENERATED (derived from `docs/` + `evidence/`) | `tools/build_council_index.py:238` + `:239` (meta) | `trm_uefi_kernel/host_council_server/src/evidence_index.rs:82` `load()` via `evidence_index.rs:43` discovery; `tools/kv_factcheck_wide.py:42`; `tools/reading_claim_verify.py:59` | `python tools/build_council_index.py --out v17` (v16 build took 46.5 s per `data/council_evidence_index_v16_meta.json`) | YES, retrieval degrades to zero citations until rebuilt |
| `data/council_evidence_index_v16_meta.json` (489 bytes) | GENERATED sidecar (counts + sha256 + build time) | `tools/build_council_index.py:239` | `trm_uefi_kernel/host_council_server/src/main.rs:4167` (memory anchors) and operators | rebuild with `tools/build_council_index.py` | YES |

Discovery picks the highest `vN` by number, not by mtime (`evidence_index.rs:58`), which is why archiving
older generations cannot make v16 fall out of use.

## Store: `data/archive_indexes/` (superseded generations)

| Item | Kind | Writer | Reader | Regeneration | Safe to delete? |
|---|---|---|---|---|---|
| `data/archive_indexes/council_evidence_index_v12.json` … `v15.json` + `_meta.json` (220,339,024 bytes total; v15 alone 57,685,219 bytes) | DERIVED, superseded | historical runs of `tools/build_council_index.py` | `tools/kv_factcheck_wide.py:42`, and only when it resolves v14 (it falls back here at `tools/kv_factcheck_wide.py:44`); prior reports cite these paths | re-run `python tools/build_council_index.py --out v14` (46.5 s class build, per `data/council_evidence_index_v16_meta.json`) | YES — nothing on the live path reads them |

Moved here this session from `data/`; v16 stayed live. `data/council_evidence_index_v2_meta.json` through
`v11_meta.json` are orphan sidecars whose payloads were deleted long before this session.

## Store: `data/turbo_memory_index.jsonl`

| Item | Kind | Writer | Reader | Regeneration | Safe to delete? |
|---|---|---|---|---|---|
| `data/turbo_memory_index.jsonl` (57,342,789 bytes) + `data/turbo_memory_index_meta.json` (1,079 bytes) | GENERATED from the memory archive | `tools/build_memory_index.py` (source `swarm_v2_global_memory/turbo_memory.jsonl.gz` at `tools/build_memory_index.py:32`-class path) | `trm_uefi_kernel/host_council_server/src/main.rs:3906`, `main.rs:3990`, `main.rs:4167` | `python tools/build_memory_index.py` | YES, memory-text resolution stops working until rebuilt |

## Store: `swarm_v2_global_memory/system_event_ledger.jsonl`

| Item | Kind | Writer | Reader | Regeneration | Safe to delete? |
|---|---|---|---|---|---|
| `swarm_v2_global_memory/system_event_ledger.jsonl` (19,630,412 bytes, 39,129 lines, hash intact) | SOURCE OF TRUTH (hash-chained audit ledger) | `swarm_v2/core/cognitive_ingestion_engine.py:57` (append) | `tools/ledger_audit.py:30`, `tools/ledger_contradictions.py:35`, `trm_uefi_kernel/host_council_server/src/main.rs:4950` | none — the chain is the record; deletions from it are detectable and not reconstructable | NO |

Not touched this session. Sibling files `system_event_ledger.corrupt-20261103.jsonl` (4,832,317 bytes)
and `system_event_ledger.raw-20260903.jsonl` (2,832,582 bytes) are post-incident forensic copies.

## Store: `swarm_v2_global_memory/turbo_memory.jsonl(.gz)`

| Item | Kind | Writer | Reader | Regeneration | Safe to delete? |
|---|---|---|---|---|---|
| `swarm_v2_global_memory/turbo_memory.jsonl.gz` (126,153,556 bytes, 168,429 records) | SOURCE OF TRUTH (append-only gzip archive) | `trm_uefi_kernel/src/turbovec_memory.rs:791`, `swarm_v2/core/turbovec_memory.py:48` | `tools/build_memory_index.py`, `tools/build_fabric_index.py:32`, `swarm_v2/core/semantic_fabric.py:3` | none — deleting it loses the memory corpus | NO |
| `swarm_v2_global_memory/turbo_memory.jsonl` (1,380,395 bytes) | GENERATED (uncompressed tail the kernel can scan without a gzip crate) | `trm_uefi_kernel/src/turbovec_memory.rs:791` | `trm_uefi_kernel/host_council_server/src/main.rs:3976` | re-export from the `.gz` archive | YES, kernel recall degrades until re-exported |

## Store: `swarm_v2_global_memory/persistent_arena.bin` / `.mmap`

| Item | Kind | Writer | Reader | Regeneration | Safe to delete? |
|---|---|---|---|---|---|
| `swarm_v2_global_memory/persistent_arena.bin` (67,108,864 bytes) and `persistent_arena.mmap` (67,108,864 bytes) | SOURCE OF TRUTH for the allocated arena (runtime state, not reproducible) | `swarm_v2/core/persistent_mmap_allocator.py:111` | same allocator on next boot | none; contents are runtime allocations | NO |

## Store: `docs/` and `evidence/`

| Item | Kind | Writer | Reader | Regeneration | Safe to delete? |
|---|---|---|---|---|---|
| `docs/` (5.0 MB, 127 .md files per `GET /system` `docs_on_disk`) | SOURCE (human-authored corpus) | agents/humans | `tools/build_council_index.py:170` (`corpus_chunks` walks `docs/` then `evidence/`) | none | NO — the index cannot be rebuilt without it |
| `evidence/` (28 MB) | SOURCE (measurement records: sweeps, audits, blind runs) | `tools/domain1_endpoints_verify.py:187`, `tools/collect_ssm_labels.py:67`, `tools/build_conversational_corpus.py:201` and peers | `tools/build_council_index.py:170`; `tools/kv_factcheck_verify.py` | re-run the individual experiment; the record itself is not derivable | NO |

`docs/PLATFORM-AT-WORK-2026-12-03.md` is newer than `data/council_evidence_index_v16.json`, which is why
`GET /system` currently reports `docs_newer_than_index: 1` and `stale: true` (`evidence_index.rs:530`).

## Store: `logs/` and `backups/`

| Item | Kind | Writer | Reader | Regeneration | Safe to delete? |
|---|---|---|---|---|---|
| `logs/` (171 MB) | GENERATED (startup/run transcripts, e.g. `logs/council_sup_20261126_110134.err.log`) | launcher redirects and per-run scripts | operators only | none; not re-creatable, only replaceable by future runs | YES, with loss of run history |
| `backups/` (2.4 GB including `backups/TRM_Swarm_OS_v18.307_Unified_Sovereign_Backup_20260817_150450.zip` at 2,442,358,288 bytes) | GENERATED snapshots | `create_platform_backup.py` | restore only | re-take a backup | Only the newest few — they are the only rollback for `data/council_ledger.json` |

## Measured bottlenecks

Measurement method: a scratch bench crate at `C:/Users/shawn/AppData/Local/hermes/cache/scratch/bench`
built with `cargo build --release --offline` against `serde_json =1.0.151`, the exact version pinned in
`trm_uefi_kernel/host_council_server/Cargo.lock:758`. It performs the same operations as
`main.rs:591`-`main.rs:598` and `evidence_index.rs:90`-`evidence_index.rs:119` on copies in `$TMPDIR`.
The live service was not touched, not restarted, and no proposal was injected. Python cross-checks ran
the same path via `C:/Users/shawn/AppData/Local/hermes/cache/scratch/measure_paths.py`.

### Ledger: every proposal rewrites 19,182,734 bytes

- Whole-array serialize + fsync + rename for `data/council_ledger.json` measures 101.5 ms serialize + 68.9 ms I/O = **170.5 ms per proposal** (5 runs, mean).
- The same 19,182,734 bytes across 1,651 records is **11,618.9 bytes of file per proposal**; the record that actually changed is ~23,033 bytes, so the write amplification on `data/council_ledger.json` is ~833x.
- The append-only equivalent (one record, `append` + `sync_data`, the shape already used by `data/council_votes.jsonl`) measures **3.07 ms per record**, 55x cheaper than the array rewrite.
- Python cross-check of `data/council_ledger.json` gives 530.5 ms serialize + 74.5 ms I/O = 605.0 ms, confirming the cost is dominated by serializing the full array, not by the disk.
- The 16.7 MB figure in circulation matches `backups/council_ledger.pre-timestamp-migration-20261202.json` at 16,779,457 bytes; the live `data/council_ledger.json` has since grown to 19,182,734 bytes.

### Index: 59,629,814 bytes read and parsed once per process

- Loading `data/council_evidence_index_v16.json` measures 74.2 ms read + 260.4 ms `serde_json::Value` parse + 37.3 ms extraction = **372.0 ms total** for 3,363 chunks.
- Peak working set during that load on `data/council_evidence_index_v16.json` rises from 3.8 MB to **175.8 MB**, a 172.0 MB delta; the extracted vectors alone account for 9.9 MB at 3,363 chunks × 768 dims × 4 bytes.
- The live process `host_council_server.exe` (pid 1163856) holds 151.2 MB RSS with `data/council_evidence_index_v16.json` resident, consistent with that peak.
- IMPORTANT correction to the premise: in Rust this is **not** a per-read cost. `evidence_index.rs:41` declares `static INDEX: OnceLock<Vec<Chunk>>` and `evidence_index.rs:126` initialises it once, so every `search()` / `mmr()` / `evidence_for()` call after the first pays 0 ms. The 372.0 ms is paid once per process start, and `GET /system` confirms it: `index_file: council_evidence_index_v16.json`, `index_age_s: 175675` against process uptime 175023 s.
- The per-call reload does exist, in Python: `swarm_v2/core/evidence_retriever.py:104` calls `build_index()` on every `retrieve()`, and `swarm_v2/core/evidence_retriever.py:106` re-reads and re-parses the whole index each time — against `council_evidence_index.json` (v1), not v16.

## What would break

- Delete `data/council_ledger.json` (19,182,734 bytes): all 1,651 proposals vanish with no rebuild path; `main.rs:720` returns `None` and the platform starts on an empty ledger, which is the silent-loss failure `main.rs:585`-`main.rs:589` was written to prevent.
- Delete `swarm_v2_global_memory/system_event_ledger.jsonl` (39,129 lines): the hash chain cannot be reconstructed; `tools/ledger_audit.py:30` and `tools/ledger_contradictions.py:35` lose their subject.
- Delete `data/council_evidence_index_v16.json` (3,363 chunks): retrieval returns nothing, and per the measured note at `evidence_index.rs:6`-`evidence_index.rs:13` the same directive flips from CONSENSUS A12/R1 with evidence to REJECTED A1/R13 without it. Rebuild is 46.5 s plus embedding.
- Delete `docs/` (127 .md files): `tools/build_council_index.py:170` has nothing to chunk, so the index can never be rebuilt and every future claim about the platform answers UNKNOWN.
- Delete `swarm_v2_global_memory/turbo_memory.jsonl.gz` (168,429 records): `tools/build_memory_index.py` fails closed and `data/turbo_memory_index.jsonl` becomes unrebuildable.
- Delete `logs/` (171 MB): no functional impact, only the run transcripts such as `logs/council_sup_20261126_110134.err.log` are gone.
- Archiving `data/archive_indexes/` broke one caller, now repaired: `tools/kv_factcheck_wide.py:42` hardcoded v14 and would have died; `tools/kv_factcheck_wide.py:44` now falls back to `data/archive_indexes/council_evidence_index_v14.json`. Prior reports `docs/KV-FACTCHECK-WIDE-2026-12-03.md:9` and `docs/READING-RECALL-DIAGNOSIS-2026-12-03.md:4` still cite v14/v15 by their old `data/` paths and are left as written, since rewriting a historical measurement record is worse than annotating it here.

## Proposed fix (i): append-only JSONL mirror for the council ledger — NOT APPLIED

- Where: `trm_uefi_kernel/host_council_server/src/main.rs:590` (`save_ledger`), `main.rs:719` (`load_ledger`), call sites `main.rs:705`, `main.rs:3152`, `main.rs:3211`, `main.rs:3222`, `main.rs:8149`.
- Change: add `append_proposal(id, &record)` writing one JSONL line to `data/council_ledger.jsonl` with `open(append)` + `sync_data`, the shape already proven at `main.rs:627`-`main.rs:630`. At the settle call sites replace `save_ledger` with `append_proposal`; keep `save_ledger` as compaction only, invoked when the journal exceeds a line budget or on clean shutdown, after which `data/council_ledger.jsonl` is truncated by rename. `load_ledger` reads the array snapshot then replays the JSONL tail keyed by `id` (last wins).
- Cost: ~3.07 ms per proposal instead of 170.5 ms, and ~23,033 bytes appended instead of 19,182,734 bytes rewritten.
- Blast radius: every direct reader of the array must be considered. `trm_uefi_kernel/host_council_server/src/kanban_verifier.rs:140` reads `data/council_ledger.json` on disk and would lag by the journal tail; `tools/collect_ssm_labels.py:32` and `tools/reasoning_temporal_verify.py:39` would see a stale array. `tools/migrate_ledger_timestamps.py:21` WRITES the array and would clobber the journal unless it compacts first. The `/council/ledger` route at `main.rs:4739` serves in-memory state and is unaffected.

## Proposed fix (ii): load the index once into a shared `Arc` — PARTLY ALREADY DONE

- Rust: `evidence_index.rs:41` already holds a `OnceLock<Vec<Chunk>>` and `evidence_index.rs:126` returns `&'static Vec<Chunk>`, so reads cost 0 ms after the first. The only change worth making is `OnceLock<Arc<Vec<Chunk>>>` if a second consumer needs to hold the corpus across an await or hand it to a worker, and that is a 2-line signature change with no measured win today. Callers: `evidence_index.rs:259`, `:284`, `:324`, `:351`, `:394`, `:425`, `:502`, `:515`, plus `kv_routes.rs:64`, `reading_routes.rs:158`, `local_inference.rs:405`.
- Python, where the real per-call cost is: `swarm_v2/core/evidence_retriever.py:104` re-parses on every `retrieve()`. Cache the parsed dict in a module-level global, invalidate on `INDEX_PATH` mtime change, and point the path at the newest `data/council_evidence_index_v*.json` instead of v1 (`swarm_v2/core/evidence_retriever.py:27`).
- Blast radius: a cached index goes stale until the process restarts or the mtime check fires; `evidence_index.rs:525` already reports exactly that condition as `reload_required`, and `GET /system` reports `reload_required: false` for `data/council_evidence_index_v16.json` today. Tools that embed and re-read per run — `tools/reading_claim_verify.py:59`, `tools/kv_factcheck_wide.py:42` — are one-shot processes and gain nothing, so they should be left alone.

## Housekeeping performed this session

- Moved, not copied, `data/council_evidence_index_v12.json` … `v15.json` and their four `_meta.json` sidecars into `data/archive_indexes/`, taking **220,339,024 bytes (210.1 MiB)** out of the live `data/` directory listing (now 1,071,663,767 bytes of flat files). Those bytes are still on the same volume, so this is order restored, not disk freed — deleting `data/archive_indexes/` is what would free them. v16 was not moved and `GET /system` still reports `index_file: council_evidence_index_v16.json`.
- Verified `data/council_evidence_index_v16.json` against its sidecar: sha256 `05bbcb68f5b8d9656996658a8b6cbc5be4f0bca26cb59a67c2041bf8107a5c32` matches `data/council_evidence_index_v16_meta.json`.
- Repaired the one caller the move broke, `tools/kv_factcheck_wide.py:42`, to resolve v14 from the archive when it is absent from `data/`.
- Touched no `.rs` file, restarted nothing, deleted nothing, and left `swarm_v2_global_memory/` untouched.

---

## Outcome (2026-12-04): both ceilings closed, and two numbers in this document corrected

**Ledger: O(file) -> O(record), applied.** `data/council_ledger.json` stays the compacted snapshot; a new
`data/council_ledger.jsonl` journals only CHANGED records, upserted by id, with compaction every 64 appends and
the ordering that makes a crash safe (write+fsync the array that already contains the journalled records, then
truncate the journal - a gap duplicates an id, which the upsert absorbs, rather than deleting records). Measured on
a copy of the real 19,182,734 B / 1,651-record file, release build, 100 iterations, median of 3:

| | before | after |
|---|---|---|
| per write | 139.21 ms mean / 138.76 ms p50 | **4.57 ms** mean / 4.30 ms p50 |
| bytes written | 19,182,734 | 5,406 (median record) / 23,056 (largest) |
| amortised (with compaction ~181 ms every 64) | - | 6.34 ms |

Live proof on the rebuilt service: creating a proposal left the snapshot at 19,182,734 bytes with an UNCHANGED
mtime and added one 937-byte journal line; `/council/ledger` served 1,652 before and after a restart, with the new
proposal present both times.

**Correction 1 - the "833x" in the bottleneck section was loosely stated.** 11,618.9 B is the average *file* bytes
per record, not an amplification. Amplification is bytes written / bytes actually changed: 833x only for the largest
record, 1,651x for the average pretty record, 2,695x median pretty, 3,562x median compact. Honest phrasing: "each
write rewrites all 19.18 MB to change one 5.4-23 KB record".

**Correction 2 - the old code never flushed at all.** It opened the temp file READ-ONLY (`File::open`) and then
`let _ = sync_all()`, which on Windows returns Access denied for a read-only handle and was discarded. Proved with
a probe (read-only handle: Err(5); read+write and append: Ok). The previous ledger therefore had no durability
guarantee, and part of the new path's cost is a real fsync the old path never paid.

**Index read path: the Python retriever was the stale one.** `swarm_v2/core/evidence_retriever.py` pinned
`council_evidence_index.json` (the legacy 4 MB v1 artifact) and re-parsed it on every `retrieve()`. It now resolves
the newest `council_evidence_index_vN.json` and caches the parsed dict on (path, mtime, size): resolved v17,
3,401 chunks, first load 1,397.0 ms, **1.405 ms** on the second and every later call. The Rust path was already
correct (OnceLock) and needed nothing.

**Also found:** `POST /council/enact/:id` never called `save_ledger`, so an enacted proposal reverted to its old
phase on restart. It now marks the record dirty and persists it.

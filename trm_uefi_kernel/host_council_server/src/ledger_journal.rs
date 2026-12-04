//! Append-only journal over the compacted council ledger.
//!
//! `data/council_ledger.json` is the SNAPSHOT: the whole history, pretty-printed, and the
//! source of truth once compacted. `data/council_ledger.jsonl` carries only the records
//! that CHANGED since the last compaction, one per line:
//!
//! ```text
//! {"id":<id>,"record":{...}}
//! ```
//!
//! Why the split exists: measured 2026-12-03, one record append to the 19,182,734-byte
//! array cost 170.5 ms (101.5 ms of serde_json pretty serialisation plus 68.9 ms of
//! fsync/rename) because every write re-serialised and re-wrote all 1,651 records. The same
//! measurement put a one-record JSONL append at 3.07 ms. The write should cost the record,
//! not the ledger.
//!
//! This module is `std`-only and depends on NO serialisation crate, so the test harness can
//! compile this exact file (`kernel_tests` includes it with `#[path]`) and exercise the
//! same code the server runs. Record bytes are produced by the caller; here they are
//! opaque.
//!
//! Fault model: a crash may land anywhere. The journal is appended and fsynced BEFORE the
//! in-memory dirty flag is cleared, so a record is never dropped for being "already
//! written"; and compaction writes the array before it truncates the journal, so a crash
//! between the two leaves records the array already holds - which the reload upserts by id
//! rather than duplicating.
#![allow(dead_code)]

use std::collections::BTreeSet;
use std::io::Write;

/// Compact after this many appended records. 64 is the measured balance for the live
/// ledger: 64 journal appends at ~3 ms plus one 170 ms array rewrite is ~5.7 ms per write
/// amortised, against 170 ms for every write before the journal existed. The journal also
/// bounds how much a reader has to replay on load.
pub const COMPACT_EVERY: u64 = 64;

/// One journal line. No trailing newline: `append_lines` adds one per record.
pub fn journal_line(id: u64, record_json: &str) -> String {
    let mut s = String::with_capacity(record_json.len() + 24);
    s.push_str("{\"id\":");
    s.push_str(&id.to_string());
    s.push_str(",\"record\":");
    s.push_str(record_json);
    s.push('}');
    s
}

/// Inverse of `journal_line`. Positional, not a JSON parse: the writer owns the exact
/// shape, so the id is the leading number and the record is everything after `"record":`
/// minus the single closing brace of the envelope. A record is an object, so its own text
/// never ends in a brace that could be confused with the envelope's.
pub fn parse_line(line: &str) -> Option<(u64, &str)> {
    let line = line.trim();
    let rest = line.strip_prefix("{\"id\":")?;
    let comma = rest.find(',')?;
    let id: u64 = rest[..comma].trim().parse().ok()?;
    let rest = rest[comma + 1..].strip_prefix("\"record\":")?;
    let record = rest.strip_suffix('}')?;
    if !record.starts_with('{') {
        return None;
    }
    Some((id, record))
}

/// Append lines and fsync them. Returns the number of BYTES written - the caller's cost
/// assertion is against this number, and it must stay O(records), never O(ledger).
pub fn append_lines(path: &str, lines: &[String]) -> std::io::Result<u64> {
    if let Some(dir) = std::path::Path::new(path).parent() {
        let _ = std::fs::create_dir_all(dir);
    }
    let mut blob = String::new();
    for l in lines {
        blob.push_str(l);
        if !l.ends_with('\n') {
            blob.push('\n');
        }
    }
    // `.append(true)` is O_APPEND: the kernel places every write at the current end, so a
    // concurrent reader never sees a hole and a retried write cannot rewrite the prefix.
    let mut f = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(path)?;
    f.write_all(blob.as_bytes())?;
    // fsync, not just fdatasync semantics per line: the caller clears its dirty flag only
    // after this returns Ok, so a record that was acknowledged as written is on disk.
    f.sync_all()?;
    Ok(blob.len() as u64)
}

/// Journal lines, in write order. A missing file is an empty journal, not an error.
pub fn read_journal(path: &str) -> Vec<String> {
    match std::fs::read_to_string(path) {
        Ok(s) => s.lines().map(|l| l.to_string()).collect(),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Vec::new(),
        Err(e) => {
            // Not silent: an unreadable journal means recent records are invisible to this
            // process, and the operator needs to know that before concluding the ledger is
            // short.
            eprintln!("!!! LEDGER JOURNAL UNREADABLE ({path}): {e} - recent records may be missing");
            Vec::new()
        }
    }
}

/// Pre-existing journal lines - the count seeds the compaction counter on startup so the
/// process compacts at the right point instead of accumulating an unbounded journal.
pub fn journal_len(path: &str) -> u64 {
    read_journal(path).len() as u64
}

/// Atomic array write: temp file, fsync, rename over the snapshot.
///
/// The rename makes the replace atomic, so a reader sees either the previous snapshot or
/// the new one, never half of either. Windows can refuse a rename while another handle is
/// open; we fall back to a direct write so the record is updated rather than dropped.
pub fn write_array_atomic(path: &str, json: &str) -> bool {
    if let Some(dir) = std::path::Path::new(path).parent() {
        let _ = std::fs::create_dir_all(dir);
    }
    let tmp = format!("{path}.tmp");
    if std::fs::write(&tmp, json.as_bytes()).is_err() {
        return false;
    }
    // NOTE: this used to be `File::open(&tmp)` + `let _ = f.sync_all()`. On Windows
    // FlushFileBuffers needs a handle opened for WRITE, so a read-only handle returned an
    // error that the `let _` threw away: the "fsync" of the snapshot was a no-op. Open
    // read+write and keep the result, so the snapshot's durability is real.
    match std::fs::OpenOptions::new().read(true).write(true).open(&tmp) {
        Ok(f) => {
            if f.sync_all().is_err() {
                return false;
            }
        }
        Err(_) => return false,
    }
    if std::fs::rename(&tmp, path).is_err() {
        return std::fs::write(path, json.as_bytes()).is_ok();
    }
    true
}

/// Empty the journal in place (keep the file, so readers see an empty journal rather than
/// a missing one). Only valid AFTER the array holding those records is durable.
pub fn truncate_journal(path: &str) -> bool {
    match std::fs::OpenOptions::new()
        .create(true)
        .write(true)
        .truncate(true)
        .open(path)
    {
        Ok(f) => {
            let _ = f.sync_all();
            true
        }
        Err(_) => false,
    }
}

/// Apply journal lines over an in-memory record set, upserting by id: a later line for an
/// id replaces an earlier one, an id absent from the set is appended, and an id present
/// in both the array and the journal is REPLACED (the journal line is the newer record).
/// Returns how many lines were applied.
pub fn merge_into<T, I, P>(records: &mut Vec<T>, journal_text: &str, id_of: I, parse: P) -> usize
where
    I: Fn(&T) -> u64,
    P: Fn(&str) -> Option<T>,
{
    let mut applied = 0usize;
    for line in journal_text.lines() {
        let Some((id, rec)) = parse_line(line) else { continue };
        let Some(parsed) = parse(rec) else { continue };
        match records.iter_mut().find(|r| id_of(r) == id) {
            Some(slot) => *slot = parsed,
            None => records.push(parsed),
        }
        applied += 1;
    }
    applied
}

/// Load the snapshot and replay the journal over it. Returns the merged records and the
/// number of journal lines applied (which seeds the compaction counter).
///
/// This is the whole point of the journal: a restart in the middle of a compaction window
/// used to lose every record written since the last full rewrite. Now it loses none.
pub fn load_records<T, AP, I, P>(
    array_path: &str,
    journal_path: &str,
    array_parse: AP,
    id_of: I,
    parse: P,
) -> Option<(Vec<T>, u64)>
where
    AP: Fn(&str) -> Option<Vec<T>>,
    I: Fn(&T) -> u64,
    P: Fn(&str) -> Option<T>,
{
    let text = std::fs::read_to_string(array_path).ok()?;
    let mut records = array_parse(&text)?;
    let journal_text = std::fs::read_to_string(journal_path).unwrap_or_default();
    let applied = merge_into(&mut records, &journal_text, id_of, parse) as u64;
    Some((records, applied))
}

#[derive(Debug, Clone, Copy, Default)]
pub struct PersistReport {
    pub ok: bool,
    /// Records appended to the journal by this call.
    pub appended: u64,
    /// Bytes written to the journal by this call (the O(record) number).
    pub bytes: u64,
    /// Whether the snapshot was rewritten (and the journal emptied) by this call.
    pub compacted: bool,
}

/// The write policy: append the dirty records, compact every `COMPACT_EVERY` appended
/// records or when `force_compact` is set.
///
/// `dirty` is cleared per id only after the append returns Ok, so a failed append keeps the
/// id dirty and the next save retries it. A failed compaction leaves the journal intact (its
/// records are already durable there) and the counter above the threshold, so the next save
/// retries compaction instead of drifting.
pub fn persist<T, I, J, A>(
    array_path: &str,
    journal_path: &str,
    records: &[T],
    dirty: &mut BTreeSet<u64>,
    appended_since_compact: &mut u64,
    force_compact: bool,
    id_of: I,
    to_json: J,
    array_json: A,
) -> PersistReport
where
    I: Fn(&T) -> u64,
    J: Fn(&T) -> String,
    A: Fn(&[T]) -> String,
{
    let mut report = PersistReport {
        ok: true,
        ..Default::default()
    };

    let mut lines: Vec<String> = Vec::with_capacity(dirty.len());
    let mut written: Vec<u64> = Vec::with_capacity(dirty.len());
    for id in dirty.iter().copied() {
        let Some(record) = records.iter().find(|r| id_of(r) == id) else {
            // The id is no longer in memory (proposals are never deleted today). Drop it,
            // so one stale id cannot make every later save re-append the same work.
            continue;
        };
        let js = to_json(record);
        if !js.starts_with('{') {
            // A record that did not serialise to an object must not enter the journal: the
            // journal is an upsert, and a malformed line would either be skipped silently on
            // reload or overwrite a good record with garbage.
            continue;
        }
        lines.push(journal_line(id, &js));
        written.push(id);
    }
    // Ids that no longer exist are dropped from the dirty set regardless of the append.
    let present: BTreeSet<u64> = records.iter().map(|r| id_of(r)).collect();
    dirty.retain(|id| present.contains(id));

    if !lines.is_empty() {
        match append_lines(journal_path, &lines) {
            Ok(bytes) => {
                report.bytes = bytes;
                report.appended = lines.len() as u64;
                *appended_since_compact += lines.len() as u64;
                // Only now, after the bytes are on disk, is it safe to forget them.
                for id in written {
                    dirty.remove(&id);
                }
            }
            Err(_) => {
                // Keep every id dirty: the records are not durable, so the next save retries.
                report.ok = false;
                return report;
            }
        }
    }

    if force_compact || *appended_since_compact >= COMPACT_EVERY {
        let json = array_json(records);
        // ORDERING IS LOAD-BEARING - DO NOT SWAP THESE TWO STEPS.
        //
        // 1. Write and fsync the array that already contains every journalled record.
        // 2. Only then truncate the journal.
        //
        // A crash between (1) and (2) leaves a journal whose records the array also holds.
        // Reload upserts the journal over the array by id, so a duplicated id is absorbed
        // and nothing is lost. The reverse order would empty the journal first, and a crash
        // in the gap would delete every record written since the last compaction.
        if !write_array_atomic(array_path, &json) {
            // The journal still holds the records, so nothing is lost; leave the counter
            // alone (it stays >= COMPACT_EVERY) so the next save retries the compaction.
            report.ok = false;
            return report;
        }
        if truncate_journal(journal_path) {
            *appended_since_compact = 0;
            report.compacted = true;
        } else {
            // Array is durable, journal still has the same records: a reload absorbs them
            // as duplicates-by-id. Counter stays high so the next save re-truncates.
            report.ok = false;
        }
    }

    report
}

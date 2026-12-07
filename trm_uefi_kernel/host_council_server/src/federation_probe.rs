//! Federation reachability - separating CONFIGURED topology from VERIFIED peers.
//!
//! WHAT WAS WRONG
//! The federation endpoints GENERATED 100 peers from a hardcoded tier table:
//!     ("Tier 1: Core Host & Ingestion", 10, "100.93.191.", 0.45, "PRIMARY_ONLINE"),
//!     ...
//! building each address as `format!("{}{}", ip_prefix, i)`. Every one was served
//! with `"is_active": true` and a status like PRIMARY_ONLINE, plus a synthetic
//! latency of `base_lat + i*0.12`. /federation/stats then asserted
//! `active_nodes: 100`, `offline_nodes: 0`, `data_integrity: "100.0000%"` and a
//! merkle_root, while /swarm/telemetry on the SAME PROCESS reported 2.
//!
//! Measured: this machine's own address is 100.93.191.43 - the tier prefixes are
//! enumerations of its own subnet - and NONE of the 100 answered a 1s TCP connect.
//! So the platform was reporting a 100-node, 100%-integrity, zero-offline
//! federation that it had never contacted and could not reach.
//!
//! THE DISTINCTION THIS MODULE ADDS
//!   CONFIGURED - what the tier table declares. A real, checkable config count.
//!   VERIFIED   - what actually answered a probe. Measured here.
//! They are different numbers and the API now reports both, so "configured" can
//! never be mistaken for "reachable".

use std::net::{TcpStream, ToSocketAddrs};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Mutex;
use std::time::Duration;

pub struct ProbeResult {
    pub configured: usize,
    pub verified: usize,
    pub probed: usize,
    pub method: String,
}

static VERIFIED: AtomicUsize = AtomicUsize::new(0);
static PROBED: AtomicUsize = AtomicUsize::new(0);
static CONFIGURED: AtomicUsize = AtomicUsize::new(0);
// MEASURED 2026-12-07: this was a OnceLock, so the FIRST list to arrive pinned the probe set for the life of the
// process. Three routes call init_probe with different lists (quorum, /federation/peers, telemetry) and a peer
// added to config/federation_peers.json afterwards was never probed - reported CONFIGURED_UNREACHABLE while a TCP
// connect to it completed in 8-54 ms. The bridge is now keyed on the host list: a different set re-probes.
/// Per-peer outcomes, index-aligned with the configured list, so request
/// handlers can read reachability WITHOUT re-probing. Re-probing per request
/// cost 100 x 80ms = 8s on every call - the cache must hold the detail, not
/// just the totals.
struct ProbeState {
    hosts: Vec<(String, u16)>,
    ok: Vec<bool>,
    at: std::time::Instant,
}
/// A peer that was up when probed can go down a minute later. Measured 2026-12-07: with the cache keyed only on the
/// host list, /federation/stats reported "4 reachable, 0 offline" while NODE-004 refused every connection - the
/// answer had been true when it was taken. Four parallel 150 ms probes per TTL costs ~150 ms once.
const PROBE_TTL: std::time::Duration = std::time::Duration::from_secs(15);
static STATE: Mutex<Option<ProbeState>> = Mutex::new(None);

/// Probe one address:port with a short timeout. Returns true only on a completed
/// TCP handshake - i.e. something is listening AND routable.
pub fn probe(host: &str, port: u16, timeout_ms: u64) -> bool {
    let addr = format!("{}:{}", host, port);
    let sock = match addr.to_socket_addrs() {
        Ok(mut it) => match it.next() {
            Some(s) => s,
            None => return false,
        },
        Err(_) => return false,
    };
    TcpStream::connect_timeout(&sock, Duration::from_millis(timeout_ms)).is_ok()
}

/// Probe the whole configured peer set once, in parallel, and cache the counts.
/// 100 sequential 150ms probes would cost 15s; one thread per peer costs ~150ms.
pub fn init_probe(hosts: Vec<(String, u16)>) {
    init_probe_ttl(hosts, PROBE_TTL);
}

/// Same path with an explicit freshness window, so a test can prove expiry without a 15 s sleep.
pub fn init_probe_ttl(hosts: Vec<(String, u16)>, ttl: std::time::Duration) {
    let Ok(mut guard) = STATE.lock() else { return };
    if let Some(existing) = guard.as_ref() {
        if existing.hosts == hosts && existing.at.elapsed() < ttl {
            return; // same set, still fresh: keep the cache
        }
    }
    let handles: Vec<_> = hosts
        .iter()
        .cloned()
        .map(|(h, p)| std::thread::spawn(move || probe(&h, p, 150)))
        .collect();
    let ok: Vec<bool> = handles
        .into_iter()
        .map(|t| matches!(t.join(), Ok(true)))
        .collect();
    CONFIGURED.store(hosts.len(), Ordering::Relaxed);
    PROBED.store(ok.len(), Ordering::Relaxed);
    VERIFIED.store(ok.iter().filter(|hit| **hit).count(), Ordering::Relaxed);
    *guard = Some(ProbeState { hosts, ok, at: std::time::Instant::now() });
}

pub fn result() -> ProbeResult {
    ProbeResult {
        configured: CONFIGURED.load(Ordering::Relaxed),
        verified: VERIFIED.load(Ordering::Relaxed),
        probed: PROBED.load(Ordering::Relaxed),
        method: "TCP connect to council port, 150 ms timeout, one thread per peer".to_string(),
    }
}

/// Per-peer reachability at `index`, from the CACHED probe. Returns None if no
/// probe has run yet, so callers can distinguish "unprobed" from "unreachable"
/// instead of silently reporting `false`.
pub fn peer_reachable(index: usize) -> Option<bool> {
    STATE
        .lock()
        .ok()
        .and_then(|g| g.as_ref().and_then(|s| s.ok.get(index).copied()))
}

/// Cached probe outcome, if a probe has been run.
pub fn cached() -> Option<ProbeResult> {
    STATE
        .lock()
        .ok()
        .and_then(|g| if g.is_some() { Some(result()) } else { None })
}

#[cfg(test)]
mod tests {
    use super::*;

    /// One test on purpose: init_probe drives global state, so two tests calling it in parallel would race.
    ///
    /// The regression it pins: the probe used to be a OnceLock, so the FIRST host list pinned the set for the
    /// process lifetime and a peer added afterwards read as CONFIGURED_UNREACHABLE. Measured 2026-12-07 against
    /// the laptop, which answered a TCP connect in 8-54 ms while this function reported it unreachable.
    #[test]
    fn probe_tracks_the_current_host_set_and_never_invents_a_verdict() {
        use std::net::TcpListener;

        // A live listener we control, so "reachable" is a fact rather than a hope.
        let live = TcpListener::bind("127.0.0.1:0").expect("bind a listener");
        let live_port = live.local_addr().unwrap().port();

        let ttl = std::time::Duration::from_millis(200);

        // First set: a port nothing listens on.
        init_probe_ttl(vec![("127.0.0.1".to_string(), 1u16)], ttl);
        assert_eq!(peer_reachable(0), Some(false), "closed port must read as probed-and-false");
        assert_eq!(peer_reachable(1), None, "an index outside the probe set was never probed, not unreachable");

        // Second, different set: must re-probe, not reuse the first answer.
        init_probe_ttl(vec![("127.0.0.1".to_string(), live_port)], ttl);
        assert_eq!(peer_reachable(0), Some(true), "a changed host set has to be re-probed");

        // Same set again, still inside the TTL: the cached answer stands rather than being re-spun.
        init_probe_ttl(vec![("127.0.0.1".to_string(), live_port)], ttl);
        assert_eq!(peer_reachable(0), Some(true));
        // A peer that dies must stop reading as reachable once the TTL expires (analysed: the old cache was
        // permanent for an unchanged host set, so a downed node kept reporting REACHABLE).
        drop(live);
        std::thread::sleep(ttl + std::time::Duration::from_millis(50));
        init_probe_ttl(vec![("127.0.0.1".to_string(), live_port)], ttl);
        assert_eq!(peer_reachable(0), Some(false), "stale reachability has to expire");
    }
}

//! Cross-node dispatch: the transport `/council/federation/dispatch` said did not exist.
//!
//! That route's own refusal listed what would be needed: "a task envelope (id, payload, deadline, signature)", "a
//! receiver route on the peer", "an ack path so dispatch can be verified rather than announced". This is the
//! smallest honest version of that: **GET only, no envelope, no signature**, every answer carrying the peer's status,
//! the measured latency, and whether the peer actually answered the question.
//!
//! Voltage doctrine applied to the fabric: nothing here is asserted. A peer is reachable because a request returned,
//! a value is the peer's because the peer produced it, and a peer that answers `{"status":"ok"}` to everything is
//! labelled CATCH_ALL rather than counted as a success - that exact catch-all is the defect this platform removed from
//! itself (CHANGELOG: "Catch-all masked every missing endpoint") and NODE-002 still has.
//!
//! Deliberately NOT in v1: POST dispatch (no envelope/signature, so a peer cannot authenticate origin), retries,
//! streaming, and any claim of "workers dispatched". A dispatch that cannot fail is not a dispatch.

use serde_json::{json, Value};
use std::io::{Read, Write};
use std::net::{TcpStream, ToSocketAddrs};
use std::time::{Duration, Instant};

const PEER_PORT: u16 = 8022;
const CONNECT_TIMEOUT: Duration = Duration::from_millis(1500);
const IO_TIMEOUT: Duration = Duration::from_secs(5);
const MAX_BODY: usize = 2 * 1024 * 1024;
const TOKEN_FILE: &str = "C:/ProgramData/trm/council_token.txt";

/// Paths a fabric dispatch may ask a peer for. Read-only by construction: every entry is a GET that reports state.
pub const ALLOWED_PREFIXES: &[&str] = &[
    "/health",
    "/system",
    "/k3/",
    "/tiers/admission",
    "/council/motions",
    "/council/status",
    "/federation",
    "/selfcheck/",
    "/ready",
];

#[derive(Debug, Clone)]
pub struct Peer {
    pub id: String,
    pub name: String,
    pub ip: String,
}

fn token() -> String {
    std::env::var("COUNCIL_AUTH_TOKEN")
        .ok()
        .filter(|t| !t.trim().is_empty())
        .or_else(|| std::fs::read_to_string(TOKEN_FILE).ok())
        .map(|t| t.trim().to_string())
        .unwrap_or_default()
}

/// The configured council peers, from the same file `/federation/peers` reads.
pub fn peers() -> Vec<Peer> {
    let path = format!("{}/config/federation_peers.json", env!("CARGO_MANIFEST_DIR"));
    let Ok(text) = std::fs::read_to_string(path) else { return Vec::new() };
    let Ok(v) = serde_json::from_str::<Value>(&text) else { return Vec::new() };
    v.get("peers")
        .and_then(|p| p.as_array())
        .map(|arr| {
            arr.iter()
                .filter_map(|p| {
                    Some(Peer {
                        id: p.get("id")?.as_str()?.to_string(),
                        name: p.get("name").and_then(|n| n.as_str()).unwrap_or("").to_string(),
                        ip: p.get("ip").and_then(|i| i.as_str())?.to_string(),
                    })
                })
                .collect()
        })
        .unwrap_or_default()
}

/// A peer that says `{"status":"ok"}` to every request has not answered anything - that is the catch-all class.
pub fn is_catch_all(body: &str) -> bool {
    match serde_json::from_str::<Value>(body) {
        Ok(Value::Object(o)) => o.len() == 1 && o.get("status").and_then(|s| s.as_str()) == Some("ok"),
        _ => false,
    }
}

/// One GET over a fresh TCP connection. Returns the status code and body, or a named failure.
fn get_once(host: &str, path: &str, token: &str) -> Result<(u16, String), String> {
    let addr = format!("{host}:{PEER_PORT}");
    let sock = addr
        .to_socket_addrs()
        .map_err(|e| format!("resolve: {e}"))?
        .next()
        .ok_or_else(|| "resolve: no address".to_string())?;
    let mut stream = TcpStream::connect_timeout(&sock, CONNECT_TIMEOUT).map_err(|e| format!("connect: {e}"))?;
    stream.set_read_timeout(Some(IO_TIMEOUT)).ok();
    stream.set_write_timeout(Some(IO_TIMEOUT)).ok();
    let req = format!(
        "GET {path} HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\nAccept: application/json\r\nX-Council-Token: {token}\r\n\r\n"
    );
    stream.write_all(req.as_bytes()).map_err(|e| format!("write: {e}"))?;

    let mut buf = Vec::new();
    let mut chunk = [0u8; 8192];
    loop {
        match stream.read(&mut chunk) {
            Ok(0) => break,
            Ok(n) => {
                buf.extend_from_slice(&chunk[..n]);
                if buf.len() > MAX_BODY {
                    return Err(format!("body exceeded {MAX_BODY} bytes"));
                }
            }
            Err(e) => {
                if buf.is_empty() {
                    return Err(format!("read: {e}"));
                }
                break;
            }
        }
    }
    let text = String::from_utf8_lossy(&buf).to_string();
    let (head, body) = match text.split_once("\r\n\r\n") {
        Some((h, b)) => (h, b),
        None => return Err("malformed response: no header terminator".to_string()),
    };
    let code = head
        .lines()
        .next()
        .and_then(|l| l.split_whitespace().nth(1))
        .and_then(|c| c.parse::<u16>().ok())
        .ok_or_else(|| "malformed response: no status code".to_string())?;
    Ok((code, body.to_string()))
}

fn one_target(peer: &Peer, path: &str, token: &str) -> Value {
    let t0 = Instant::now();
    match get_once(&peer.ip, path, token) {
        Ok((code, body)) => {
            let latency = t0.elapsed().as_micros() as u64;
            let catch_all = is_catch_all(&body);
            let verdict = if catch_all {
                "CATCH_ALL"
            } else if code == 200 {
                "ANSWERED"
            } else {
                "REFUSED"
            };
            let parsed: Value = serde_json::from_str(&body).unwrap_or_else(|_| json!({ "raw": body.chars().take(300).collect::<String>() }));
            json!({
                "node": peer.id,
                "name": peer.name,
                "ip": peer.ip,
                "status_code": code,
                "verdict": verdict,
                "latency_us": latency,
                "answered_by_peer": !catch_all && code == 200,
                "body": parsed,
            })
        }
        Err(e) => json!({
            "node": peer.id,
            "name": peer.name,
            "ip": peer.ip,
            "status_code": Value::Null,
            "verdict": "UNREACHABLE",
            "latency_us": t0.elapsed().as_micros() as u64,
            "answered_by_peer": false,
            "error": e,
        }),
    }
}

/// `POST /council/federation/dispatch` with `{"path": "/k3/status", "node": "NODE-004"}`.
/// Without `node`, every configured peer is asked and the answers are returned side by side.
pub fn dispatch(path: &str, node: Option<&str>) -> (Value, u16) {
    let bare = path.split('?').next().unwrap_or(path);
    if !bare.starts_with('/') || !ALLOWED_PREFIXES.iter().any(|p| bare.starts_with(p)) {
        return (
            json!({
                "status": "REFUSED",
                "reason": "v1 dispatch is GET-only and restricted to read-only introspection paths",
                "path": path,
                "allowed_prefixes": ALLOWED_PREFIXES,
                "why": "a POST carries no envelope or signature in v1, so a peer could not authenticate the origin; \
                        allowing writes without that would be a dispatch that cannot fail"
            }),
            400,
        );
    }
    let token = token();
    let all = peers();
    if all.is_empty() {
        return (json!({"status": "NO_PEERS", "detail": "config/federation_peers.json has no peers"}), 503);
    }
    let targets: Vec<Peer> = match node {
        Some(n) => {
            let want = n.trim().to_ascii_uppercase();
            let hit: Vec<Peer> = all
                .iter()
                .filter(|p| p.id.to_ascii_uppercase() == want || p.name.to_ascii_lowercase().contains(&n.to_ascii_lowercase()))
                .cloned()
                .collect();
            if hit.is_empty() {
                return (
                    json!({
                        "status": "UNKNOWN_NODE",
                        "requested": n,
                        "configured": all.iter().map(|p| json!({"id": p.id, "ip": p.ip})).collect::<Vec<_>>()
                    }),
                    404,
                );
            }
            hit
        }
        None => all.clone(),
    };

    let results: Vec<Value> = targets.iter().map(|p| one_target(p, path, &token)).collect();
    let answered = results.iter().filter(|r| r["answered_by_peer"] == json!(true)).count();
    let catch_all = results.iter().filter(|r| r["verdict"] == json!("CATCH_ALL")).count();
    let unreachable = results.iter().filter(|r| r["verdict"] == json!("UNREACHABLE")).count();

    (
        json!({
            "status": if answered > 0 { "ANSWERED" } else { "NO_ANSWER" },
            "path": path,
            "asked": results.len(),
            "answered": answered,
            "catch_all": catch_all,
            "unreachable": unreachable,
            "results": results,
            "basis": "each row is one GET from this process to that peer: status code, measured latency and the peer's \
                      own body. answered_by_peer is false for a catch-all 200 and for anything that is not 200 - a peer \
                      answering `{\"status\":\"ok\"}` to every path has not answered the question",
            "not_in_v1": ["POST dispatch (no envelope/signature)", "retries", "queueing", "any 'workers dispatched' count"]
        }),
        200,
    )
}

/// `GET /fabric/status` - one view of every configured node: identity, measured latency, catch-all class.
pub fn status() -> Value {
    let token = token();
    let nodes: Vec<Value> = peers()
        .iter()
        .map(|p| {
            let t0 = Instant::now();
            let (identity, reachable) = match get_once(&p.ip, "/health", &token) {
                Ok((code, body)) => {
                    let kernel = serde_json::from_str::<Value>(&body)
                        .ok()
                        .and_then(|v| v.get("kernel").and_then(|k| k.as_str()).map(|s| s.to_string()));
                    (kernel, code == 200)
                }
                Err(_) => (None, false),
            };
            // A node's /health can be a real payload while every OTHER path is a catch-all (measured on NODE-002: its
            // /health is structured, but /definitely-not-a-route also returns 200 {"status":"ok"}). So the catch-all
            // class is tested with a path that cannot exist, not with /health.
            let catch_all = match get_once(&p.ip, "/__fabric_catchall_probe__", &token) {
                Ok((code, body)) => code == 200 && is_catch_all(&body),
                Err(_) => false,
            };
            json!({
                "node": p.id,
                "name": p.name,
                "ip": p.ip,
                "reachable": reachable,
                "catch_all": catch_all,
                "identity": identity,
                "latency_us": t0.elapsed().as_micros() as u64,
            })
        })
        .collect();
    let live = nodes.iter().filter(|n| n["reachable"] == json!(true)).count();
    json!({
        "nodes": nodes,
        "configured": nodes.len(),
        "answerable": live,
        "catch_all_nodes": nodes.iter().filter(|n| n["catch_all"] == json!(true)).count(),
        "monad_anchor": "0x4D4F4E4144000001",
        "basis": "one GET /health per configured peer, measured per call; identity is the peer's own kernel string, \
                  never a label from this config file"
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_catch_all_200_is_not_an_answer() {
        assert!(is_catch_all(r#"{"status":"ok"}"#));
        assert!(is_catch_all(r#" { "status" : "ok" } "#));
        // A real health payload must not be mistaken for the catch-all.
        assert!(!is_catch_all(r#"{"status":"ok","kernel":"v20"}"#));
        assert!(!is_catch_all(r#"{"status":"HEALTHY"}"#));
        assert!(!is_catch_all("not json"));
    }

    #[test]
    fn v1_refuses_paths_it_cannot_dispatch() {
        let (body, code) = dispatch("/platform/shutdown", None);
        assert_eq!(code, 400);
        assert_eq!(body["status"], "REFUSED");
        let (body2, code2) = dispatch("/k3/status", None);
        assert_ne!(code2, 400, "an allowed path must not be refused by the allowlist");
        assert_ne!(body2["status"], "REFUSED");
    }
}

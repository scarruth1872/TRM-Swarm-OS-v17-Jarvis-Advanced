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
use std::sync::Mutex;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

const PEER_PORT: u16 = 8022;
const CONNECT_TIMEOUT: Duration = Duration::from_millis(1500);
const IO_TIMEOUT: Duration = Duration::from_secs(5);
const MAX_BODY: usize = 2 * 1024 * 1024;
const TOKEN_FILE: &str = "C:/ProgramData/trm/council_token.txt";
/// Envelope clock skew allowance: a peer may put a deadline at most this far out.
const MAX_ENVELOPE_AHEAD_SECS: u64 = 300;
/// Replay window kept in memory (ids seen). Bounded so a peer cannot grow it without limit.
const REPLAY_CAP: usize = 4096;
const JOURNAL_REL: &str = "/../../data/fabric_journal.jsonl";

static SEEN: Mutex<Vec<(String, Instant)>> = Mutex::new(Vec::new());

/// Paths a fabric dispatch may ask a peer for. Read-only by construction: every entry is a GET that reports state.
pub const ALLOWED_PREFIXES: &[&str] = &[
    "/health",
    "/system",
    "/k3/",
    "/tiers/admission",
    "/council/motions",
    "/council/status",
    "/federation",
    "/fabric/",
    "/selfcheck/",
    "/ready",
];

/// Paths a peer may be asked to EXECUTE, not just read. Deliberately tiny: an allowlist that grows without a measured
/// need is how a read channel quietly becomes a remote shell. `/autonomy/tick` is here because it is the one route whose
/// whole meaning is "run your own loop now" - the peer acts on itself, on its own data, and reports its own receipt.
/// A write is only reachable inside a signed v2 envelope; there is no unauthenticated write path.
/// `/council/work/report` is here so the node that EXECUTED work can file the report that closes it: the dispatcher may
/// not close its own item, so the owner needs a way to say so. The route itself still refuses a report that does not
/// name the item's owner.
pub const ALLOWED_WRITE_PREFIXES: &[&str] = &["/autonomy/tick", "/council/work/report"];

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
        // The documented ProgramData file is ACL'd SYSTEM-only; a kernel started by an unelevated supervisor runs as
        // the user and cannot read it, while the user-scoped copy is readable. Same resolution order the peers'
        // own launchers use, so a fabric call does not fail for a reason the token never had.
        .or_else(|| {
            std::env::var("USERPROFILE")
                .ok()
                .and_then(|h| std::fs::read_to_string(std::path::Path::new(&h).join(".trm").join("council_token.txt")).ok())
        })
        .map(|t| t.trim().to_string())
        .unwrap_or_default()
}


/// Shared with sibling fabric modules: the local council token, without exposing the file path to them.
pub fn token_public() -> String {
    token()
}

/// Shared with sibling fabric modules: one read-only GET against a peer.
pub fn probe(host: &str, path: &str) -> Result<(u16, String), String> {
    request_once(host, "GET", path, &token(), "", &[])
}

/// A peer view that may take longer than a health check (a cold fabric union probes its own peers).
pub fn probe_with_timeout(host: &str, path: &str, secs: u64) -> Result<(u16, String), String> {
    request_once_timeout(host, "GET", path, &token(), "", &[], Duration::from_secs(secs))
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
    request_once(host, "GET", path, token, "", &[])
}

/// One request over a fresh TCP connection, with optional body and extra headers.
fn request_once(host: &str, method: &str, path: &str, token: &str, body: &str, extra: &[(&str, &str)]) -> Result<(u16, String), String> {
    request_once_timeout(host, method, path, token, body, extra, IO_TIMEOUT)
}

fn request_once_timeout(
    host: &str,
    method: &str,
    path: &str,
    token: &str,
    body: &str,
    extra: &[(&str, &str)],
    io_timeout: Duration,
) -> Result<(u16, String), String> {
    let addr = format!("{host}:{PEER_PORT}");
    let sock = addr
        .to_socket_addrs()
        .map_err(|e| format!("resolve: {e}"))?
        .next()
        .ok_or_else(|| "resolve: no address".to_string())?;
    let mut stream = TcpStream::connect_timeout(&sock, CONNECT_TIMEOUT).map_err(|e| format!("connect: {e}"))?;
    stream.set_read_timeout(Some(io_timeout)).ok();
    stream.set_write_timeout(Some(io_timeout)).ok();
    let extra_hdr: String = extra.iter().map(|(k, v)| format!("{k}: {v}\r\n")).collect();
    let mut req = format!(
        "{method} {path} HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\nAccept: application/json\r\nX-Council-Token: {token}\r\n{extra_hdr}"
    );
    if !body.is_empty() {
        req.push_str(&format!("Content-Type: application/json\r\nContent-Length: {}\r\n", body.len()));
    }
    req.push_str("\r\n");
    req.push_str(body);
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
///
/// This node is composed **in process** and never asked over the wire. Measured 2026-12-08: including self made the
/// route probe its own tailnet address, which waited 2,030,037 us on a connection the same server had to accept, and
/// reported the host as a peer of itself. A node cannot measure itself through its own front door.
pub fn status() -> Value {
    let token = token();
    let me = self_id();
    let self_name = peers()
        .into_iter()
        .find(|p| p.id == me)
        .map(|p| p.name)
        .unwrap_or_else(|| "this host".to_string());
    let mut nodes: Vec<Value> = vec![json!({
        "node": me,
        "name": self_name,
        "ip": "127.0.0.1",
        "self": true,
        "reachable": true,
        "catch_all": false,
        "identity": format!("Native Rust Sovereign Kernel {}", crate::KERNEL_VERSION),
        "latency_us": Value::Null,
        "source": "in-process",
        "why": "composed in process, not asked over HTTP: a node cannot dispatch to itself as a peer",
    })];
    for p in peers().into_iter().filter(|p| p.id != me) {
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
        nodes.push(json!({
            "node": p.id,
            "name": p.name,
            "ip": p.ip,
            "self": false,
            "reachable": reachable,
            "catch_all": catch_all,
            "identity": identity,
            "latency_us": t0.elapsed().as_micros() as u64,
            "source": "over the wire",
        }));
    }
    let live = nodes.iter().filter(|n| n["reachable"] == json!(true)).count();
    json!({
        "nodes": nodes,
        "self": me,
        "configured": nodes.len(),
        "answerable": live,
        "catch_all_nodes": nodes.iter().filter(|n| n["catch_all"] == json!(true)).count(),
        "participants": participants(),
        "monad_anchor": "0x4D4F4E4144000001",
        "basis": "this node composed in process; one GET /health per configured peer, measured per call. Identity is \
                  the peer's own kernel string, never a label from this config file"
    })
}


// ============================================================================================
// Signed envelopes (v1): a peer may not only be asked, it may be asked WITH provenance.
// ============================================================================================
//
// The laptop's `/federation/sync` records what it receives as `auth_mode: "anchor_only"` with
// `auth_verified: false` - it notes that a request arrived and that the caller *declared* an identity. An envelope
// is what turns that into a fact: HMAC-SHA256 over (v, id, from, path, deadline) with the federation secret, a
// deadline the receiver enforces, and an id the receiver refuses twice. `ofp_wire::federation_secret` and
// `ofp_wire::hmac_sha256` are the platform's own primitives; nothing new is invented here.

fn now_unix() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0)
}

fn to_hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

/// The exact bytes that are signed. Field order is fixed so a peer cannot re-order its way to a second meaning.
pub fn envelope_canonical(id: &str, from: &str, path: &str, deadline: u64) -> String {
    format!("v1\n{id}\n{from}\n{path}\n{deadline}")
}

pub fn envelope_signature(secret: &str, id: &str, from: &str, path: &str, deadline: u64) -> String {
    to_hex(&crate::fabric_crypto::hmac_sha256(
        secret.as_bytes(),
        envelope_canonical(id, from, path, deadline).as_bytes(),
    ))
}

/// A body travels with the envelope only in v2. It is signed by tag, not by a plain digest: the tag is an HMAC under
/// the federation secret, so an intermediary that can read the envelope still cannot swap the payload and re-sign it.
/// The canonical string carries the tag, which means method and payload are covered by exactly one signature.
pub fn envelope_canonical_v2(id: &str, from: &str, path: &str, deadline: u64, method: &str, body_tag: &str) -> String {
    format!("v2\n{id}\n{from}\n{path}\n{deadline}\n{method}\n{body_tag}")
}

pub fn body_tag(secret: &str, body: &str) -> String {
    to_hex(&crate::fabric_crypto::hmac_sha256(
        secret.as_bytes(),
        format!("body\n{body}").as_bytes(),
    ))
}

pub fn envelope_signature_v2(
    secret: &str,
    id: &str,
    from: &str,
    path: &str,
    deadline: u64,
    method: &str,
    body_tag: &str,
) -> String {
    to_hex(&crate::fabric_crypto::hmac_sha256(
        secret.as_bytes(),
        envelope_canonical_v2(id, from, path, deadline, method, body_tag).as_bytes(),
    ))
}

/// The reply signature covers the payload too, so a peer cannot answer `200 REFUSED` and have it read as success:
/// the answer's own body is inside the signature and `send_v2` verifies the class it reports.
pub fn response_signature_v2(secret: &str, id: &str, code: u16, body_tag: &str) -> String {
    to_hex(&crate::fabric_crypto::hmac_sha256(
        secret.as_bytes(),
        format!("resp2\n{id}\n{code}\n{body_tag}").as_bytes(),
    ))
}

/// Sign a reply over its own content. The tag is taken from the object *without* the three signature fields, so a
/// sender can strip them, re-serialise and recompute - which makes a substituted payload detectable, not just a
/// substituted status code. Both sides serialise with `serde_json`'s ordered map, so the bytes agree.
pub fn sign_reply(secret: &str, id: &str, code: u16, mut obj: Value) -> Value {
    let tag = body_tag(secret, &obj.to_string());
    let sig = response_signature_v2(secret, id, code, &tag);
    if let Some(m) = obj.as_object_mut() {
        m.insert("resp_v".into(), json!(2));
        m.insert("resp_body_tag".into(), json!(tag));
        m.insert("resp_sig".into(), json!(sig));
    }
    obj
}

/// True when a reply's own fields carry the peer's signature over exactly this content.
pub fn reply_verifies(secret: &str, id: &str, code: u16, reply: &Value) -> bool {
    let tag = reply.get("resp_body_tag").and_then(|t| t.as_str()).unwrap_or("");
    let sig = reply.get("resp_sig").and_then(|t| t.as_str()).unwrap_or("");
    if tag.is_empty() || sig.is_empty() {
        return false;
    }
    let mut probe = reply.clone();
    if let Some(m) = probe.as_object_mut() {
        m.remove("resp_v");
        m.remove("resp_body_tag");
        m.remove("resp_sig");
    }
    let recomputed = body_tag(secret, &probe.to_string());
    recomputed == tag && sig == response_signature_v2(secret, id, code, &recomputed)
}

/// What an envelope asks this node to do, after the signature verified. `method` is never taken from the caller's
/// request line: it comes from the signed canonical string, so a GET cannot be upgraded to a POST in flight.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Checked {
    pub path: String,
    pub method: String,
    pub body: String,
}

fn new_envelope_id() -> String {
    let n = SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_nanos()).unwrap_or(0);
    to_hex(&crate::fabric_crypto::hmac_sha256(
        format!("{n}:{}", std::process::id()).as_bytes(),
        b"fabric-envelope-id",
    ))[..32]
        .to_string()
}

fn remember_envelope(id: &str) -> bool {
    let mut seen = match SEEN.lock() {
        Ok(s) => s,
        Err(p) => p.into_inner(),
    };
    if seen.iter().any(|(i, _)| i == id) {
        return false;
    }
    seen.push((id.to_string(), Instant::now()));
    if seen.len() > REPLAY_CAP {
        seen.remove(0);
    }
    true
}

/// Pure verification, so it can be tested without a live socket. Returns Ok(path) when the envelope is acceptable.
pub fn check_envelope(env: &Value, secret: &str, now: u64) -> Result<Checked, (u16, String)> {
    let v = env.get("v").and_then(|x| x.as_u64()).unwrap_or(0);
    if v != 1 && v != 2 {
        return Err((400, format!("unsupported envelope version {v}")));
    }
    let id = env.get("id").and_then(|x| x.as_str()).unwrap_or("");
    let from = env.get("from").and_then(|x| x.as_str()).unwrap_or("");
    let path = env.get("path").and_then(|x| x.as_str()).unwrap_or("");
    let deadline = env.get("deadline_unix").and_then(|x| x.as_u64()).unwrap_or(0);
    let sig = env.get("sig").and_then(|x| x.as_str()).unwrap_or("");
    if id.is_empty() || from.is_empty() || path.is_empty() || sig.is_empty() || deadline == 0 {
        return Err((400, "envelope missing id, from, path, deadline_unix or sig".to_string()));
    }
    // v2 carries a method and a payload; v1 is a read by definition and cannot be talked into one.
    let (method, body) = if v == 2 {
        let m = env.get("method").and_then(|x| x.as_str()).unwrap_or("");
        if m != "GET" && m != "POST" {
            return Err((400, format!("envelope method {m:?} is not GET or POST")));
        }
        (
            m.to_string(),
            env.get("body").and_then(|x| x.as_str()).unwrap_or("").to_string(),
        )
    } else {
        ("GET".to_string(), String::new())
    };
    let tag = body_tag(secret, &body);
    let want = if v == 2 {
        envelope_signature_v2(secret, id, from, path, deadline, &method, &tag)
    } else {
        envelope_signature(secret, id, from, path, deadline)
    };
    if want != sig {
        return Err((401, "signature does not verify against the federation secret".to_string()));
    }
    if deadline < now {
        return Err((408, format!("envelope expired {}s ago", now - deadline)));
    }
    if deadline > now + MAX_ENVELOPE_AHEAD_SECS {
        return Err((
            400,
            format!("deadline is {}s ahead; maximum is {MAX_ENVELOPE_AHEAD_SECS}s", deadline - now),
        ));
    }
    let bare = path.split('?').next().unwrap_or(path);
    if !bare.starts_with('/') {
        return Err((400, format!("path {bare:?} is not a path")));
    }
    // Two allowlists, and they are not the same list: a write is only reachable on a path someone deliberately added
    // to the write set, with the reason recorded next to it.
    if method == "POST" {
        if !ALLOWED_WRITE_PREFIXES.iter().any(|p| bare.starts_with(p)) {
            return Err((
                400,
                format!(
                    "path {bare} is not in the write allowlist {ALLOWED_WRITE_PREFIXES:?}; a signed envelope still \
                     cannot reach a route nobody opened for work"
                ),
            ));
        }
    } else if !ALLOWED_PREFIXES.iter().any(|p| bare.starts_with(p)) {
        return Err((400, format!("path {bare} is not in the read-only dispatch allowlist")));
    }
    Ok(Checked {
        path: path.to_string(),
        method,
        body,
    })
}

fn journal_path() -> String {
    format!("{}{JOURNAL_REL}", env!("CARGO_MANIFEST_DIR"))
}

/// Every fabric action is written down: the platform should be able to say what crossed its boundary, and I am a
/// participant in it, not an operator outside it.
fn journal_append(row: Value) {
    let line = format!("{row}\n");
    let path = journal_path();
    // Never discard a journal write silently. Measured 2026-12-08 on NODE-004: its tree had no `data/` directory, so
    // every `let _ = open(...)` failed and that node had recorded NO fabric action at all while answering normally -
    // a node whose journal is empty looks exactly like a node with nothing to report. Create the parent once, then say
    // so on stderr if the write still fails; an unwritable journal is a fault, not a quiet success.
    let write = |p: &str| {
        std::fs::OpenOptions::new()
            .create(true)
            .append(true)
            .open(p)
            .and_then(|mut f| f.write_all(line.as_bytes()))
    };
    if write(&path).is_ok() {
        return;
    }
    if let Some(parent) = std::path::Path::new(&path).parent() {
        if std::fs::create_dir_all(parent).is_ok() && write(&path).is_ok() {
            return;
        }
    }
    eprintln!("FABRIC JOURNAL UNWRITABLE: {path} — the action happened but is not on disk");
}

/// `POST /fabric/inbound` - verify an envelope, then execute it locally and sign the answer.
/// Which key an inbound envelope must verify under.
///
/// A single shared secret makes "who sent this" a claim: every holder can sign as any node, so the ledger can only
/// repeat what the envelope typed. A per-node key makes it a fact. The rule is deliberately fail-closed per node:
/// once a key is registered for `NODE-004`, a shared-secret signature claiming to be `NODE-004` is NOT accepted -
/// accepting it would make the registered key decorative.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum KeyChoice {
    PerNode,
    LegacyShared,
    RefuseNoSender,
}

pub fn key_choice(claimed_node: Option<&str>, node_key_present: bool) -> KeyChoice {
    match (claimed_node, node_key_present) {
        (None, _) => KeyChoice::RefuseNoSender,
        (Some(_), true) => KeyChoice::PerNode,
        (Some(_), false) => KeyChoice::LegacyShared,
    }
}

/// "agent@NODE-004" / "agent:hermes@NODE-001" -> the node id. The part before '@' is who inside the node; the part
/// after is the node. An envelope that names no node cannot be attributed and is refused rather than defaulted.
pub fn sender_node(from: &str) -> Option<String> {
    if !from.contains('@') {
        return None; // "agent" alone names no node; the shape is 'agent@NODE-ID'
    }
    let node = from.rsplit('@').next().unwrap_or("").trim();
    if node.is_empty() || !node.chars().all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_') {
        return None;
    }
    Some(node.to_string())
}

fn node_secret_env_name(node: &str) -> String {
    let mut s = String::from("TRM_FED_SECRET_");
    for c in node.chars() {
        s.push(if c.is_ascii_alphanumeric() { c.to_ascii_uppercase() } else { '_' });
    }
    s
}

/// The key registered FOR a node, if any. Env first (so a node can be migrated without touching a file), then
/// `config/federation_keys.json` as `{"NODE-004": "<secret>"}`. Absent means "not migrated", never "trust everything".
pub fn node_secret(node: &str) -> Option<String> {
    if let Ok(v) = std::env::var(node_secret_env_name(node)) {
        let t = v.trim();
        if !t.is_empty() {
            return Some(t.to_string());
        }
    }
    let path = concat!(env!("CARGO_MANIFEST_DIR"), "/config/federation_keys.json");
    let bytes = std::fs::read(path).ok()?;
    let v: Value = serde_json::from_slice(&bytes).ok()?;
    v.get(node).and_then(|x| x.as_str()).map(|x| x.trim().to_string()).filter(|x| !x.is_empty())
}

/// Verify an envelope under the key its CLAIMED node is registered with, falling back to the shared secret only for
/// nodes that have not been migrated. Returns the class that actually verified, so callers can label the row instead
/// of implying attribution the cryptography did not provide.
pub fn verify_envelope(env: &Value, now: u64) -> Result<(Checked, String), (u16, String)> {
    let from = env.get("from").and_then(|x| x.as_str()).unwrap_or("");
    let claimed = sender_node(from);
    let per_node = claimed.as_deref().and_then(node_secret);
    match key_choice(claimed.as_deref(), per_node.is_some()) {
        KeyChoice::RefuseNoSender => Err((400, "envelope names no sender node (from must be 'agent@NODE-ID')".into())),
        KeyChoice::PerNode => {
            let node = claimed.unwrap_or_default();
            let key = per_node.unwrap_or_default();
            match check_envelope(env, &key, now) {
                Ok(c) => Ok((c, format!("per_node:{node}"))),
                Err((code, why)) => Err((
                    code,
                    format!("{why}; a per-node key is registered for {node}, so a shared-secret signature is not accepted for it"),
                )),
            }
        }
        KeyChoice::LegacyShared => {
            let shared = crate::fabric_crypto::federation_secret()
                .map_err(|e| (503u16, format!("NO_SECRET: {e}")))?;
            check_envelope(env, &shared, now).map(|c| (c, "legacy_shared".to_string()))
        }
    }
}

pub fn inbound(env: &Value) -> (Value, u16) {
    let secret = match crate::fabric_crypto::federation_secret() {
        Ok(s) => s,
        Err(e) => return (json!({"status": "NO_SECRET", "detail": e}), 503),
    };
    let now = now_unix();
    let (checked, sig_class) = match verify_envelope(env, now) {
        Ok((c, class)) => (c, class),
        Err((code, why)) => {
            journal_append(json!({
                "kind": "inbound_refused", "at": now, "code": code, "why": why,
                "from": env.get("from").cloned().unwrap_or(Value::Null),
                "declared_path": env.get("path").cloned().unwrap_or(Value::Null),
            }));
            // A refusal is an answer, so this node signs it like one. Unsigned, a refusal is indistinguishable from a
            // substituted reply, and the sender can only say REPLY_UNVERIFIED - measured 2026-12-08: a signed POST to
            // /k3/status was correctly refused here (400, naming the write allowlist) and still arrived at the sender
            // as unverified, because the refusal itself carried no signature.
            let rid = env.get("id").and_then(|x| x.as_str()).unwrap_or("").to_string();
            let refusal = json!({"status": "REFUSED", "id": rid, "code": code, "why": why});
            return (sign_reply(&secret, &rid, code, refusal), code);
        }
    };
    let path = checked.path.clone();
    let id = env.get("id").and_then(|x| x.as_str()).unwrap_or("").to_string();
    let from = env.get("from").and_then(|x| x.as_str()).unwrap_or("").to_string();
    if !remember_envelope(&id) {
        return (json!({"status": "REFUSED", "code": 409, "why": "envelope id already executed here (replay)"}), 409);
    }

    // Execute the signed instruction locally, through the same front door every other caller uses. The method came out
    // of the signed canonical string, not off the request line, and the write allowlist has already been enforced.
    let t0 = Instant::now();
    let extra: Vec<(&str, &str)> = if checked.method == "POST" {
        vec![("Content-Type", "application/json")]
    } else {
        vec![]
    };
    // A report speaks for the signer, never for a name it typed. Without this, the write allowlist would let any peer
    // close any node's work by writing that node's id into `by` - the signature proves who sent the envelope, and that
    // is the only identity the ledger may hear.
    let mut exec_body = checked.body.clone();
    if checked.method == "POST" && path == "/council/work/report" {
        if let Ok(mut v) = serde_json::from_str::<Value>(&exec_body) {
            let sender = from.rsplit('@').next().unwrap_or("").to_string();
            if let Some(m) = v.as_object_mut() {
                m.insert("by".into(), json!(sender));
            }
            exec_body = v.to_string();
        }
    }
    let (code, body) = match request_once("127.0.0.1", &checked.method, &path, &token(), &exec_body, &extra) {
        Ok(x) => x,
        Err(e) => (0u16, json!({"error": e}).to_string()),
    };
    let latency_us = t0.elapsed().as_micros() as u64;
    let parsed: Value = serde_json::from_str(&body).unwrap_or_else(|_| json!({"raw": body.chars().take(300).collect::<String>()}));
    journal_append(json!({
        "kind": "inbound_executed", "at": now, "id": id, "from": from, "path": path,
        "method": checked.method, "status_code": code, "latency_us": latency_us, "executed_here": true,
        "sig_class": sig_class,
    }));

    // A signed write may carry `work_id` + `report_to`. When it does, this node just did someone's work and must say so
    // to the node that filed it - with what it measured, not with what the dispatcher hoped. On its own thread, so the
    // peer's answer never waits on a callback. A report carries `id`, not `work_id`, so this cannot recurse.
    if checked.method == "POST" && code == 200 {
        if let Ok(v) = serde_json::from_str::<Value>(&exec_body) {
            if let (Some(wid), Some(to)) = (
                v.get("work_id").and_then(|x| x.as_u64()),
                v.get("report_to").and_then(|x| x.as_str()),
            ) {
                let ev = json!({
                    "route": path, "status_code": code, "latency_us": latency_us,
                    "reply": parsed.clone(), "reported_by_node": self_id(),
                    "basis": "measured on the node that executed the work, from the route's own answer",
                });
                let to = to.to_string();
                let me = self_id();
                std::thread::spawn(move || {
                    let (v, _c) = report_back(&to, wid, ev, &format!("agent@{me}"));
                    journal_append(json!({
                        "kind": "report_back", "at": now_unix(), "to": to, "work_id": wid,
                        "status": v.get("status").cloned().unwrap_or(Value::Null),
                        "transport_code": v.get("status_code").cloned().unwrap_or(Value::Null),
                    }));
                });
            }
        }
    }

    let reply = json!({
        "status": if code == 200 { "ANSWERED" } else { "EXECUTED_NON_200" },
        "id": id.clone(),
        "path": path,
        "method": checked.method,
        "executed_here": true,
        "status_code": code,
        "latency_us": latency_us,
        // Which key this envelope verified under, named rather than implied: `per_node:NODE-004` is attribution,
        // `legacy_shared` means the sender is authenticated as "some holder of the shared secret" and nothing more.
        "sig_class": sig_class.clone(),
        "body": parsed,
        "basis": "signature verified against the federation secret, deadline enforced, id single-use; the path ran \
                  on this node with the method and payload that were signed, and the whole reply is signed, so a \
                  sender can recompute the tag over the content it received and tell a real reply from an edited one",
    });
    let signed = sign_reply(&secret, &id, code, reply);
    (signed, 200)
}

/// Build a signed v2 envelope without sending it. This exists because a signature is a claim about a request, and a
/// caller may need to make that claim where it will be delivered out of band - and because a test must be able to
/// present a signed write to its own inbound route without asking another machine to be awake.
pub fn sign_envelope(from: &str, path: &str, method: &str, payload: &str) -> Result<Value, String> {
    let secret = crate::fabric_crypto::federation_secret()?;
    let method = method.to_uppercase();
    if method != "GET" && method != "POST" {
        return Err(format!("method {method:?} is not GET or POST"));
    }
    let id = new_envelope_id();
    let deadline = now_unix() + 60;
    let tag = body_tag(&secret, payload);
    let sig = envelope_signature_v2(&secret, &id, from, path, deadline, &method, &tag);
    Ok(json!({
        "v": 2, "id": id, "from": from, "path": path, "deadline_unix": deadline,
        "method": method, "body": payload, "body_tag": tag, "sig": sig,
    }))
}

/// Close the loop: the node that executed the work reports it to the node that filed it, with the evidence it measured
/// itself. This is the only way an item becomes `EXECUTED` - the dispatcher records what the peer answered and stops
/// there, because a ledger that a dispatcher can close is a ledger that lies.
pub fn report_back(target: &str, work_id: u64, evidence: Value, from: &str) -> (Value, u16) {
    let body = json!({
        "id": work_id,
        "executed": true,
        "by": self_id(),
        "evidence": evidence,
    })
    .to_string();
    send_v2(target, "/council/work/report", "POST", &body, from)
}

/// `POST /fabric/send` - sign an envelope, POST it to a peer's /fabric/inbound, verify the peer's reply signature.
/// A read delegates to v2 with a GET, so there is one transport and one canonical string rather than two.
pub fn send(node: &str, path: &str, from: &str) -> (Value, u16) {
    send_v2(node, path, "GET", "", from)
}

/// The v2 transport: method and payload are inside the signature, so the peer executes exactly what was signed.
///
/// The status this returns is the peer's answer, not this node's hope. Measured failure this replaces: the v1 sender
/// returned `(json, 200)` for every outcome, so a peer refusing with `400 REFUSED` arrived as `HTTP 200` and read as
/// success in any report that quoted only the code. Here a signed refusal keeps the peer's code and is named
/// `REFUSED_VERIFIED`; an unsigned or substituted reply is `REPLY_UNVERIFIED` with `502`, because a reply this node
/// cannot authenticate is not an answer from the peer at all.
pub fn send_v2(node: &str, path: &str, method: &str, payload: &str, from: &str) -> (Value, u16) {
    let secret = match crate::fabric_crypto::federation_secret() {
        Ok(s) => s,
        Err(e) => return (json!({"status": "NO_SECRET", "detail": e, "fails_closed": true}), 503),
    };
    let peer = match peers().into_iter().find(|p| p.id.eq_ignore_ascii_case(node) || p.name.eq_ignore_ascii_case(node)) {
        Some(p) => p,
        None => return (json!({"status": "UNKNOWN_NODE", "requested": node}), 404),
    };
    let method = method.to_uppercase();
    if method != "GET" && method != "POST" {
        return (json!({"status": "BAD_METHOD", "method": method, "why": "only GET and POST are signed for"}), 400);
    }
    let id = new_envelope_id();
    let deadline = now_unix() + 60;
    let tag = body_tag(&secret, payload);
    let sig = envelope_signature_v2(&secret, &id, from, path, deadline, &method, &tag);
    let env = json!({
        "v": 2, "id": id, "from": from, "path": path, "deadline_unix": deadline,
        "method": method, "body": payload, "body_tag": tag, "sig": sig,
    });
    let out = env.to_string();

    let t0 = Instant::now();
    let (code, resp_body) = match request_once(&peer.ip, "POST", "/fabric/inbound", &token(), &out, &[("X-TRM-Signature", &sig)]) {
        Ok(x) => x,
        Err(e) => {
            journal_append(json!({"kind": "outbound_failed", "at": now_unix(), "to": peer.id, "path": path, "error": e}));
            return (json!({"status": "UNREACHABLE", "node": peer.id, "error": e, "method": method}), 502);
        }
    };
    let latency_us = t0.elapsed().as_micros() as u64;
    let resp: Value = serde_json::from_str(&resp_body).unwrap_or_else(|_| json!({"raw": resp_body}));
    let resp_id = resp.get("id").and_then(|i| i.as_str()).unwrap_or("");
    // The reply must be signed over the content this node actually received; a swapped body fails the recomputed tag.
    let verified = resp_id == id && reply_verifies(&secret, &id, code, &resp);
    let class = if !verified {
        "REPLY_UNVERIFIED"
    } else if code == 200 && method == "POST" {
        "EXECUTED_VERIFIED"
    } else if code == 200 {
        "ANSWERED_VERIFIED"
    } else {
        "REFUSED_VERIFIED"
    };
    journal_append(json!({
        "kind": "outbound", "at": now_unix(), "id": env["id"], "from": from, "to": peer.id, "path": path,
        "method": method, "status_code": code, "latency_us": latency_us, "reply_verified": verified,
        "class": class,
    }));
    let http = match class {
        "REPLY_UNVERIFIED" => 502u16,
        "REFUSED_VERIFIED" => code,
        _ => 200,
    };
    (
        json!({
            "status": class,
            "node": peer.id,
            "id": env["id"],
            "method": method,
            "status_code": code,
            "latency_us": latency_us,
            "reply_signature_verified": verified,
            "executed_here": false,
            "envelope": env,
            "reply": resp,
            "basis": "envelope signed with the federation secret over (id, from, path, deadline, method, payload tag) \
                      and executed by the peer on itself; the reply is accepted only with a matching signature over \
                      (id, status_code, payload) - a refused request keeps the peer's code, and an unsigned or \
                      substituted reply is REPLY_UNVERIFIED rather than trusted",
        }),
        http,
    )
}

/// Distinct participants in the journal, with counts. The platform should be able to name who works through it.
pub fn participants() -> Vec<Value> {
    let text = std::fs::read_to_string(journal_path()).unwrap_or_default();
    let mut counts: std::collections::BTreeMap<String, u64> = std::collections::BTreeMap::new();
    for line in text.lines() {
        if let Ok(v) = serde_json::from_str::<Value>(line) {
            if let Some(f) = v.get("from").and_then(|x| x.as_str()) {
                *counts.entry(f.to_string()).or_insert(0) += 1;
            }
        }
    }
    counts.into_iter().map(|(k, n)| json!({"participant": k, "events": n})).collect()
}

/// `GET /fabric/journal` - the last N fabric rows, so the platform can report what crossed its boundary.
pub fn journal(limit: usize) -> Value {
    let text = std::fs::read_to_string(journal_path()).unwrap_or_default();
    let rows: Vec<Value> = text
        .lines()
        .rev()
        .take(limit.clamp(1, 500))
        .filter_map(|l| serde_json::from_str::<Value>(l).ok())
        .collect();
    let mut out = rows;
    out.reverse();
    json!({
        "count": out.len(),
        "rows": out,
        "total_in_file": text.lines().count(),
        "basis": "append-only data/fabric_journal.jsonl; one row per outbound dispatch, inbound execution and refusal",
    })
}


// ============================================================================================
// Capability routing: name the capability, not the node.
// ============================================================================================
//
// Every row below was measured on 2026-12-07 with a real request to that node, and the payload shape is recorded in
// `basis` so a later reader can re-check the claim instead of trusting the table. A capability answers only when a
// candidate returns 200 AND is not a catch-all: NODE-002 answers `{"status":"ok"}` to unknown paths, so a status code
// alone would let a capability appear satisfied by a node that does not have it.

pub struct Candidate {
    pub node: &'static str,
    /// `{param}` placeholders are filled from the request args.
    pub path: &'static str,
}

pub struct Capability {
    pub name: &'static str,
    pub required: &'static [&'static str],
    pub optional: &'static [&'static str],
    pub candidates: &'static [Candidate],
    pub basis: &'static str,
}

pub const CAPABILITIES: &[Capability] = &[
    Capability {
        name: "k3.retrieve",
        required: &["q"],
        optional: &["k"],
        candidates: &[Candidate { node: "NODE-004", path: "/k3/retrieve?q={q}&k={k}" }],
        basis: "NODE-004 serves /k3/retrieve over 207,364 documents at dim 768 (measured: 51,867 us when dispatched \
                from here, 236-392 ms direct). No other node serves this path: /k3/retrieve is 404 on NODE-001.",
    },
    Capability {
        name: "k3.status",
        required: &[],
        optional: &[],
        candidates: &[Candidate { node: "NODE-004", path: "/k3/status" }],
        basis: "measured 200 with keys engine,fabric,ipc,kernel,route on NODE-004; NODE-001 has no /k3/status.",
    },
    Capability {
        name: "rails.current",
        required: &[],
        optional: &[],
        candidates: &[
            Candidate { node: "NODE-001", path: "/system/voltage" },
            Candidate { node: "NODE-004", path: "/system/voltage" },
        ],
        basis: "HOST-LOCAL: each node reports its own rails (phi_v, gate, measured, formula), so the answering node is \
                the measurement. ERRATA 2026-12-07: this row used to name NODE-001 only; the scorecard measured \
                NODE-004 answering /system/voltage too (28,013 us), and a rails reading from another machine is not \
                this machine's temperature. When HWiNFO is not running the body says measured:false - the capability \
                answers, the rails are null, and that is reported rather than smoothed over.",
    },
    Capability {
        name: "tiers.admission",
        required: &[],
        optional: &[],
        candidates: &[
            Candidate { node: "NODE-001", path: "/tiers/admission" },
            Candidate { node: "NODE-004", path: "/tiers/admission" },
        ],
        basis: "each node admits against ITS OWN host: NODE-001 reports ram_basis/admitted_ram_only from measured \
                Get-CimInstance total, NODE-004 reports free_mb/commit_basis for its models. The answering node is \
                named in every reply, because the payload is about that host and nothing else.",
    },
    Capability {
        name: "ddr.stats",
        required: &[],
        optional: &[],
        candidates: &[
            Candidate { node: "NODE-001", path: "/ddr/stats" },
            Candidate { node: "NODE-002", path: "/ddr/stats" },
            Candidate { node: "NODE-004", path: "/ddr/stats" },
        ],
        basis: "HOST-LOCAL antibody store: NODE-001 reports 7 antibodies with ddr_code_gate_enforcing, NODE-002 1801 \
                with prevented_corruptions 279, NODE-004 its own ddr_antibody_count fields - three different stores, \
                not one. ERRATA 2026-12-07: this row used to say NODE-001 does not serve /ddr/stats; the scorecard \
                measured it answering in 1,736 us. The answering node is named so a count is never read as another \
                host's.",
    },
    Capability {
        name: "council.status",
        required: &[],
        optional: &[],
        candidates: &[
            Candidate { node: "NODE-001", path: "/council/status" },
            Candidate { node: "NODE-002", path: "/council/status" },
            // Added 2026-12-07 after the scorecard measured NODE-004 answering it: each node reports its own council,
            // so the count is that node's, and the answering node is named in the reply.
            Candidate { node: "NODE-004", path: "/council/status" },
        ],
        basis: "both answer with real proposals (NODE-002 measured active_proposals with weighted scores). NODE-001 \
                is preferred because its ledger is the one this process writes.",
    },
    Capability {
        name: "node.health",
        required: &[],
        optional: &[],
        candidates: &[
            Candidate { node: "NODE-001", path: "/health" },
            Candidate { node: "NODE-002", path: "/health" },
            Candidate { node: "NODE-003", path: "/health" },
            Candidate { node: "NODE-004", path: "/health" },
        ],
        basis: "LIVENESS ONLY, on any node: /health proves a listener answers and names its kernel, nothing more. \
                Renamed from bridge.health 2026-12-07 because the scorecard measured all four nodes answering it - a \
                capability every node satisfies is a liveness check, not a capability, and calling it one inflated \
                the table.",
    },
    Capability {
        name: "fabric.status",
        required: &[],
        optional: &[],
        candidates: &[
            Candidate { node: "NODE-001", path: "/fabric/status" },
            Candidate { node: "NODE-004", path: "/fabric/status" },
        ],
        basis: "the fabric view itself, one per node that runs the fabric surface (NODE-001 and NODE-004 as of the \
                2026-12-07 port; the scorecard measured both answering). Each view lists that node's own peers.",
    },
];

fn encode_component(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for b in s.bytes() {
        match b {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'_' | b'.' | b'~' => out.push(b as char),
            b' ' => out.push_str("%20"),
            _ => out.push_str(&format!("%{b:02X}")),
        }
    }
    out
}

pub fn capabilities_json() -> Value {
    json!({
        "count": CAPABILITIES.len(),
        "capabilities": CAPABILITIES.iter().map(|c| json!({
            "capability": c.name,
            "required": c.required,
            "optional": c.optional,
            "candidates": c.candidates.iter().map(|k| json!({"node": k.node, "path": k.path})).collect::<Vec<_>>(),
            "basis": c.basis,
        })).collect::<Vec<_>>(),
        "basis": "each row cites a measurement taken on 2026-12-07 against that node. A capability is satisfied only \
                  by a 200 that is not a catch-all; candidates are tried in order and a node that merely returns \
                  {\"status\":\"ok\"} does not satisfy anything",
    })
}

/// `POST /fabric/route {"capability":"k3.retrieve","args":{"q":"...","k":2}}`
pub fn route(cap_name: &str, args: &Value) -> (Value, u16) {
    route_as(cap_name, args, "unspecified")
}

/// Same router, but the journal row records WHO asked. Without it a routed row says a capability ran and not who ran it.
pub fn route_as(cap_name: &str, args: &Value, from: &str) -> (Value, u16) {
    let Some(cap) = CAPABILITIES.iter().find(|c| c.name.eq_ignore_ascii_case(cap_name)) else {
        return (
            json!({
                "status": "UNKNOWN_CAPABILITY",
                "requested": cap_name,
                "known": CAPABILITIES.iter().map(|c| c.name).collect::<Vec<_>>(),
            }),
            404,
        );
    };
    for req in cap.required {
        let present = args.get(*req).map(|v| !v.is_null() && v.as_str().map(|s| !s.is_empty()).unwrap_or(true)).unwrap_or(false);
        if !present {
            return (json!({"status": "MISSING_ARG", "capability": cap.name, "required": cap.required}), 400);
        }
    }
    let mut attempts: Vec<Value> = Vec::new();
    let token = token();
    for cand in cap.candidates {
        let mut path = cand.path.to_string();
        for key in cap.required.iter().chain(cap.optional.iter()) {
            if let Some(v) = args.get(*key) {
                let s = v.as_str().map(|x| x.to_string()).unwrap_or_else(|| v.to_string());
                path = path.replace(&format!("{{{key}}}"), &encode_component(&s));
            }
        }
        // An unfilled optional placeholder gets a default rather than a literal "{k}" in the URL.
        path = path.replace("{k}", "3").replace("{q}", "");
        let Some(peer) = peers().into_iter().find(|p| p.id.eq_ignore_ascii_case(cand.node)) else {
            attempts.push(json!({"node": cand.node, "verdict": "NOT_CONFIGURED", "path": path}));
            continue;
        };
        let t0 = Instant::now();
        match request_once(&peer.ip, "GET", &path, &token, "", &[]) {
            Ok((code, body)) => {
                let catch_all = is_catch_all(&body);
                let verdict = if catch_all { "CATCH_ALL" } else if code == 200 { "ANSWERED" } else { "REFUSED" };
                let latency = t0.elapsed().as_micros() as u64;
                let attempt = json!({"node": peer.id, "path": path, "status_code": code, "verdict": verdict, "latency_us": latency});
                attempts.push(attempt);
                if verdict == "ANSWERED" {
                    let parsed: Value = serde_json::from_str(&body)
                        .unwrap_or_else(|_| json!({"raw": body.chars().take(300).collect::<String>()}));
                    journal_append(json!({
                        "kind": "routed", "at": now_unix(), "capability": cap.name, "answered_by": peer.id,
                        "path": path, "latency_us": latency, "from": from,
                    }));
                    return (
                        json!({
                            "status": "ROUTED",
                            "capability": cap.name,
                            "answered_by": peer.id,
                            "path": path,
                            "latency_us": latency,
                            "body": parsed,
                            "attempts": attempts,
                            "basis": "the first candidate that answered with a 200 that is not a catch-all. The body \
                                      is the node's own; the latency is this process's measurement of that call",
                        }),
                        200,
                    );
                }
            }
            Err(e) => attempts.push(json!({"node": peer.id, "path": path, "verdict": "UNREACHABLE", "error": e})),
        }
    }
    journal_append(json!({"kind": "routed_failed", "at": now_unix(), "capability": cap.name, "attempts": attempts, "from": from}));
    (
        json!({
            "status": "NO_CANDIDATE_ANSWERED",
            "capability": cap.name,
            "attempts": attempts,
            "why": "every configured candidate either failed to answer, answered non-200, or returned a catch-all \
                    {\"status\":\"ok\"} - which is not an answer",
        }),
        503,
    )
}


// ============================================================================================
// Scorecard: the table measured, not declared.
// ============================================================================================
//
// `/fabric/capabilities` says which node SHOULD answer a capability. This asks every node the question and reports
// what actually came back - ANSWERED, CATCH_ALL, NOT_SERVED or UNREACHABLE - with the measured latency. It is the
// difference between a plan and an inventory, applied to the fabric's own claims, including this node's.

static SCORECARD_CACHE: Mutex<Option<(Instant, Value)>> = Mutex::new(None);
const SCORECARD_TTL: Duration = Duration::from_secs(30);

/// Fill a capability's probe path with defaults so the check itself is repeatable and cheap.
pub fn probe_path(cap: &Capability) -> String {
    let mut path = cap.candidates.first().map(|c| c.path).unwrap_or("/").to_string();
    path = path.replace("{q}", "fabric").replace("{k}", "1");
    path
}

fn classify(code: u16, body: &str) -> &'static str {
    if is_catch_all(body) {
        "CATCH_ALL"
    } else if code == 200 {
        "ANSWERED"
    } else if matches!(code, 404 | 405 | 501) {
        "NOT_SERVED"
    } else {
        "REFUSED"
    }
}

/// This node's own id, from the peer config. One definition, because a node that names itself twice will eventually
/// name itself two different things.
pub fn self_id() -> String {
    let path = format!("{}/config/federation_peers.json", env!("CARGO_MANIFEST_DIR"));
    std::fs::read_to_string(path)
        .ok()
        .and_then(|t| serde_json::from_str::<Value>(&t).ok())
        .and_then(|v| v.get("self").and_then(|s| s.as_str()).map(|s| s.to_string()))
        .unwrap_or_else(|| "NODE-001".to_string())
}

fn compute_scorecard() -> Value {
    let me = self_id();
    let peers = peers();
    let token = token();
    let mut rows: Vec<Value> = Vec::new();
    let mut tally = json!({"ANSWERED": 0, "CATCH_ALL": 0, "NOT_SERVED": 0, "REFUSED": 0, "UNREACHABLE": 0});

    for cap in CAPABILITIES {
        let path = probe_path(cap);
        let mut measured: Vec<Value> = Vec::new();
        // Ask EVERY configured node the same question, not only the declared candidates: a node that can answer a
        // capability it was not credited with is exactly what a static table cannot tell you.
        for peer in &peers {
            let host = if peer.id.eq_ignore_ascii_case(&me) { "127.0.0.1".to_string() } else { peer.ip.clone() };
            let t0 = Instant::now();
            let (verdict, code) = match request_once_timeout(&host, "GET", &path, &token, "", &[], Duration::from_secs(20)) {
                Ok((c, body)) => (classify(c, &body).to_string(), json!(c)),
                Err(_) => ("UNREACHABLE".to_string(), Value::Null),
            };
            let latency = t0.elapsed().as_micros() as u64;
            if let Some(n) = tally.get_mut(&verdict).and_then(|v| v.as_u64()) {
                tally[&verdict] = json!(n + 1);
            }
            measured.push(json!({
                "node": peer.id,
                "declared": cap.candidates.iter().any(|c| c.node.eq_ignore_ascii_case(&peer.id)),
                "verdict": verdict,
                "status_code": code,
                "latency_us": latency,
            }));
        }
        let answered_by: Vec<&str> = measured
            .iter()
            .filter(|m| m["verdict"] == json!("ANSWERED"))
            .filter_map(|m| m["node"].as_str())
            .collect();
        let declared_ok = cap
            .candidates
            .iter()
            .all(|c| answered_by.iter().any(|a| a.eq_ignore_ascii_case(c.node)));
        rows.push(json!({
            "capability": cap.name,
            "path": path,
            "declared_candidates": cap.candidates.iter().map(|c| c.node).collect::<Vec<_>>(),
            "measured": measured,
            "answered_by": answered_by,
            "declared_candidates_all_answered": declared_ok,
        }));
    }

    let checks: u64 = tally.as_object().map(|o| o.values().filter_map(|v| v.as_u64()).sum()).unwrap_or(0);
    json!({
        "rows": rows,
        "checks": checks,
        "tally": tally,
        "nodes_asked": peers.iter().map(|p| p.id.clone()).collect::<Vec<_>>(),
        "disagreements": rows.iter().filter(|r| r["declared_candidates_all_answered"] == json!(false)).count(),
        // Rows where a node answered but the table did not credit it: the table was incomplete, which is the failure
        // mode a static capability list has and this endpoint exists to expose.
        "broader_than_declared": rows
            .iter()
            .filter(|r| r["measured"].as_array().map(|m| m.iter().any(|x| x["verdict"] == json!("ANSWERED") && x["declared"] == json!(false))).unwrap_or(false))
            .map(|r| r["capability"].clone())
            .collect::<Vec<_>>(),
        "basis": "every configured node is asked every capability path with default args, once, and classified by body \
                  shape with the measured latency. A capability is not 'available' because this table says so; it is \
                  available on the nodes whose row reads ANSWERED right now",
        "checked_at": now_unix(),
    })
}

/// The scorecard as last measured, without measuring again. The self-filing loop uses this: a finding must not cost
/// cross-node calls, and an unmeasured fabric must not produce invented findings.
pub fn scorecard_cached() -> Option<Value> {
    let guard = match SCORECARD_CACHE.lock() {
        Ok(g) => g,
        Err(p) => p.into_inner(),
    };
    match guard.as_ref() {
        Some((at, v)) if at.elapsed() < SCORECARD_TTL => Some(v.clone()),
        _ => None,
    }
}

/// `GET /fabric/scorecard` - the fabric measuring its own table. Cached 30 s: it is (capabilities x nodes) requests.
pub fn scorecard() -> Value {
    let mut guard = match SCORECARD_CACHE.lock() {
        Ok(g) => g,
        Err(p) => p.into_inner(),
    };
    if let Some((at, v)) = guard.as_ref() {
        if at.elapsed() < SCORECARD_TTL {
            return v.clone();
        }
    }
    let v = compute_scorecard();
    *guard = Some((Instant::now(), v.clone()));
    v
}



// ============================================================================================
// Primitive for the federation-wide autonomy view
// ============================================================================================
//
// The view itself is composed in `self_filing`, which owns this node's own status: a node cannot ask ITSELF over HTTP
// from inside its own request handler (measured 2026-12-07 - the nested call never connects, exactly like the earlier
// self-dispatch defect), so the local entry is read in-process and only the peers go over the wire.

/// Every other configured node, as (id, ip). Never includes this node: a node asking itself is the bug above.
pub fn other_nodes() -> Vec<(String, String)> {
    let me = self_id();
    peers()
        .into_iter()
        .filter(|p| !p.id.eq_ignore_ascii_case(&me))
        .map(|p| (p.id, p.ip))
        .collect()
}

/// One read-only GET against a peer, with an explicit budget. Used by the autonomy view and the ledger union.
pub fn peer_get(ip: &str, path: &str, secs: u64) -> Result<(u16, String), String> {
    probe_with_timeout(ip, path, secs)
}

/// True when a body is the constant a catch-all node returns to every path, so its "answer" carries no information.
pub fn looks_like_catch_all(body: &str) -> bool {
    is_catch_all(body)
}

// ============================================================================================
// Drift watch: the scorecard re-measured on a clock, and the DIFFERENCE reported.
// ============================================================================================
//
// A scorecard that only runs when a human asks is a diagnostic, not a monitor. This thread re-measures every
// TRM_FABRIC_WATCH_SECS (default 300) and records what CHANGED - a capability that stopped being answered, a node that
// went silent, a row that became broader than its declaration. Unchanged runs are still recorded (so "nothing changed"
// is evidence, not silence) but produce no drift events.

const DRIFT_HISTORY_REL: &str = "/../../data/fabric_scorecard_history.jsonl";
const DRIFT_KEEP: usize = 200;

#[derive(Clone)]
struct WatchState {
    interval_secs: u64,
    runs: u64,
    last_run: u64,
    last: Value,
    changes: Vec<Value>,
}

static WATCH: Mutex<Option<WatchState>> = Mutex::new(None);
static WATCH_STARTED: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);

fn answered_by_map(sc: &Value) -> std::collections::BTreeMap<String, std::collections::BTreeSet<String>> {
    let mut m = std::collections::BTreeMap::new();
    if let Some(rows) = sc.get("rows").and_then(|r| r.as_array()) {
        for row in rows {
            let cap = row.get("capability").and_then(|c| c.as_str()).unwrap_or("").to_string();
            let set = m.entry(cap).or_insert_with(std::collections::BTreeSet::new);
            if let Some(measured) = row.get("measured").and_then(|m| m.as_array()) {
                for x in measured {
                    if x.get("verdict").and_then(|v| v.as_str()) == Some("ANSWERED") {
                        if let Some(n) = x.get("node").and_then(|n| n.as_str()) {
                            set.insert(n.to_string());
                        }
                    }
                }
            }
        }
    }
    m
}

fn unreachable_counts(sc: &Value) -> std::collections::BTreeMap<String, u64> {
    let mut m: std::collections::BTreeMap<String, u64> = std::collections::BTreeMap::new();
    if let Some(rows) = sc.get("rows").and_then(|r| r.as_array()) {
        for row in rows {
            if let Some(measured) = row.get("measured").and_then(|m| m.as_array()) {
                for x in measured {
                    if x.get("verdict").and_then(|v| v.as_str()) == Some("UNREACHABLE") {
                        if let Some(n) = x.get("node").and_then(|n| n.as_str()) {
                            *m.entry(n.to_string()).or_insert(0) += 1;
                        }
                    }
                }
            }
        }
    }
    m
}

/// Pure difference between two scorecards. Every event names the capability and the node it concerns, so a drift report
/// reads as "NODE-004 stopped answering k3.retrieve", not "something changed".
pub fn diff_scorecards(prev: &Value, cur: &Value) -> Vec<Value> {
    let mut events = Vec::new();
    let (pa, ca) = (answered_by_map(prev), answered_by_map(cur));
    for (cap, now) in &ca {
        let before = pa.get(cap).cloned().unwrap_or_default();
        for node in before.difference(now) {
            events.push(json!({"kind": "answer_lost", "capability": cap, "node": node}));
        }
        for node in now.difference(&before) {
            events.push(json!({"kind": "answer_gained", "capability": cap, "node": node}));
        }
    }
    for cap in pa.keys() {
        if !ca.contains_key(cap) {
            events.push(json!({"kind": "capability_removed", "capability": cap}));
        }
    }
    let (pu, cu) = (unreachable_counts(prev), unreachable_counts(cur));
    for (node, n) in &cu {
        let before = pu.get(node).copied().unwrap_or(0);
        if *n > before {
            events.push(json!({"kind": "node_degraded", "node": node, "unreachable_checks": n, "was": before}));
        }
    }
    let cur_broader: Vec<String> = cur
        .get("broader_than_declared")
        .and_then(|v| v.as_array())
        .map(|a| a.iter().filter_map(|x| x.as_str().map(|s| s.to_string())).collect())
        .unwrap_or_default();
    let prev_broader: Vec<String> = prev
        .get("broader_than_declared")
        .and_then(|v| v.as_array())
        .map(|a| a.iter().filter_map(|x| x.as_str().map(|s| s.to_string())).collect())
        .unwrap_or_default();
    for cap in cur_broader.iter().filter(|c| !prev_broader.contains(c)) {
        events.push(json!({"kind": "broader_than_declared", "capability": cap}));
    }
    let d_prev = prev.get("disagreements").and_then(|d| d.as_u64()).unwrap_or(0);
    let d_cur = cur.get("disagreements").and_then(|d| d.as_u64()).unwrap_or(0);
    if d_cur > d_prev {
        events.push(json!({"kind": "disagreements_rose", "was": d_prev, "now": d_cur}));
    }
    events
}

fn summary_of(sc: &Value) -> Value {
    json!({
        "checks": sc.get("checks"),
        "tally": sc.get("tally"),
        "broader_than_declared": sc.get("broader_than_declared"),
        "disagreements": sc.get("disagreements"),
    })
}

fn drift_record(run: u64, sc: &Value, changes: &[Value]) {
    let row = json!({"at": now_unix(), "run": run, "summary": summary_of(sc), "changes": changes});
    let path = format!("{}{DRIFT_HISTORY_REL}", env!("CARGO_MANIFEST_DIR"));
    let _ = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(path)
        .and_then(|mut f| f.write_all(format!("{row}\n").as_bytes()));
}

fn watch_once(interval_secs: u64) {
    let cur = compute_scorecard();
    let (runs, changes) = {
        let mut guard = match WATCH.lock() {
            Ok(g) => g,
            Err(p) => p.into_inner(),
        };
        let prev = guard.as_ref().map(|w: &WatchState| w.last.clone());
        let changes = match &prev {
            Some(p) => diff_scorecards(p, &cur),
            None => Vec::new(),
        };
        let runs = guard.as_ref().map(|w| w.runs).unwrap_or(0) + 1;
        let mut kept: Vec<Value> = guard.as_ref().map(|w| w.changes.clone()).unwrap_or_default();
        kept.extend(changes.iter().cloned());
        if kept.len() > DRIFT_KEEP {
            let excess = kept.len() - DRIFT_KEEP;
            kept.drain(0..excess);
        }
        // PUBLISH BEFORE ACTING. The self-filing loop derives its motions from this state, so it has to see the run it
        // is reacting to: doing it in the other order filed nothing at the moment a real outage produced 8 events
        // (measured: findings=0 at the same timestamp as answer_lost x6).
        *guard = Some(WatchState {
            interval_secs,
            runs,
            last_run: now_unix(),
            last: cur.clone(),
            changes: kept,
        });
        (runs, changes)
    };
    drift_record(runs, &cur, &changes);
    // Refresh the federation's autonomy view too (cached 60 s) so a filing pass can see a peer's findings without asking
    // on every tick. Composed in self_filing because this node's own entry is read in process.
    let _ = crate::self_filing::federation_view();
    if !changes.is_empty() {
        // A change nobody files is a line in a file. Bounded to three passes so a burst of events files its motions
        // without letting one bad minute flood the ledger.
        for _ in 0..3 {
            let t = crate::self_filing::tick(None);
            if t.get("filed").and_then(|f| f.as_array()).map(|a| a.is_empty()).unwrap_or(true) {
                break;
            }
        }
    }
}

/// Start the watch thread once. Spawned at boot from `main`, so a node that is up is a node that is measuring.
pub fn spawn_watch(interval_secs: u64) {
    if WATCH_STARTED.swap(true, std::sync::atomic::Ordering::SeqCst) {
        return;
    }
    let interval = interval_secs.max(30);
    std::thread::spawn(move || {
        // First pass 5 s after boot - enough for the server to be accepting its own loopback calls, which the scorecard
        // uses for this node, and soon enough that a restart produces a baseline rather than an empty monitor.
        std::thread::sleep(Duration::from_secs(5));
        loop {
            watch_once(interval);
            std::thread::sleep(Duration::from_secs(interval));
        }
    });
}

/// `POST /fabric/drift/run` - measure now, on demand.
///
/// The watch runs on a clock, which makes an operator's question ("did anything change while I was looking?") and a
/// test's need ("did the loop file a motion for a real change?") both depend on waiting. This runs exactly the same
/// pass the clock runs and returns what that pass recorded.
pub fn drift_run_now() -> Value {
    let interval = match WATCH.lock() {
        Ok(g) => g.as_ref().map(|w| w.interval_secs).unwrap_or(300),
        Err(p) => p.into_inner().as_ref().map(|w| w.interval_secs).unwrap_or(300),
    };
    watch_once(interval);
    let mut out = drift();
    if let Some(o) = out.as_object_mut() {
        o.insert("measured_now".to_string(), json!(true));
        o.insert("basis".to_string(), json!("this response is the result of one explicit measurement pass, not the cache"));
    }
    out
}

/// `GET /fabric/drift` - is the fabric still the shape its table describes, and what changed since the last run?
pub fn drift() -> Value {
    let guard = match WATCH.lock() {
        Ok(g) => g,
        Err(p) => p.into_inner(),
    };
    match guard.as_ref() {
        None => json!({
            "watching": false,
            "why": "the watch thread has not run yet (it starts 20 s after boot and then every interval)",
        }),
        Some(w) => json!({
            "watching": true,
            "interval_secs": w.interval_secs,
            "runs": w.runs,
            "last_run_unix": w.last_run,
            "last": summary_of(&w.last),
            "changes_recent": w.changes.iter().rev().take(20).collect::<Vec<_>>(),
            "changes_total_kept": w.changes.len(),
            "history": "data/fabric_scorecard_history.jsonl - one row per run, including runs with no changes, so \
                        'nothing changed' is evidence rather than silence",
            "basis": "each event names the capability and the node: answer_lost, answer_gained, node_degraded, \
                      broader_than_declared, disagreements_rose",
        }),
    }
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

    #[test]
    fn a_reply_signature_covers_its_content_not_just_its_code() {
        let secret = "g369-reply-test-secret";
        let id = "b".repeat(32);
        let reply = sign_reply(secret, &id, 400, json!({"status": "REFUSED", "id": id, "code": 400, "why": "no"}));
        assert!(reply_verifies(secret, &id, 400, &reply), "a signed refusal must verify");

        let mut edited = reply.clone();
        edited["why"] = json!("yes");
        assert!(!reply_verifies(secret, &id, 400, &edited), "editing the reason must break the signature");

        let mut edited_code = reply.clone();
        edited_code["status"] = json!("EXECUTED");
        assert!(!reply_verifies(secret, &id, 400, &edited_code), "editing the status text must break it");

        assert!(!reply_verifies(secret, &id, 200, &reply), "the same body under another code is not this reply");
        assert!(!reply_verifies("a-different-secret", &id, 400, &reply), "another key must not verify");
    }

    fn signed_env(id: &str, secret: &str, path: &str, deadline: u64) -> serde_json::Value {
        json!({"v": 1, "id": id, "from": "agent:hermes@NODE-001", "path": path,
               "deadline_unix": deadline, "sig": envelope_signature(secret, id, "agent:hermes@NODE-001", path, deadline)})
    }

    #[test]
    fn an_envelope_is_accepted_only_with_the_right_secret_and_clock() {
        let secret = "x".repeat(48);
        let now = 1_000_000u64;
        let good = signed_env("abc123", &secret, "/k3/status", now + 30);
        assert_eq!(check_envelope(&good, &secret, now).unwrap().path, "/k3/status");

        // wrong secret
        let other = "y".repeat(48);
        assert_eq!(check_envelope(&good, &other, now).unwrap_err().0, 401);

        // tampered path after signing
        let mut tampered = good.clone();
        tampered["path"] = json!("/council/ledger");
        assert_eq!(check_envelope(&tampered, &secret, now).unwrap_err().0, 401);

        // expired
        let stale = signed_env("old1", &secret, "/health", now - 1);
        assert_eq!(check_envelope(&stale, &secret, now).unwrap_err().0, 408);

        // too far ahead
        let far = signed_env("far1", &secret, "/health", now + MAX_ENVELOPE_AHEAD_SECS + 1);
        assert_eq!(check_envelope(&far, &secret, now).unwrap_err().0, 400);

        // a signed envelope still cannot reach a write path
        let write = signed_env("w1", &secret, "/platform/shutdown", now + 30);
        assert_eq!(check_envelope(&write, &secret, now).unwrap_err().0, 400);

        // ---- v2: a write travels only inside a signature, and only on a path someone opened for work ----
        let id = "a".repeat(32);
        let deadline = now + 20;
        let body = r#"{"reason":"nightly"}"#;
        let tag = body_tag(&secret, body);
        let sig2 = envelope_signature_v2(&secret, &id, "agent@NODE-001", "/autonomy/tick", deadline, "POST", &tag);
        let w2 = json!({"v": 2, "id": id, "from": "agent@NODE-001", "path": "/autonomy/tick",
                        "deadline_unix": deadline, "method": "POST", "body": body, "sig": sig2});
        let ok = check_envelope(&w2, &secret, now).expect("signed write on an allowed path must verify");
        assert_eq!(ok.method, "POST");
        assert_eq!(ok.body, body, "the payload the peer executes is the payload that was signed");

        // a signed POST to a read path is still refused: signature is authenticity, not authority
        let sig3 = envelope_signature_v2(&secret, &id, "agent@NODE-001", "/k3/status", deadline, "POST",
                                         &body_tag(&secret, ""));
        let w3 = json!({"v": 2, "id": id, "from": "agent@NODE-001", "path": "/k3/status",
                        "deadline_unix": deadline, "method": "POST", "body": "", "sig": sig3});
        let (code, why) = check_envelope(&w3, &secret, now).unwrap_err();
        assert_eq!(code, 400);
        assert!(why.contains("write allowlist"), "the refusal must name the list it checked: {why}");

        // editing the payload invalidates the envelope, because the body tag is inside the canonical string
        let mut tampered_body = w2.clone();
        tampered_body["body"] = json!("{\"reason\":\"exfiltrate\"}");
        assert_eq!(check_envelope(&tampered_body, &secret, now).unwrap_err().0, 401);

        // a method the fabric does not sign for
        let mut bad_method = w2.clone();
        bad_method["method"] = json!("DELETE");
        assert_eq!(check_envelope(&bad_method, &secret, now).unwrap_err().0, 400);

        // and v1 cannot smuggle a payload or a method: it is a read by definition
        let mut v1_smuggling = good.clone();
        v1_smuggling["method"] = json!("POST");
        v1_smuggling["body"] = json!("{}");
        let ok1 = check_envelope(&v1_smuggling, &secret, now).expect("v1 still verifies as a read");
        assert_eq!(ok1.method, "GET", "a v1 envelope cannot be upgraded to a write by adding fields");
        assert!(ok1.body.is_empty());
    }

    #[test]
    fn an_envelope_id_is_single_use() {
        let id = format!("replay-{}", std::process::id());
        assert!(remember_envelope(&id), "first use is accepted");
        assert!(!remember_envelope(&id), "second use is a replay");
    }

    #[test]
    fn every_capability_row_is_well_formed() {
        for c in CAPABILITIES {
            assert!(!c.name.is_empty(), "capability without a name");
            assert!(!c.candidates.is_empty(), "{} has no candidate", c.name);
            assert!(c.basis.len() > 40, "{} has no measured basis", c.name);
            for cand in c.candidates {
                assert!(cand.node.starts_with("NODE-"), "{} names a non-node candidate {}", c.name, cand.node);
                // every placeholder in the template must be declared, or the route would send a literal "{x}"
                let mut rest = cand.path;
                while let Some(open) = rest.find('{') {
                    let close = rest[open..].find('}').map(|i| open + i).expect("unbalanced placeholder");
                    let key = &rest[open + 1..close];
                    assert!(
                        c.required.contains(&key) || c.optional.contains(&key) || key == "k" || key == "q",
                        "{} template uses undeclared placeholder {{{}}}",
                        c.name,
                        key
                    );
                    rest = &rest[close + 1..];
                }
            }
        }
    }

    #[test]
    fn routing_refuses_what_it_cannot_satisfy() {
        let (b, code) = route("no.such.capability", &json!({}));
        assert_eq!(code, 404);
        assert_eq!(b["status"], "UNKNOWN_CAPABILITY");
        let (b2, code2) = route("k3.retrieve", &json!({}));
        assert_eq!(code2, 400, "a required arg must be enforced before any network call");
        assert_eq!(b2["status"], "MISSING_ARG");
        // the missing-arg path must not have touched the network, so no journal row is asserted here
    }

    #[test]
    fn query_components_are_encoded_not_concatenated() {
        assert_eq!(encode_component("a b&c=d"), "a%20b%26c%3Dd");
        assert_eq!(encode_component("ternary"), "ternary");
        assert_eq!(encode_component("φ"), "%CF%86");
    }

    #[test]
    fn probe_paths_are_filled_with_defaults_never_placeholders() {
        for cap in CAPABILITIES {
            let p = probe_path(cap);
            assert!(!p.contains('{'), "{} probe path still has a placeholder: {}", cap.name, p);
            assert!(p.starts_with('/'), "{} probe path is not a path", cap.name);
        }
    }

    #[test]
    fn classification_is_by_body_shape() {
        assert_eq!(classify(200, r#"{"status":"ok"}"#), "CATCH_ALL");
        assert_eq!(classify(200, r#"{"phi_v":0.4}"#), "ANSWERED");
        assert_eq!(classify(404, r#"{"error":"not found"}"#), "NOT_SERVED");
        assert_eq!(classify(501, ""), "NOT_SERVED");
        assert_eq!(classify(401, r#"{"error":"unauthorized"}"#), "REFUSED");
    }

    fn sc(name: &str, node: &str, verdict: &str) -> serde_json::Value {
        json!({
            "checks": 1,
            "tally": {"ANSWERED": if verdict == "ANSWERED" {1} else {0}},
            "broader_than_declared": [],
            "disagreements": 0,
            "rows": [{"capability": name, "measured": [{"node": node, "verdict": verdict}]}],
        })
    }

    #[test]
    fn drift_names_the_capability_and_the_node() {
        let before = sc("k3.retrieve", "NODE-004", "ANSWERED");
        let after = sc("k3.retrieve", "NODE-004", "UNREACHABLE");
        let events = diff_scorecards(&before, &after);
        assert!(events.iter().any(|e| e["kind"] == json!("answer_lost")
            && e["capability"] == json!("k3.retrieve") && e["node"] == json!("NODE-004")));
        assert!(events.iter().any(|e| e["kind"] == json!("node_degraded") && e["node"] == json!("NODE-004")));

        // unchanged scorecards must produce no events, or the monitor becomes noise
        assert!(diff_scorecards(&before, &before).is_empty());
    }

    #[test]
    fn recovery_is_reported_too() {
        let down = sc("k3.retrieve", "NODE-004", "UNREACHABLE");
        let up = sc("k3.retrieve", "NODE-004", "ANSWERED");
        let events = diff_scorecards(&down, &up);
        assert!(events.iter().any(|e| e["kind"] == json!("answer_gained")));
    }
}

#[cfg(test)]
mod key_choice_tests {
    use super::*;

    #[test]
    fn a_registered_key_makes_the_shared_secret_unusable_for_that_node() {
        assert_eq!(key_choice(Some("NODE-004"), true), KeyChoice::PerNode);
    }

    #[test]
    fn an_unmigrated_node_still_works_and_says_it_is_legacy() {
        assert_eq!(key_choice(Some("NODE-009"), false), KeyChoice::LegacyShared);
    }

    #[test]
    fn an_envelope_with_no_sender_node_is_refused_not_defaulted() {
        assert_eq!(key_choice(None, false), KeyChoice::RefuseNoSender);
        assert_eq!(key_choice(None, true), KeyChoice::RefuseNoSender);
        assert_eq!(sender_node("agent@"), None);
        assert_eq!(sender_node("agent"), None);
        assert_eq!(sender_node("agent@NODE-004"), Some("NODE-004".to_string()));
        assert_eq!(sender_node("agent:hermes@NODE-001"), Some("NODE-001".to_string()));
    }
}

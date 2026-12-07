//! Glue between v20's tiny_http request loop and the fabric modules ported from the desktop.
//!
//! Called ONCE, immediately after the auth gate and before the route chain: `None` means "not a fabric path" and the
//! kernel continues exactly as it did, so this is additive to a kernel another agent is actively building.
//!
//! Everything below delegates: the behaviour, the refusals and the wording live in `fabric_dispatch`/`fabric_ledger`,
//! the same files the desktop runs, so the two nodes cannot drift into two different fabrics.

use serde_json::{json, Value};
use tiny_http::{Method, Request};

fn read_json(request: &mut Request) -> Value {
    // `as_reader()` is a `&mut dyn Read`, and `Take` needs `Sized`, so the bound is enforced here.
    let mut reader = request.as_reader();
    let mut body = String::new();
    let mut chunk = [0u8; 8192];
    let mut total = 0usize;
    loop {
        match reader.read(&mut chunk) {
            Ok(0) => break,
            Ok(n) => {
                total += n;
                if total > (1 << 20) {
                    break;
                }
                body.push_str(&String::from_utf8_lossy(&chunk[..n]));
            }
            Err(_) => break,
        }
    }
    serde_json::from_str(&body).unwrap_or(json!({}))
}

fn qp(url: &str, key: &str) -> Option<String> {
    let q = url.split_once('?')?.1;
    for pair in q.split('&') {
        if let Some((k, v)) = pair.split_once('=') {
            if k == key {
                return Some(crate::query::decode(v));
            }
        }
    }
    None
}

pub fn handle(method: &Method, url: &str, request: &mut Request) -> Option<(Value, u16)> {
    let bare = url.split('?').next().unwrap_or(url);
    let get = *method == Method::Get;
    let post = *method == Method::Post;

    match bare {
        "/fabric/status" if get => Some((crate::fabric_dispatch::status(), 200)),
        "/fabric/capabilities" if get => Some((crate::fabric_dispatch::capabilities_json(), 200)),
        "/fabric/journal" if get => {
            let limit = qp(url, "limit").and_then(|s| s.parse::<usize>().ok()).unwrap_or(20);
            Some((crate::fabric_dispatch::journal(limit), 200))
        }
        "/fabric/ledger" if get => Some((crate::fabric_ledger::union(), 200)),
        "/fabric/scorecard" if get => Some((crate::fabric_dispatch::scorecard(), 200)),
        "/fabric/drift" if get => Some((crate::fabric_dispatch::drift(), 200)),
        "/fabric/ledger/rows" if get => {
            let limit = qp(url, "limit").and_then(|s| s.parse::<usize>().ok()).unwrap_or(20);
            let since = qp(url, "since").and_then(|s| s.parse::<i64>().ok());
            Some((crate::fabric_ledger::rows(limit, since), 200))
        }
        "/fabric/inbound" if post => {
            let env = read_json(request);
            Some(crate::fabric_dispatch::inbound(&env))
        }
        "/fabric/send" if post => {
            let p = read_json(request);
            let node = p.get("node").and_then(|n| n.as_str()).unwrap_or("");
            let path = p.get("path").and_then(|x| x.as_str()).unwrap_or("");
            let from = p.get("from").and_then(|f| f.as_str()).unwrap_or("unspecified");
            if node.is_empty() || path.is_empty() {
                Some((json!({"status": "BAD_REQUEST",
                    "detail": "POST {\"node\": \"NODE-001\", \"path\": \"/k3/status\", \"from\": \"agent:<you>@NODE-004\"}"}), 400))
            } else {
                Some(crate::fabric_dispatch::send(node, path, from))
            }
        }
        "/fabric/route" if post => {
            let p = read_json(request);
            let cap = p.get("capability").and_then(|c| c.as_str()).unwrap_or("");
            let args = p.get("args").cloned().unwrap_or(json!({}));
            if cap.is_empty() {
                Some((json!({"status": "BAD_REQUEST",
                    "detail": "POST {\"capability\": \"k3.status\", \"args\": {}}",
                    "known": crate::fabric_dispatch::CAPABILITIES.iter().map(|c| c.name).collect::<Vec<_>>()}), 400))
            } else {
                let from = p.get("from").and_then(|f| f.as_str()).unwrap_or("unspecified");
                Some(crate::fabric_dispatch::route_as(cap, &args, from))
            }
        }
        "/council/federation/dispatch" if post => {
            let p = read_json(request);
            let path = p.get("path").and_then(|x| x.as_str()).unwrap_or("");
            if path.is_empty() {
                Some((json!({"status": "BAD_REQUEST",
                    "detail": "POST {\"path\": \"/health\", \"node\": \"NODE-001\"}"}), 400))
            } else {
                let node = p.get("node").and_then(|n| n.as_str());
                Some(crate::fabric_dispatch::dispatch(path, node))
            }
        }
        _ => None,
    }
}

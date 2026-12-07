//! dead_paths -- the paths this crate names and no handler claims.
//!
//! Ported in concept from the v20 laptop kernel (G348), but the tables are **ours**: every alias below was
//! measured on this host as `404` at the short path and `200` at the target, and every `not_served` entry names an
//! owner that exists in THIS tree. Copying the peer's table verbatim would have aliased paths we do not serve
//! (`/genomic/state`, `/skills/portable`) and claimed owners we do not have.
//!
//! Why it exists: a 404 says "this does not exist" when the truth is usually one of two very different things --
//! the capability is served under a longer path, or it exists as a crate with no HTTP surface at all. A 302 moves
//! the caller to the working route; a 501 names the module that owns it and why it has no route.
//!
//! Nothing here invents a handler. `answer()` returns None for any other path, so the 404 sentinel still covers
//! genuine typos.

use serde_json::json;

/// (short path, target) -- both sides verified on this host: short path 404, target 200.
const ALIASES: &[(&str, &str)] = &[
    ("/council", "/council/status"),
    ("/ledger", "/council/ledger"),
    ("/agents", "/agents/584/status"),
    ("/brain", "/brain/status"),
    ("/sram", "/council/sram"),
    ("/cadence", "/cadence/evidence"),
    ("/native", "/native/persona/council/agents"),
];

/// (path, owner, why there is no HTTP surface)
const NOT_SERVED: &[(&str, &str, &str)] = &[
    (
        "/wetlab",
        "tools/audit_wetlab_provenance.py",
        "the provenance audit blocks dispatch: 5 defects are recorded in docs/WETLAB-PROVENANCE-FINDINGS-2026-12-06.md \
         and there is no wet-lab store to serve",
    ),
    (
        "/testing",
        "tools/e2e_platform_test.py",
        "the platform test is a harness run from the shell, not a route; its last result is evidence/platform_test_results.json",
    ),
    (
        "/platform",
        "host_council_server platform routes",
        "platform controls are per-resource (/platform/cadence, /platform/shutdown); there is no index surface to serve",
    ),
    (
        "/research",
        "evidence/ + reading_routes",
        "research text lives in the committed evidence files and is read by named routes, not by a corpus endpoint",
    ),
];

/// Answer for a path the crate names and no handler claims. `None` means "not one of ours" -- the caller should
/// keep its 404.
pub fn answer(url: &str) -> Option<(serde_json::Value, u16, Option<&'static str>)> {
    let path = url.split('?').next().unwrap_or(url).trim_end_matches('/');
    let path = if path.is_empty() { "/" } else { path };
    if let Some((_, target)) = ALIASES.iter().find(|(p, _)| *p == path) {
        return Some((
            json!({
                "status": "alias",
                "path": path,
                "served_at": target,
                "detail": "this path names the same capability as the target: follow it (302) rather than reading a 404"
            }),
            302,
            Some(target),
        ));
    }
    if let Some((_, owner, why)) = NOT_SERVED.iter().find(|(p, _, _)| *p == path) {
        return Some((
            json!({
                "status": "not_served",
                "path": path,
                "owner": owner,
                "detail": why,
                "basis": "an advertised path with no handler states its owner instead of returning 404"
            }),
            501,
            None,
        ));
    }
    None
}

/// Every entry, for /system/dead-paths so the mechanism is inspectable rather than folklore.
pub fn table() -> serde_json::Value {
    json!({
        "aliases": ALIASES.iter().map(|(p, t)| json!({"path": p, "served_at": t})).collect::<Vec<_>>(),
        "not_served": NOT_SERVED.iter().map(|(p, o, w)| json!({"path": p, "owner": o, "why": w})).collect::<Vec<_>>(),
        "basis": "aliases measured on this host (short path 404, target 200); not_served owners exist in this tree"
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn alias_and_owner_and_typo_are_three_different_answers() {
        let (_, code, target) = answer("/council").expect("known alias");
        assert_eq!(code, 302);
        assert_eq!(target, Some("/council/status"));

        let (body, code, target) = answer("/wetlab").expect("known unserved path");
        assert_eq!(code, 501);
        assert_eq!(target, None);
        assert_eq!(body["owner"], "tools/audit_wetlab_provenance.py");

        // The 404 sentinel must survive: a typo is not a capability gap.
        assert!(answer("/definitely-not-a-route").is_none());
        // Query strings and trailing slashes must not create a fourth class.
        assert!(answer("/council?x=1").is_some());
        assert!(answer("/council/").is_some());
        assert!(answer("/wetlab/").is_some());
    }
}

//! Which paths the router actually dispatches — derived at build time, not typed.
//!
//! `build.rs` scans `src/main.rs` for the `url.starts_with("...")` lines the matcher uses and records them in
//! `TRM_ROUTES`. A suite that keeps its own list of endpoints can advertise one that has no branch: task 600 was
//! reported `status: "present"` by `/kv/suite` while `POST /kv/report` answered `NOT_FOUND`. Deriving the set from the
//! router's own source removes the possibility of the two drifting apart, which a hand-maintained list cannot do.

/// Every path prefix the router dispatches, as of the last build.
pub fn routes() -> Vec<&'static str> {
    env!("TRM_ROUTES")
        .split(',')
        .filter(|s| !s.is_empty())
        .collect()
}

/// True when `path` is dispatched by the router. Matches the same prefix rule the matcher applies.
pub fn serves(path: &str) -> bool {
    routes().iter().any(|r| path.starts_with(r))
}

/// The path part of a "METHOD /path" endpoint string, as the suites write them.
pub fn path_of(endpoint: &str) -> &str {
    endpoint.split_whitespace().nth(1).unwrap_or(endpoint)
}

/// Status for one suite row: the module file existing is not the same claim as the route being served.
pub fn status(module_present: bool, endpoint: &str) -> &'static str {
    match (module_present, serves(path_of(endpoint))) {
        (true, true) => "served",
        (true, false) => "module_present_route_missing",
        (false, true) => "route_served_module_missing",
        (false, false) => "module_missing_route_missing",
    }
}

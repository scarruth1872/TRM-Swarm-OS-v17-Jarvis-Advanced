//! Build provenance. A version string that is typed by hand cannot be trusted - the two kernels in
//! this federation already disagree about which is v20 (measured, G175). The commit is captured at
//! compile time instead, so any running binary can be traced to the source that produced it.
use std::path::Path;
use std::process::Command;

fn git(args: &[&str]) -> Option<String> {
    let out = Command::new("git").args(args).output().ok()?;
    if !out.status.success() {
        return None;
    }
    let s = String::from_utf8_lossy(&out.stdout).trim().to_string();
    if s.is_empty() { None } else { Some(s) }
}

fn main() {
    // TWO DEFECTS FIXED HERE (G230), both found by rebuilding the kernel and watching /health still
    // report `9aabc88` while HEAD was `778526d`:
    //
    //   1. WATCHING `.git/HEAD` DOES NOT DETECT A COMMIT. On a normal branch `.git/HEAD` contains
    //      `ref: refs/heads/snapshot` and never changes when you commit — the SHA lives in
    //      `.git/refs/heads/<branch>` (or `.git/packed-refs`). So `rerun-if-changed` on HEAD only
    //      caught branch switches, Cargo reused the cached TRM_BUILD_COMMIT, and the binary kept
    //      advertising the commit it was first built from.
    //   2. A BINARY BUILT FROM UNCOMMITTED SOURCE CLAIMED A CLEAN COMMIT. That is worse than a stale
    //      number: it is a false provenance claim, and it hid defect 1 through a whole rebuild. The
    //      string now carries `+dirty` whenever tracked files differ from HEAD.
    let sha = git(&["rev-parse", "--short", "HEAD"]).unwrap_or_else(|| "unknown".to_string());

    // Tracked modifications only, and ONLY inside this crate. An untracked scratch file does not change
    // the compiled source; an edited .rs file does. Repo-wide would be wrong in the other direction:
    // unrelated edits elsewhere (the federation registry, a submodule pointer) do not change this
    // binary, and a flag that fires for them is a flag people learn to ignore — which would defeat the
    // whole point of the label. `-- .` runs from Cargo's package root, so it means exactly "this crate".
    let dirty = git(&["status", "--porcelain", "--untracked-files=no", "--", "."])
        .map(|s| !s.is_empty())
        .unwrap_or(false);
    let label = if dirty { format!("{sha}+dirty") } else { sha.clone() };

    println!("cargo:rustc-env=TRM_BUILD_COMMIT={label}");
    println!("cargo:rerun-if-changed=build.rs");

    // MODULE SELF-KNOWLEDGE (G301). /system advertised `real_modules_count: 170` as a HARDCODED LITERAL while the
    // registry JSON claimed 179 and a disk audit found 105 of those 179 actually declared. Three numbers, none of them
    // a measurement. A count that cannot change when the code changes is not a fact about the binary.
    //
    // Count what the compiler will actually see: every `mod X;` in this crate's root, beside the number of .rs files
    // on disk, so the value carries its own denominator and the gap is visible instead of averaged away.
    let mut declared = 0usize;
    let mut inline = 0usize;
    if let Ok(txt) = std::fs::read_to_string("src/main.rs") {
        for line in txt.lines() {
            let t = line.trim_start();
            let t = t.strip_prefix("pub ").unwrap_or(t);
            if let Some(rest) = t.strip_prefix("mod ") {
                let rest = rest.trim();
                if rest.ends_with(';') && !rest.contains('{') {
                    declared += 1;
                } else if rest.contains('{') {
                    inline += 1;
                }
            }
        }
    }
    let mut files_on_disk = 0usize;
    if let Ok(rd) = std::fs::read_dir("src") {
        for e in rd.flatten() {
            let name = e.file_name().to_string_lossy().to_string();
            if name.ends_with(".rs") && name != "main.rs" && name != "lib.rs" {
                files_on_disk += 1;
            }
        }
    }
    println!("cargo:rustc-env=TRM_MODULES_DECLARED={declared}");
    println!("cargo:rustc-env=TRM_MODULES_INLINE={inline}");
    println!("cargo:rustc-env=TRM_MODULE_FILES={files_on_disk}");
    println!("cargo:rustc-env=TRM_MODULES_ORPHANED={}", files_on_disk.saturating_sub(declared));

    // The no_std kernel crate is a DIFFERENT binary with a different module graph, and that graph is TRANSITIVE:
    // main.rs declares `mod modmap_all;` and modmap_all.rs declares 165 modules via `#[path]`. Counting only the crate
    // root's `mod` lines reported 81 orphans where the truth is ~10 — a depth-1 checker, not a fact about the code.
    let kroot = Path::new("../src");
    let mut kfiles = 0usize;
    if let Ok(rd) = std::fs::read_dir(kroot) {
        for e in rd.flatten() {
            let name = e.file_name().to_string_lossy().to_string();
            if name.ends_with(".rs") && name != "main.rs" && name != "lib.rs" {
                kfiles += 1;
            }
        }
    }
    let mut reached: std::collections::HashSet<std::path::PathBuf> = std::collections::HashSet::new();
    let mut queue: Vec<std::path::PathBuf> = Vec::new();
    for r in ["main.rs", "lib.rs"] {
        let p = kroot.join(r);
        if p.exists() { queue.push(p); }
    }
    let mut visited: std::collections::HashSet<std::path::PathBuf> = std::collections::HashSet::new();
    while let Some(f) = queue.pop() {
        if !visited.insert(f.clone()) { continue; }
        let Ok(txt) = std::fs::read_to_string(&f) else { continue };
        let dir = f.parent().unwrap_or(Path::new(".")).to_path_buf();
        for line in txt.lines() {
            let t = line.trim();
            let (path_lit, rest) = if let Some(rest) = t.strip_prefix("#[path") {
                // #[path = "x.rs"] mod x;
                let q1 = rest.find('"');
                let q2 = rest.rfind('"');
                match (q1, q2) {
                    (Some(a), Some(b)) if b > a => (Some(rest[a + 1..b].to_string()), rest[b..].to_string()),
                    _ => (None, t.to_string()),
                }
            } else { (None, t.to_string()) };
            let Some(pos) = rest.find("mod ") else { continue };
            let after = &rest[pos + 4..];
            let name: String = after.chars().take_while(|c| c.is_alphanumeric() || *c == '_').collect();
            if name.is_empty() || !after.trim_end().ends_with(';') { continue; }
            let mut cands: Vec<std::path::PathBuf> = Vec::new();
            if let Some(lit) = path_lit { cands.push(dir.join(lit)); }
            cands.push(dir.join(format!("{name}.rs")));
            cands.push(dir.join(&name).join("mod.rs"));
            for c in cands {
                if c.exists() && c.extension().map(|e| e == "rs").unwrap_or(false) {
                    reached.insert(c.clone());
                    queue.push(c);
                    break;
                }
            }
        }
    }
    let kdeclared = reached.iter().filter(|p| p.parent() == Some(kroot)).count();
    println!("cargo:rustc-env=TRM_KERNEL_FILES={kfiles}");
    println!("cargo:rustc-env=TRM_KERNEL_DECLARED={}", kdeclared.min(kfiles));
    println!("cargo:rustc-env=TRM_KERNEL_ORPHANED={}", kfiles.saturating_sub(kdeclared));
    println!("cargo:rustc-env=TRM_KERNEL_CLEAN={}", if kfiles == 0 { "unmeasured" } else if kdeclared >= kfiles { "true" } else { "false" });
    println!("cargo:rustc-env=TRM_KERNEL_GRAPH={}", reached.len());


    // Defect 1: watch what actually carries the commit id.
    let gitdir = Path::new("../../.git");
    println!("cargo:rerun-if-changed={}", gitdir.join("HEAD").display());
    println!("cargo:rerun-if-changed={}", gitdir.join("packed-refs").display());
    if let Ok(head) = std::fs::read_to_string(gitdir.join("HEAD")) {
        if let Some(reference) = head.strip_prefix("ref: ") {
            println!("cargo:rerun-if-changed={}", gitdir.join(reference.trim()).display());
        }
    }
    // And the source itself, so the edit that made a build dirty also invalidates it.
    println!("cargo:rerun-if-changed=src");

    // Routes the router ACTUALLY dispatches, read from its own source. A suite that lists an endpoint from a hand-typed
    // table can advertise a route with no branch — that is exactly how task 600 read as "present" while /kv/report
    // answered NOT_FOUND. Deriving the set from the same `url.starts_with(...)` lines the matcher uses means the two
    // cannot disagree.
    let mut routes: Vec<String> = Vec::new();
    if let Ok(mainrs) = std::fs::read_to_string("src/main.rs") {
        for line in mainrs.lines() {
            if let Some(pos) = line.find("url.starts_with(\"") {
                let rest = &line[pos + "url.starts_with(\"".len()..];
                if let Some(end) = rest.find('"') {
                    let route = &rest[..end];
                    if !route.is_empty() && !routes.iter().any(|x| x == route) {
                        routes.push(route.to_string());
                    }
                }
            }
        }
    }
    println!("cargo:rustc-env=TRM_ROUTES={}", routes.join(","));
    println!("cargo:rustc-env=TRM_ROUTE_COUNT={}", routes.len());
    println!("cargo:rerun-if-changed=src/main.rs");
}

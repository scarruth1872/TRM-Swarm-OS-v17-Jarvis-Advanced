#!/usr/bin/env python3
"""registry_derive.py — stop maintaining a self-description by hand.

module_registry.json is a DECLARATION (179 kernel / 192 platform) and a disk audit finds 105 / 87 of those hold. A
registry that is typed will always drift from the tree, so this emits a DERIVED registry: every entry carries the
measurement that produced it, and entries that fail are kept with their failure rather than dropped.

It also classifies the orphaned kernel files (on disk, never declared via `mod`, therefore never compiled) so the
declare-or-delete decision is made on references rather than taste:

  REFERENCED_IN_CODE   some other .rs names it -> a wiring gap (the code expects it, no crate root compiles it)
  REFERENCED_IN_TOOL   only Python/tooling names it -> a converter/one-off, not a kernel module
  NEVER_REFERENCED     nothing anywhere names it -> dead weight, a delete candidate

Deleting is destructive and is NOT done here. This produces the list and the counts.
"""
import json, re, sys
from pathlib import Path

ROOT = Path(r"F:/Development sites/TRM-Swarm-OS-v2")
KTREE = ROOT / "trm_uefi_kernel"
KSRC = KTREE / "src"
HOST_SRC = KTREE / "host_council_server" / "src"
PLATFORM_SRC = ROOT / "swarm_v2" / "core"
SKIP_PARTS = {"target", "vendor", "scratch", "node_modules", "__pycache__"}


def crate_roots():
    out = []
    for p in KTREE.rglob("*"):
        if p.name in ("main.rs", "lib.rs") and p.parent.name == "src":
            if any(part in SKIP_PARTS for part in p.parts):
                continue
            out.append(p)
    return sorted(set(out))


def declared_map():
    """module name -> list of crate roots that declare it"""
    m = {}
    for r in crate_roots():
        txt = r.read_text(encoding="utf-8", errors="replace")
        for name in re.findall(r"\bmod\s+([a-z_0-9]+)\s*;", txt):
            m.setdefault(name, []).append(r.relative_to(ROOT).as_posix())
    return m


def owner_roots(f: Path):
    """BOTH roots a crate can declare from. A module named only in lib.rs IS compiled when the lib target builds."""
    d = f.parent
    return [c for c in (d / "main.rs", d / "lib.rs") if c.exists()] or [d / "main.rs"]


def declares(roots, name: str) -> bool:
    for root in roots:
        if not root.exists():
            continue
        txt = root.read_text(encoding="utf-8", errors="replace")
        # NOT anchored: an attribute (`#[cfg(...)]`) or a visibility (`pub(crate)`) can precede `mod X;` on the line.
        if re.search(rf"\bmod\s+{re.escape(name)}\s*;", txt):
            return True
    return False


NON_MODULE_DIRS = {"tests", "bin", "benches", "examples", "archive"}


def cargo_targets():
    """THIRD compilation unit my checker missed: [[bin]] / [[bench]] / [[test]] / [[example]] entries in Cargo.toml.
    host_test declares four of the six 'dead' files as real binary targets — they compile and run. A file named as a
    target is not an orphan, and the target root can declare further modules, so these roots must seed the walk too."""
    out = set()
    for toml in KTREE.rglob("Cargo.toml"):
        if any(part in SKIP_PARTS for part in toml.parts):
            continue
        txt = toml.read_text(encoding="utf-8", errors="replace")
        for section in re.finditer(r"\[\[\s*(?:bin|bench|test|example)\s*\]\](.*?)(?=\n\[|\Z)", txt, re.S):
            for m in re.finditer(r'path\s*=\s*"([^"]+\.rs)"', section.group(1)):
                out.add((toml.parent / m.group(1)).resolve())
    return out


def rust_files():
    """Files that a crate root could actually declare: *.rs directly in a crate's src/."""
    for p in KTREE.rglob("*.rs"):
        if any(part in SKIP_PARTS for part in p.parts):
            continue
        if any(part in NON_MODULE_DIRS for part in p.relative_to(KTREE).parts[:-1]):
            continue
        if p.parent.name != "src":      # nested dirs are submodules of a declared parent, not root declarations
            continue
        yield p


def py_files():
    for p in (ROOT / "swarm_v2").rglob("*.py"):
        if any(part in SKIP_PARTS for part in p.parts):
            continue
        yield p


def module_graph(crate_root: Path):
    """TRANSITIVE declaration closure. `main.rs` declares `mod modmap_all;` and modmap_all.rs declares 165 modules via
    `#[path]` — so "declared in the crate root" is not the test for compiled. A file is compiled if the declaration
    graph reaches it, and a checker that stops at depth 1 called 165 live modules orphans."""
    reached = {}                      # file -> declared-by
    queue = [crate_root]
    seen_roots = set()
    while queue:
        f = queue.pop()
        if f in seen_roots or not f.exists():
            continue
        seen_roots.add(f)
        txt = f.read_text(encoding="utf-8", errors="replace")
        d = f.parent
        # #[path = "x.rs"] mod x;   and plain   mod x;
        for m in re.finditer(r'(?:#\[path\s*=\s*"([^"]+)"\]\s*)?(?:pub(?:\([^)]*\))?\s+)?mod\s+([a-z_0-9]+)\s*;', txt):
            path_lit, name = m.group(1), m.group(2)
            cands = []
            if path_lit:
                cands.append((d / path_lit))
            cands += [d / f"{name}.rs", d / name / "mod.rs"]
            for c in cands:
                if c.exists() and c.suffix == ".rs":
                    if c not in reached:
                        reached[c] = f.relative_to(ROOT).as_posix()
                        queue.append(c)
                    break
    return reached


def main():
    decl = declared_map()

    # ---------- kernel modules: every file in every kernel crate src ----------
    # The compiled set is the TRANSITIVE closure from each crate root, not a scan of root-level `mod` lines.
    compiled = {}
    for r in crate_roots():
        compiled.update(module_graph(r))
    targets = cargo_targets()
    for t in targets:                     # a declared target is compiled, and it can declare modules of its own
        if t.exists():
            compiled.update(module_graph(t))

    entries = []
    seen = set()
    for p in sorted(rust_files()):
        if p.name in ("main.rs", "lib.rs"):
            continue
        name = p.stem
        if (str(p), name) in seen:
            continue
        seen.add((str(p), name))
        roots = owner_roots(p)
        root = roots[0]
        ok = p.resolve() in compiled or p.resolve() in targets or declares(roots, name)
        entries.append({
            "name": name,
            "file": p.relative_to(ROOT).as_posix(),
            "crate_root": root.relative_to(ROOT).as_posix(),
            "status": "VERIFIED" if ok else "ORPHANED",
            "declared_in": [compiled[p]] if p in compiled else decl.get(name, []),
            "why": "" if ok else "no `mod` declaration in its own crate root -> never compiled",
        })

    # ---------- classify the orphans by who names them ----------
    rust_text = {}
    for p in rust_files():
        rust_text[p] = p.read_text(encoding="utf-8", errors="replace").lower()
    py_text = {}
    for p in py_files():
        py_text[p] = p.read_text(encoding="utf-8", errors="replace").lower()

    for e in entries:
        if e["status"] != "ORPHANED":
            continue
        name = e["name"]
        # CODE-SHAPED only: `mod X;`, `crate::X`, `use ...X;`, `X::`. A bare English word is not a reference.
        pat = re.compile(rf"(?:^\s*(?:pub )?mod {re.escape(name)}\s*;|crate::{re.escape(name)}\b|"
                         rf"\bself::{re.escape(name)}\b|\buse\s+crate::[\w:]*{re.escape(name)}\s*;)")
        self_path = ROOT / e["file"]
        # SAME CRATE ONLY. A different crate's `mod time;` does not reference this file; matching it labelled
        # host_answer/src/time.rs a "wiring gap" when in fact that crate root carries an inline `mod time { }` and the
        # file beside it is dead.
        crate_dir = (ROOT / e["crate_root"]).parent
        rust_hits = [p.relative_to(ROOT).as_posix() for p, txt in rust_text.items()
                     if p != self_path and crate_dir in p.parents and pat.search(txt)]
        pypat = re.compile(rf"\b{re.escape(name)}\b")
        py_hits = [p.relative_to(ROOT).as_posix() for p, txt in py_text.items() if pypat.search(txt)]
        if rust_hits:
            e["class"] = "REFERENCED_IN_CODE"
            e["referenced_by"] = rust_hits[:3]
        elif py_hits:
            e["class"] = "REFERENCED_IN_TOOL"
            e["referenced_by"] = py_hits[:3]
        else:
            e["class"] = "NEVER_REFERENCED"
            e["referenced_by"] = []

    # ---------- the derived registry ----------
    k_stat = {}
    for e in entries:
        k_stat[e["status"]] = k_stat.get(e["status"], 0) + 1
    o_class = {}
    for e in entries:
        if e["status"] == "ORPHANED":
            o_class[e["class"]] = o_class.get(e["class"], 0) + 1

    derived = {
        "schema": "module-registry/2-derived",
        "method": "measured from the tree by tools/registry_derive.py; nothing in this file is typed by hand",
        "generated": "2026-11-30",
        "monad_anchor": "0x4D4F4E4144000001",
        "cargo_targets": sorted(str(t.relative_to(ROOT).as_posix()) for t in targets if t.exists()),
        "counts": {
            "kernel_files_measured": len(entries),
            "kernel_verified": k_stat.get("VERIFIED", 0),
            "kernel_orphaned": k_stat.get("ORPHANED", 0),
            "orphan_classes": o_class,
        },
        "superseded_claim": {
            "file": "module_registry.json",
            "claimed_kernel_modules": 179,
            "claimed_platform_modules": 192,
            "status": "NOT A MEASUREMENT — kept for the record, do not read as inventory",
        },
        "kernel_modules": entries,
    }
    (ROOT / "evidence" / "MODULE_REGISTRY_DERIVED.json").write_text(json.dumps(derived, indent=1))

    print(f"MEASURED KERNEL FILES   {len(entries)}")
    print(f"  VERIFIED (compiled)   {k_stat.get('VERIFIED',0)}")
    print(f"  ORPHANED (never)      {k_stat.get('ORPHANED',0)}")
    print("\nORPHAN CLASSIFICATION (the decision input):")
    for k in ("REFERENCED_IN_CODE", "REFERENCED_IN_TOOL", "NEVER_REFERENCED"):
        rows = [e for e in entries if e["status"] == "ORPHANED" and e.get("class") == k]
        print(f"  {k:<20} {len(rows):>3}")
    print("\nWIRING GAPS (referenced in .rs but never compiled) — declare these first:")
    for e in [x for x in entries if x.get("class") == "REFERENCED_IN_CODE"][:12]:
        print(f"  {e['name']:<34} named by {', '.join(e['referenced_by'][:2])}")
    print("\nDEAD CANDIDATES (nothing names them) — first 12 of "
          f"{o_class.get('NEVER_REFERENCED',0)}:")
    for e in [x for x in entries if x.get("class") == "NEVER_REFERENCED"][:12]:
        print(f"  {e['name']:<34} {e['file']}")
    print("\nwrote evidence/MODULE_REGISTRY_DERIVED.json")


if __name__ == "__main__":
    main()

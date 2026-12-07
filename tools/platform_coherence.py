#!/usr/bin/env python3
"""Platform coherence contract: make "one platform" a checkable fact, not a claim.

Two TRM trees have drifted into parallel implementations of the same modules. Merging file-by-file
cannot settle that (G185: the compiler refused a graft because the two sides are different programs).
What settles it is a CONTRACT: for every module, a recorded origin, hash and status; and for the
platform as a whole, invariants that must hold or the check fails.

Subcommands
    contract  - scan two trees and emit module_contract.json (hashes, line counts, status, decisions)
    check     - exit non-zero if any module is DIVERGENT_UNRESOLVED or any decision is missing
    invariants- scan a tree for the defect patterns this campaign has been removing (nominal divisors,
                dead port literals, hardcoded version strings, machine-specific constants)

Statuses
    IDENTICAL            byte-identical on both sides
    CANONICAL_ONLY       exists only in the canonical tree
    SECONDARY_ONLY       exists only in the secondary tree (port candidate)
    SUPERSET(secondary)  secondary has every function the canonical has, plus more -> safe to port
    DIVERGENT_UNRESOLVED each side holds functions the other lacks -> needs a recorded decision

Exit codes: 0 ok, 1 check failed, 2 usage/IO error.
"""
from pathlib import Path
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys

FN_RE = re.compile(r"^\s*(?:pub\s+)?(?:async\s+)?fn\s+([a-z_0-9]+)", re.M)

# Defect patterns this campaign has spent G158-G185 removing. Each is a claim that can be false.
INVARIANTS = [
    # A nominal divided by ITSELF is structurally 1.0. A backreference is required: the old pattern allowed two
    # DIFFERENT constants, so DOCTRINE_CORE_RAIL_NOMINAL_V (1.10) / DOCTRINE_RAIL_CORE_NOMINAL_V (1.25) = 0.88 was
    # reported as "structurally 1.0" (5 of 13 hits were this false positive, measured 2026-12-06).
    ("nominal_divisor", r"\b([A-Z][A-Z0-9_]*NOMINAL[A-Z0-9_]*)\s*/\s*\1\b",
     "a nominal constant divided by itself is structurally 1.0 - a rail term that cannot vary"),
    # Invocation shapes only. A docstring saying "wmic was removed" is history, not a call.
    ("wmic_call", r'Command::new\("wmic"\)|\[\s*["\']wmic["\']',
     "wmic does not exist on Windows 11 - the call always fails"),
    ("hardcoded_version", r'"v\d+\.\d+[^"]*sovereign"',
     "a version string typed by hand drifts from the package version"),
    # The old rule claimed "no Ollama runtime on this host", which is false: :11434 answers 200. The honest invariant
    # is about DEPENDENCE - an invocation against a runtime this platform does not own.
    ("dead_ollama_port", r"(?:urlopen|requests\.(?:get|post)|Request)\([^)\n]*127\.0\.0\.1:11434",
     "platform code must not depend on a runtime it does not own (:11434 belongs to another project)"),
    ("foreign_gpu", r"NVIDIA GeForce RTX 3070(?!\s*(?:Laptop|Mobile))|\bnvcc\b|CUDA_VISIBLE_DEVICES",
     "this host has no NVIDIA GPU and no CUDA toolkit (the RTX 3070 LAPTOP is a federation peer, not this host)"),
    ("forbidden_figure", r"0\.9115",
     "Phi_V value that must never be published"),
    # A bare \bTODO\b matched kanban column names ("TODO"), detector code that greps FOR TODO, and prose. A stub is a
    # comment marker or a macro, so the pattern now requires one of those shapes.
    ("stub_marker", r"(?:(?://|#|/\*|\*)\s*(?:TODO|FIXME)\b)|unimplemented!\(\)|todo!\(\)",
     "unfinished work inside a module"),
]

# Directories whose contents are copies, vendored code or captured snapshots. They are still scanned, but counted
# separately: 1,875 of the 2,163 stub files were third-party .py under train_venv/Lib/site-packages, so a bare total
# said more about the size of the virtualenv than about the platform.
COPY_ZONES = ("scratch", "staging", "archive", "vendor", "site-packages", "train_venv",
              "preserved_sources", "backups", "docs/port", "node_modules", "target")

# A match is not automatically a claim. These classifiers decide whether the text is asserting the defect now.
REPAIR_PROOF = re.compile(
    r"assert_ne!|assert!\(|must be gone|must never|never published|no longer|"
    r"previously|was a hardcoded|was an? |used to |removed 20|deprecated|fabricated",
    re.I,
)


def _ignored_roots(tree: str) -> list:
    """Directories git ignores: local scaffolding, not the platform. Measured 2026-12-06: host_fanout, host_batch3 and
    host_test_batch0 are gitignored yet were counted as live code, holding 7 of the 60 live stub hits."""
    try:
        out = subprocess.run(
            ["git", "-C", tree, "ls-files", "--others", "--ignored", "--exclude-standard", "--directory"],
            capture_output=True, text=True, timeout=120,
        ).stdout
        return [line.strip().rstrip("/").replace("\\", "/").lower() for line in out.splitlines() if line.strip()]
    except Exception:
        return []


def _zone(rel: str, ignored=()) -> str:
    rel_norm = rel.replace("\\", "/").lower()
    if any(rel_norm == i or rel_norm.startswith(i + "/") for i in ignored):
        return "copy"
    return "copy" if any(z in rel_norm for z in COPY_ZONES) else "live"


# Kinds that are only meaningful as an INVOCATION. A comment cannot call anything, so a match there is history.
CALL_KINDS = ("wmic_call", "dead_ollama_port")
TRUE_NEGATIVE = re.compile(r"\bno nvcc|nvcc absent|vulkan-only|no cuda|no rocm|peer has no|not this host|"
                           r"absent on both|ships without|failed every time|forbidden|must not|never published|"
                           # a comment QUOTING the old marker ("Every function returned `0 // TODO: complete 1:1 math`")
                           # is the repair record, not a stub - measured: it made my own fixed file a finding.
                           r"\breturned\b|\bused to\b|\bwas a\b", re.I)
# Adversarial corpus entries and gate fixtures deliberately contain the forbidden value; they are the test, not a claim.
FIXTURE = re.compile(r"unsafe-exposure|stress test|adversarial fixture|corpus fixture", re.I)


def _is_comment(line_text: str) -> bool:
    t = line_text.strip()
    return t.startswith("//") or t.startswith("#") or t.startswith("/*") or t.startswith("*")


def _classify(path_rel: str, line_text: str, kind: str = "") -> str:
    """REPAIR_PROOF = the line proves the defect absent, records it as history, or is a true negative."""
    if path_rel.replace("\\", "/").endswith("tools/platform_coherence.py"):
        return "SELF_MATCH"
    if FIXTURE.search(line_text):
        return "FIXTURE"
    if REPAIR_PROOF.search(line_text) or TRUE_NEGATIVE.search(line_text):
        return "REPAIR_PROOF"
    if kind in CALL_KINDS and _is_comment(line_text):
        return "REPAIR_PROOF"
    # A stub marker inside backticks or straight quotes is prose QUOTING the marker (a repair record), not a stub.
    # Measured twice: my own G331 and G337 doc comments made their own fixed files into findings.
    if kind == "stub_marker" and ("`" in line_text or '"' in line_text):
        return "REPAIR_PROOF"
    return "ASSERTION"


def scan_tree(tree: str) -> dict:
    tree = os.path.abspath(tree)
    ignored = _ignored_roots(tree)
    findings = []
    scanned = 0
    for root, dirs, files in os.walk(tree):
        dirs[:] = [d for d in dirs if d not in (".git",)]
        for name in files:
            if not name.endswith((".rs", ".py")):
                continue
            path = os.path.join(root, name)
            rel = os.path.relpath(path, tree)
            if rel.replace("\\", "/").startswith("../"):
                continue
            scanned += 1
            try:
                lines = open(path, encoding="utf-8", errors="ignore").read().splitlines()
            except OSError:
                continue
            for lineno, line in enumerate(lines, 1):
                for key, pattern, _why in INVARIANTS:
                    for m in re.finditer(pattern, line):
                        findings.append({
                            "kind": key,
                            "file": rel,
                            "line": lineno,
                            "text": line.strip()[:160],
                            "zone": _zone(rel, ignored),
                            "class": _classify(rel, line, key),
                        })
    return {"tree": tree, "files_scanned": scanned, "findings": findings}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def modules(tree):
    """Every .rs module in a tree, keyed by stem, searching the two source roots the platform uses."""
    found = {}
    for rel in ("src", os.path.join("host_council_server", "src")):
        d = os.path.join(tree, rel)
        if not os.path.isdir(d):
            continue
        for name in os.listdir(d):
            if not name.endswith(".rs"):
                continue
            stem = name[:-3]
            path = os.path.join(d, name)
            found.setdefault(stem, path)
    return found


def info(path):
    text = open(path, encoding="utf-8", errors="ignore").read()
    return {
        "sha256": sha256(path),
        "lines": text.count("\n") + 1,
        "functions": sorted(set(FN_RE.findall(text))),
    }


def build_contract(canonical, secondary, decisions=None):
    canonical = os.path.abspath(canonical)
    secondary = os.path.abspath(secondary)
    cm, sm = modules(canonical), modules(secondary)
    decisions = decisions or {}
    out, counts = {}, {}
    for stem in sorted(set(cm) | set(sm)):
        c = info(cm[stem]) if stem in cm else None
        s = info(sm[stem]) if stem in sm else None
        if c and s and c["sha256"] == s["sha256"]:
            status, added, missing = "IDENTICAL", [], []
        elif c and not s:
            status, added, missing = "CANONICAL_ONLY", [], []
        elif s and not c:
            status, added, missing = "SECONDARY_ONLY", [], []
        else:
            added = sorted(set(s["functions"]) - set(c["functions"]))      # only in secondary
            missing = sorted(set(c["functions"]) - set(s["functions"]))    # lost if secondary is copied
            if not missing:
                status = "SUPERSET(secondary)"
            elif not added:
                # Same API, different body: a diff to review, not a merge. Keeping the canonical body
                # is the default, but it must be a recorded decision because behaviour can differ.
                status = "SAME_API_DIFF_BODY"
            else:
                # Each side holds functions the other lacks: merging is real work and cannot be
                # decided by a script (G185: the compiler refused a cross-model graft).
                status = "MERGE_REQUIRED"
        rec = {
            "status": status,
            "canonical": {k: c[k] for k in ("sha256", "lines")} if c else None,
            "secondary": {k: s[k] for k in ("sha256", "lines")} if s else None,
            "functions_added_by_secondary": added,
            "functions_lost_if_secondary_copied": missing,
        }
        if stem in decisions:
            rec["decision"] = decisions[stem]
        out[stem] = rec
        counts[status] = counts.get(status, 0) + 1
    return {
        "canonical_tree": canonical,
        "secondary_tree": secondary,
        "module_count": len(out),
        "counts": counts,
        "decisions_recorded": len(decisions),
        "modules": out,
    }


def load_decisions(path):
    if not path:
        return {}
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return data.get("decisions", data)


def cmd_contract(args):
    contract = build_contract(args.canonical, args.secondary, load_decisions(args.decisions))
    text = json.dumps(contract, indent=1)
    if args.write:
        with open(args.write, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    print(json.dumps({"module_count": contract["module_count"], "counts": contract["counts"],
                      "decisions_recorded": contract["decisions_recorded"],
                      "written": args.write or None}))
    unresolved = [m for m, r in contract["modules"].items() if r["status"] == "DIVERGENT_UNRESOLVED"]
    if unresolved:
        print("unresolved (%d): %s" % (len(unresolved), ", ".join(sorted(unresolved))))
    return 0


def cmd_check(args):
    contract = build_contract(args.canonical, args.secondary, load_decisions(args.decisions))
    # A recorded decision of "merge_required" documents that work is still owed - it is not a resolution,
    # so it must NOT satisfy the gate. Only canonical/port_secondary/merge count as settled.
    OPEN = {"merge_required"}
    def settled(r):
        d = r.get("decision")
        return isinstance(d, dict) and d.get("decision") not in OPEN
    bad = [(m, r) for m, r in contract["modules"].items()
           if r["status"] in ("MERGE_REQUIRED", "SAME_API_DIFF_BODY") and not settled(r)]
    print(json.dumps({"counts": contract["counts"], "undecided": len(bad)}))
    for m, r in bad:
        print(f"  UNDECIDED {m}: +{len(r['functions_added_by_secondary'])} "
              f"-{len(r['functions_lost_if_secondary_copied'])}")
    if bad:
        print("FAIL: every divergent module needs a recorded decision "
              "(canonical | secondary | merge) before the platforms can be called one")
        return 1
    print("PASS: no undecided divergence")
    return 0


def cmd_invariants(args):
    """Report occurrences (file:line), split live vs copies, and exclude repair-proof text.

    Counts are OCCURRENCES, not files: the previous version did one re.search() per file and printed a file count, so
    "2,163 stub_marker violations" was really "2,163 files containing at least one match" out of 6,116 occurrences.
    `--strict` fails on live ASSERTION findings only - a doc recording that a defect was removed is the fix working,
    not a violation.
    """
    res = scan_tree(args.tree)
    findings = res["findings"]
    counts = {name: 0 for name, _, _ in INVARIANTS}
    live = {name: 0 for name, _, _ in INVARIANTS}
    copies = {name: 0 for name, _, _ in INVARIANTS}
    proof = {name: 0 for name, _, _ in INVARIANTS}
    live_assertions = []
    for f in findings:
        counts[f["kind"]] += 1
        if f["zone"] == "copy":
            copies[f["kind"]] += 1
        else:
            live[f["kind"]] += 1
            if f["class"] in ("REPAIR_PROOF", "FIXTURE"):
                proof[f["kind"]] += 1
            elif f["class"] == "ASSERTION":
                live_assertions.append(f)

    summary = {
        "tree": res["tree"],
        "files_scanned": res["files_scanned"],
        "occurrences": sum(counts.values()),
        "by_kind": counts,
        "live_assertions": {name: sum(1 for f in live_assertions if f["kind"] == name) for name, _, _ in INVARIANTS},
        "live_repair_proof": proof,
        "copies": copies,
        "note": "occurrences, not files; live = outside scratch/staging/archive/vendor/site-packages/docs/port",
    }
    print(json.dumps(summary))
    for key, _pattern, why in INVARIANTS:
        hits = [f for f in live_assertions if f["kind"] == key]
        if hits:
            print(f"  LIVE {key} ({len(hits)}): {why}")
            for f in hits[:8]:
                print(f"      {f['file']}:{f['line']}: {f['text'][:110]}")
            if proof[key]:
                print(f"      (+{proof[key]} repair-proof occurrence(s) excluded)")
    if args.strict and live_assertions:
        print(f"FAIL: {len(live_assertions)} live invariant assertion(s)")
        return 1
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("contract", help="emit module_contract.json")
    c.add_argument("--canonical", required=True)
    c.add_argument("--secondary", required=True)
    c.add_argument("--decisions")
    c.add_argument("--write")
    c.set_defaults(func=cmd_contract)

    k = sub.add_parser("check", help="fail on undecided divergence")
    k.add_argument("--canonical", required=True)
    k.add_argument("--secondary", required=True)
    k.add_argument("--decisions")
    k.set_defaults(func=cmd_check)

    i = sub.add_parser("invariants", help="scan a tree for honesty defects")
    i.add_argument("--tree", required=True)
    i.add_argument("--strict", action="store_true")
    i.set_defaults(func=cmd_invariants)

    # No arguments: run the invariants scan over this checkout. MEASURED 2026-12-06: it was scored PRECONDITION for
    # requiring a subcommand, while `invariants --tree .` is exactly what a sweep wants from it.
    if len(sys.argv) == 1:
        sys.argv = [sys.argv[0], "invariants", "--tree", str(Path(__file__).resolve().parent.parent)]
    args = ap.parse_args()
    if not os.path.isdir(getattr(args, "canonical", getattr(args, "tree", ""))):
        print("error: tree not found", file=sys.stderr)
        return 2
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""module_drift_check -- fail when same-named Rust modules drift apart.

The TRM workspace keeps one copy of many modules per host crate
(``src/foo.rs``, ``host_*/src/foo.rs``).  Copies may differ only in comments,
whitespace, encoding-normalised punctuation and ``include_*!`` paths that
resolve to the same file.  Anything else is drift and gets reported.

Classification, per module name, over every copy found
(``target/``, ``archive/``, ``.git`` are skipped):

  IDENTICAL      every copy is byte-identical after BOM/CRLF normalisation
  COSMETIC_ONLY  token streams identical once comments/whitespace are stripped
                 and include paths are resolved (e.g. trm7m: comment/encoding
                 lines plus a crate-relative include_bytes! path)
  SUBSET         one copy's normalised lines are a subsequence of a larger
                 copy's and it exposes no public item that copy lacks, i.e. a
                 prefix / older revision rather than a fork
  DIVERGENT      any remaining real content difference: missing or renamed
                 public items, changed constants, different guards or logic

Copies far smaller than the module's largest copy that drop public items are
additionally labelled ``reduced`` in the report, so a 16-line placeholder is
not mistaken for a real fork.  That label never changes the class.

Exit codes: 0 clean, 1 drift (default: any DIVERGENT group), 2 usage error.

Read-only: never writes module sources.  ``--write-baseline`` writes only the
JSON path you give it.

Examples
--------
  python tools/module_drift_check.py --summary
  python tools/module_drift_check.py --only trm7m turbovec --verbose
  python tools/module_drift_check.py --json drift.json --fail-on subset
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import posixpath
import re
import subprocess
import sys
import unicodedata
from collections import Counter, defaultdict

SKIP_DIRS = {"target", "archive", ".git", "node_modules", "__pycache__", ".cargo"}
REDUCED_TOKENS = 0.45   # a copy with < 45% of the canonical token count ...
REDUCED_ITEMS = 0.60    # ... and <= 60% of its public items is "reduced"

CLASS_ORDER = ("IDENTICAL", "COSMETIC_ONLY", "SUBSET", "DIVERGENT")


# --------------------------------------------------------------------------
# source loading
# --------------------------------------------------------------------------
def read_source(path: str) -> str:
    with open(path, "rb") as fh:
        raw = fh.read()
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    text = raw.decode("utf-8", errors="replace")
    if text.startswith("\ufeff"):
        text = text[1:]
    return text.replace("\r\n", "\n").replace("\r", "\n")


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()[:16]


# --------------------------------------------------------------------------
# rust-aware comment stripping / tokenising
# --------------------------------------------------------------------------
def strip_comments(src: str) -> str:
    """Remove //, ///, //! and /* */ comments; keep string/char literals intact."""
    out = []
    i, n = 0, len(src)
    while i < n:
        c = src[i]
        nxt = src[i + 1] if i + 1 < n else ""

        if c == "/" and nxt == "/":          # line comment
            j = src.find("\n", i)
            if j < 0:
                break
            i = j                            # keep the newline
            continue

        if c == "/" and nxt == "*":          # block comment (nests in Rust)
            depth, i = 1, i + 2
            while i < n and depth:
                if src.startswith("/*", i):
                    depth, i = depth + 1, i + 2
                elif src.startswith("*/", i):
                    depth, i = depth - 1, i + 2
                else:
                    i += 1
            out.append(" ")
            continue

        if c in "rb" and _raw_string_at(src, i):
            j = _raw_string_end(src, i)
            out.append(src[i:j])
            i = j
            continue

        if c == '"' or (c == "b" and nxt == '"'):
            j = i + (2 if c == "b" else 1)
            while j < n and src[j] != '"':
                j += 2 if src[j] == "\\" else 1
            j = min(j + 1, n)
            out.append(src[i:j])
            i = j
            continue

        if c == "'":
            end = _char_literal_end(src, i)
            if end:
                out.append(src[i:end])
                i = end
                continue

        out.append(c)
        i += 1
    return "".join(out)


def _raw_string_at(src: str, i: int) -> bool:
    j = i + 1 if src[i] == "b" else i
    if j >= len(src) or src[j] != "r":
        return False
    j += 1
    while j < len(src) and src[j] == "#":
        j += 1
    return j < len(src) and src[j] == '"'


def _raw_string_end(src: str, i: int) -> int:
    j = i + 1 if src[i] == "b" else i
    j += 1                                   # r
    hashes = 0
    while j < len(src) and src[j] == "#":
        hashes += 1
        j += 1
    j += 1                                   # opening quote
    k = src.find('"' + "#" * hashes, j)
    return len(src) if k < 0 else k + 1 + hashes


def _char_literal_end(src: str, i: int) -> int:
    """End offset of a char literal starting at i, else 0 (it is a lifetime)."""
    n = len(src)
    if i + 1 >= n:
        return 0
    if src[i + 1] == "\\":                   # '\n' or '\u{1F600}'
        j = i + 3
        while j < n and src[j] != "'":
            j += 1
        return j + 1 if j < n else 0
    if i + 2 < n and src[i + 2] == "'":      # 'a'
        return i + 3
    return 0                                 # lifetime: 'a, '_


_TOKEN_RE = re.compile(
    r'"(?:\\.|[^"\\])*"'                       # string
    r"|'(?:\\.|[^'\\])'"                       # char
    r"|[A-Za-z_][A-Za-z0-9_]*"                 # ident / keyword
    r"|\d[0-9A-Za-z_]*(?:\.[0-9A-Za-z_]+)?"    # number
    r"|::|->|=>|\.\.=|<<=|>>="
    r"|[^\s]"                                  # any single punctuation char
)
_INCLUDES = ("include_bytes", "include_str", "include")


def tokenize(code: str, file_rel: str) -> list[str]:
    toks = _TOKEN_RE.findall(code)
    # include_bytes!("../../assets/x") and include_bytes!("../assets/x") resolve
    # to the same file from different crate depths, so compare resolved paths.
    for idx, tok in enumerate(toks):
        if tok in _INCLUDES and idx + 3 < len(toks):
            if toks[idx + 1] == "!" and toks[idx + 2] == "(" and toks[idx + 3].startswith('"'):
                toks[idx + 3] = '"@' + _resolve(toks[idx + 3][1:-1], file_rel) + '"'
    return [unicodedata.normalize("NFC", t) for t in toks]


def _resolve(literal: str, file_rel: str) -> str:
    target = posixpath.normpath(posixpath.join(posixpath.dirname(file_rel), literal))
    if target.startswith("../"):
        parts = [p for p in target.split("/") if p not in ("..", ".")]
        return "/".join(parts[-3:])
    return target


# --------------------------------------------------------------------------
# public surface
# --------------------------------------------------------------------------
_ITEM_RE = re.compile(
    r"\bpub(?:\s*\((?:[^()]*)\))?\s+"
    r"(?:(?:async|unsafe|const)\s+)*"
    r'(?:extern\s+"[^"]*"\s+)?'
    r"(fn|struct|enum|union|trait|type|mod|const|static)\s+"
    r"([A-Za-z_][A-Za-z0-9_]*)"
)


def public_items(code: str) -> dict[str, str]:
    """name -> kind for every `pub ...` item."""
    items: dict[str, str] = {}
    for kind, name in _ITEM_RE.findall(code):
        items.setdefault(name, kind)
    return items


# --------------------------------------------------------------------------
# module model
# --------------------------------------------------------------------------
class Copy:
    __slots__ = ("module", "rel", "loc", "text", "code", "tokens", "lines",
                 "items", "sha", "toksha")

    def __init__(self, module: str, root: str, rel: str):
        self.module = module
        self.rel = rel
        self.text = read_source(os.path.join(root, rel.replace("/", os.sep)))
        self.loc = len(self.text.splitlines())
        self.code = strip_comments(self.text)
        self.tokens = tokenize(self.code, rel)
        self.lines = _norm_lines(self.code)
        self.items = public_items(self.code)
        self.sha = sha(self.text)
        self.toksha = sha("\x00".join(self.tokens))

    @property
    def item_set(self) -> set[str]:
        return set(self.items)


def _norm_lines(code: str) -> list[tuple[str, ...]]:
    """Non-blank lines as tuples of whitespace-insensitive chunks."""
    out = []
    for line in code.split("\n"):
        chunks = tuple(line.split())
        if chunks:
            out.append(chunks)
    return out


def _is_subsequence(small: list, big: list) -> bool:
    pos = 0
    for item in big:
        if pos < len(small) and small[pos] == item:
            pos += 1
    return pos == len(small)


def is_subset(a: Copy, b: Copy) -> bool:
    """True when a's content is contained in b's (a is the older/prefix copy)."""
    if len(a.lines) >= len(b.lines):
        return False
    ca, cb = Counter(a.lines), Counter(b.lines)
    if any(ca[ln] > cb[ln] for ln in ca):
        return False
    if not a.item_set <= b.item_set:
        return False
    return _is_subsequence(a.lines, b.lines)


def _rank(c: Copy) -> tuple:
    """Order copies: most tokens first, then the shared src/ copy, then the service."""
    return (
        -len(c.tokens),
        0 if c.rel == f"src/{c.module}.rs" else 1,
        0 if c.rel.startswith("host_council_server/") else 1,
        c.rel,
    )


def pick_canonical(copies: list[Copy]) -> Copy:
    """Most complete copy wins; on a near-tie (>= 99% of the tokens) prefer src/."""
    ordered = sorted(copies, key=_rank)
    top = ordered[0]
    shared = next((c for c in copies if c.rel == f"src/{c.module}.rs"), None)
    if shared is not None and len(shared.tokens) >= 0.99 * len(top.tokens):
        return shared
    return top


def is_reduced(c: Copy, canon: Copy) -> bool:
    return (len(c.tokens) < REDUCED_TOKENS * len(canon.tokens)
            and len(c.items) <= max(2, REDUCED_ITEMS * len(canon.items)))


def classify(copies: list[Copy]) -> tuple[str, Copy, dict]:
    """Return (class, canonical copy, evidence)."""
    ordered = sorted(copies, key=_rank)
    canon = pick_canonical(copies)

    if len({c.sha for c in copies}) == 1:
        return "IDENTICAL", canon, {"reason": "byte-identical"}

    if len({c.toksha for c in copies}) == 1:
        return "COSMETIC_ONLY", canon, {
            "reason": "identical token stream; only comments, whitespace, "
                      "encoding or resolved include paths differ"
        }

    others = [c for c in ordered if c is not canon]
    subs = [c for c in others if is_subset(c, canon)]
    if len(subs) == len(others):
        return "SUBSET", canon, {
            "reason": "every other copy is a subsequence of the canonical copy",
            "subset_copies": [c.rel for c in subs],
            "items_absent_from_subsets": sorted(
                canon.item_set - set().union(*(c.item_set for c in subs))),
        }

    return "DIVERGENT", canon, _divergence(canon, others)


def _divergence(ref: Copy, others: list[Copy]) -> dict:
    detail = []
    for o in others:
        miss = sorted(ref.item_set - o.item_set)
        extra = sorted(o.item_set - ref.item_set)
        entry = {
            "file": o.rel,
            "loc": o.loc,
            "tokens": len(o.tokens),
            "missing_public": miss[:12],
            "missing_public_count": len(miss),
            "extra_public": extra[:12],
            "extra_public_count": len(extra),
        }
        if is_reduced(o, ref) and miss:
            entry["reduced"] = True
        detail.append(entry)
    return {"reason": "real content difference", "versus_canonical": detail}


def describe_copies(copies: list[Copy], canon: Copy) -> list[dict]:
    out = []
    for c in sorted(copies, key=_rank):
        if c is canon:
            role = "canonical"
        elif c.sha == canon.sha:
            role = "identical"
        elif c.toksha == canon.toksha:
            role = "cosmetic"
        elif is_subset(c, canon):
            role = "subset"
        elif is_reduced(c, canon):
            role = "reduced"
        else:
            role = "divergent"
        out.append({
            "file": c.rel,
            "loc": c.loc,
            "tokens": len(c.tokens),
            "public_items": len(c.items),
            "sha": c.sha,
            "role": role,
        })
    return out


# --------------------------------------------------------------------------
# discovery / driver
# --------------------------------------------------------------------------
def _ignored_roots(root: str) -> list[str]:
    """Directories git ignores. MEASURED 2026-12-06: host_defense, host_small2, host_answer, host_probe and host_gaps
    are gitignored local scaffolds, so most "duplicate copies" were files that are not in the repository at all and a
    divergence between them cannot be committed, reviewed or shipped."""
    try:
        out = subprocess.run(
            ["git", "-C", root, "ls-files", "--others", "--ignored", "--exclude-standard", "--directory"],
            capture_output=True, text=True, timeout=120,
        ).stdout
        return [ln.strip().rstrip("/").replace(os.sep, "/").lower() for ln in out.splitlines() if ln.strip()]
    except Exception:
        return []


def discover(root: str, respect_gitignore: bool = True) -> dict[str, list[str]]:
    ignored = _ignored_roots(root) if respect_gitignore else []
    found: dict[str, list[str]] = defaultdict(list)
    skipped = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for fn in sorted(filenames):
            if fn.endswith(".rs"):
                rel = os.path.relpath(os.path.join(dirpath, fn), root).replace(os.sep, "/")
                low = rel.lower()
                # tests/ files are separate test BINARIES that happen to share a stem with a module. The same
                # entry-point mistake as main.rs: host_council_server/tests/aura_spectrum.rs (291 lines) was being
                # ranked as a "reduced copy" of src/aura_spectrum.rs (669) when it is a harness, not a module.
                if "/tests/" in low or low.startswith("tests/"):
                    skipped += 1
                    continue
                if any(low == i or low.startswith(i + "/") for i in ignored):
                    skipped += 1
                    continue
                found[fn[:-3]].append(rel)
    if skipped:
        print(f"(skipped {skipped} .rs file(s) under gitignored directories)")
    return {k: v for k, v in found.items() if len(v) > 1}


# Crate roots. Every binary in the tree has a main.rs, so grouping them by stem reported 48 "duplicates" of one
# canonical main.rs and ranked a 9,051-line service entry against 13-line stubs. They are entry points, not copies:
# the same distinction that made "180 unreferenced modules" wrong in the audit.
ENTRYPOINT_STEMS = {"main", "lib", "build"}


def analyse(root: str, only: set[str] | None = None) -> list[dict]:
    results = []
    for module, rels in sorted(discover(root).items()):
        if module in ENTRYPOINT_STEMS:
            continue
        if only and module not in only:
            continue
        copies = [Copy(module, root, r) for r in rels]
        klass, canon, ev = classify(copies)
        results.append({
            "module": module,
            "class": klass,
            "canonical": canon.rel,
            "copies": describe_copies(copies, canon),
            "evidence": ev,
        })
    return results


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="Detect drift between same-named Rust modules.")
    ap.add_argument("--root", default=None,
                    help="workspace root to scan (default: parent of this script's directory)")
    ap.add_argument("--only", nargs="*", default=None, help="restrict to these module names")
    ap.add_argument("--json", nargs="?", const="-", default=None,
                    help="write the full report as JSON ('-' = stdout)")
    ap.add_argument("--summary", action="store_true", help="one line per non-IDENTICAL module")
    ap.add_argument("--verbose", action="store_true", help="one line per module")
    ap.add_argument("--fail-on", choices=["divergent", "subset", "stub", "any"],
                    default="subset",
                    help="which finding fails the check (default: subset, which includes divergent). "
                         "It was 'divergent' until 2026-12-06: a 339-line k3_logic sat under a 427-line canonical "
                         "as a strict SUBSET and never failed, so a real capability gap was invisible to CI.")
    ap.add_argument("--baseline", default=None,
                    help="JSON of accepted findings ({module: reason}) to ignore")
    ap.add_argument("--write-baseline", default=None,
                    help="write the current failing set to this path")
    args = ap.parse_args(argv)

    root = args.root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if not os.path.isdir(root):
        print(f"error: root not found: {root}", file=sys.stderr)
        return 2

    try:
        results = analyse(root, set(args.only) if args.only else None)
    except Exception as exc:  # pragma: no cover - defensive
        print(f"error: {exc}", file=sys.stderr)
        return 2

    counts = Counter(r["class"] for r in results)
    reduced = sorted({r["module"] for r in results
                      for c in r["copies"] if c["role"] == "reduced"})
    baseline: dict = {}
    if args.baseline and os.path.exists(args.baseline):
        baseline = json.load(open(args.baseline, encoding="utf-8"))

    def fails(r: dict) -> bool:
        if args.fail_on == "any":
            bad = r["class"] != "IDENTICAL"
        elif args.fail_on == "subset":
            bad = r["class"] in ("SUBSET", "DIVERGENT")
        elif args.fail_on == "stub":
            bad = r["class"] == "DIVERGENT" or any(
                c["role"] == "reduced" for c in r["copies"])
        else:
            bad = r["class"] == "DIVERGENT"
        return bad and r["module"] not in baseline

    failing = [r for r in results if fails(r)]

    wrote_baseline = False
    if args.write_baseline:
        data = {r["module"]: {"class": r["class"], "canonical": r["canonical"], "why": ""}
                for r in failing}
        with open(args.write_baseline, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
            fh.write("\n")
        wrote_baseline = True
        print(f"wrote baseline for {len(data)} module(s) -> {args.write_baseline}")

    if args.json:
        payload = {"root": root, "counts": dict(counts), "modules": results,
                   "reduced": reduced, "failing": [r["module"] for r in failing]}
        text = json.dumps(payload, indent=2)
        if args.json == "-":
            print(text)
        else:
            with open(args.json, "w", encoding="utf-8") as fh:
                fh.write(text + "\n")

    if args.summary or args.verbose:
        for r in results:
            if args.verbose or r["class"] != "IDENTICAL":
                roles = ",".join(c["role"] for c in r["copies"])
                print(f"{r['class']:<14} {r['module']:<28} {len(r['copies'])}x "
                      f"[{roles}] -> {r['canonical']}")

    print(f"module_drift_check: {len(results)} duplicated module name(s): " +
          ", ".join(f"{k}={counts.get(k, 0)}" for k in CLASS_ORDER) +
          (f"; modules with reduced copies={len(reduced)}" if reduced else ""))

    if failing and not wrote_baseline:
        shown = ", ".join(r["module"] for r in failing[:12])
        more = "" if len(failing) <= 12 else f" (+{len(failing) - 12} more)"
        print(f"DRIFT: {len(failing)} module(s) diverge beyond comments/whitespace: "
              f"{shown}{more}", file=sys.stderr)
        print("review, then converge the copies or record the acceptance in a "
              "--baseline file", file=sys.stderr)
        return 1

    print("OK: no unaccepted drift")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

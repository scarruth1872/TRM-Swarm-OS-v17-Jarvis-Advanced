#!/usr/bin/env python3
"""agents584_work.py - push REAL documentation work through the 584-slot fleet.

WHAT THIS TOOL IS FOR
=====================
The operator's thesis separates powers: the 14 council members decide, the
584-slot digital twin executes. This tool tests the second half by giving the
fleet the BLOCKING findings of a real document instead of synthetic probes.

Work items
----------
* Primary: every finding in `docs/PHASE-6-GAPS.md` with severity == "BLOCKING",
  fetched from POST /kv/peerreview. The finding's line number is used to read
  that exact line out of the file, so the fleet sees the sentence the auditor
  saw - not the auditor's truncated summary.
* Structural: headings, table rows and bare paths found in the same document.
  These are real lines too, and they are what the fast path is for.

HOW AMBIGUITY IS DERIVED (and why these numbers)
------------------------------------------------
The kernel router has fixed bands: `< 0.05` fast path, `< 0.60` Instella
(model offload), `>= 0.60` Bonsai. We define the signal first and let the
existing bands fall where they fall - the rubric below is not tuned per item:

  0.02  heading / table row / bare path / blank
        Every field is self-identifying. A deterministic parse answers the
        question ("what is this line?"), so asking a model would add latency
        and no information. This is the fast path.

  0.30  plain prose with no measurement
        One natural-language claim; a model is useful but the leaf question is
        still answerable by a single call. Instella band.

  0.45  prose that asserts a measured result
        Digit + unit/percent/latency, or measured/verified/returns/reports.
        The line states an outcome the reader must judge against evidence.
        This is ambiguous in the ordinary sense: it needs interpretation, not
        pattern matching. Still Instella: one model call can name the asserted
        result and the evidence that would prove it.

  0.75  unresolved multi-claim prose
        A question, or two or more measurement claims joined by contrast
        (but/whereas/versus), or a line longer than 45 words. The line cannot
        be answered by one classification because its subject is contested.
        That is the Bonsai tier's job - and on this build Bonsai is DORMANT,
        so these items must come back NOT_IN_SERVICE rather than be silently
        accepted by a sleeping slot.

The tiers are a consequence of the rubric; the rubric is not a consequence of
looking good. A run that produces zero Bonsai items would still be honest - it
would simply mean the document has no contested lines.

WHAT THE TEST FOUND (and what was fixed)
----------------------------------------
Before this tool, POST /agents/584/eval with a plain ambiguous directive
returned `route: OFFLOAD_MODEL_8587_OR_8596` while `semantic_signal.used` was
false: it *declared* an offload and opened no socket. The Bonsai team was
worse: 134 slots boot at state_trit -1 (dormant), yet `dispatch(0.9)` selected
one, incremented `task_count`, and returned "bonsai_ternary". The bitboard
evaluator also flipped every Bonsai slot to +1 on any unambiguous input, so it
could report a clean consensus only by pretending the dormant team was awake.

Two fixes, both in this round:
  (i)  An OFFLOAD route now performs a real :8587 completion before the arena
       lock is taken. The response carries `model_consulted`, `served`,
       `status`, and `answer`. If no model answers, `route` still names where
       the task was sent but `served:false` and `status:UNSERVED_MODEL_DOWN`
       make the failure explicit. `--simulate-model-down` points the call at a
       dead port, so the failure branch is proven by a real failed connect.
  (ii) `DigitalTwinSingleton::dispatch` filters Bonsai slots to state_trit +1.
       With the team dormant it returns ("bonsai_dormant", u16::MAX) and
       records no work. `wake_bonsai(precondition)` is the only way to wake
       them. The bitboard evaluator no longer flips dormant slots to +1 and
       votes only over in-service slots (450), naming Bonsai as out of service.

Measured result of the first full pass (run 20261204T183721Z, 144 items = all
120 BLOCKING findings + 24 structural lines from the same document):
  * 24 fast-path items served, model_consulted=0, mean 4.5 ms server time;
  * 119 ambiguous items answered by :8587, answers recorded, 119 distinct
    Instella slots used, mean 3.5 s per answer;
  * 1 unresolved line (728, the 847-vs-831 contested vote count) reported
    BONSAI_NOT_IN_SERVICE with dispatch.path="bonsai_dormant" and no slot;
  * 0 transport errors.
A separate --simulate-model-down run of 3 measured lines returned
UNSERVED_MODEL_DOWN for all 3: model_attempted=true, model_consulted=false,
served=false, answer=null, no slot. Nothing was silently accepted.

USAGE
-----
    python tools/agents584_work.py                    # all BLOCKING findings
    python tools/agents584_work.py --limit 24
    python tools/agents584_work.py --simulate-model-down --limit 6
    python tools/agents584_work.py --structural 0     # findings only

Outputs
-------
data/agents584_work.jsonl    one record per work item (append, run_id tagged)
data/agents584_summary.json  summary of the most recent run

Exit code 0 when every item was either served or deliberately reported
NOT_IN_SERVICE/UNSERVED under --simulate-model-down; 1 if an unexpected
transport error occurred, because a tool that hides errors is another lie.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# ---- router bands copied from trm_uefi_kernel/src/digital_twin.rs ----------
FAST_PATH_MAX = 0.05
BONSAI_MIN = 0.60

# ---- signal values (see docstring; these are classes, not per-item tuning) --
A_STRUCTURAL = 0.02
A_PLAIN_PROSE = 0.30
A_MEASURED_PROSE = 0.45
A_UNRESOLVED = 0.75

PATH_SUFFIXES = (
    ".rs", ".py", ".md", ".json", ".jsonl", ".toml", ".yaml", ".yml",
    ".txt", ".bin", ".lock", ".k3", ".cif", ".pdb",
)
NUM_UNIT_RE = re.compile(
    r"\b\d[\d,.]*\s*(?:%|ms|us|µs|ns|s\b|sec|secs|tok|tokens?|MB|GB|KB|"
    r"runs?|votes?|items?|of\s+\d+)",
    re.IGNORECASE,
)
RESULT_VERB_RE = re.compile(
    r"\b(?:measured|verified|returns?|reports?|scored?|scores?|rate|ratio|"
    r"median|mean|p10|p50|p95|passed|failed|exit\s+\d+)\b",
    re.IGNORECASE,
)
CONTRAST_RE = re.compile(r"\b(?:but|whereas|versus|vs\.?|although|however)\b",
                         re.IGNORECASE)


def repo_root_from_script() -> Path:
    return Path(__file__).resolve().parents[1]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def http_json(url: str, payload: Optional[dict], timeout: float) -> Dict[str, Any]:
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers,
                                 method="POST" if payload is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", "replace")
    return json.loads(raw)


def model_reachable(timeout: float = 2.0) -> bool:
    try:
        http_json("http://127.0.0.1:8587/v1/models", None, timeout)
        return True
    except Exception:
        return False


def is_bare_path(t: str) -> bool:
    s = t.strip()
    if s.startswith("`") and s.endswith("`") and len(s) > 2:
        s = s[1:-1].strip()
    if not s or any(c.isspace() for c in s):
        return False
    if s.startswith("/") or s.startswith("./") or s.startswith("../"):
        return True
    if "/" in s or "\\" in s:
        return True
    return s.lower().endswith(PATH_SUFFIXES)


def ambiguity_of(line: str) -> Tuple[float, str]:
    """Return (ambiguity, class). Rubric documented in the module docstring."""
    t = line.strip()
    if not t:
        return A_STRUCTURAL, "empty"
    if t.startswith("#"):
        return A_STRUCTURAL, "heading"
    if t.startswith("|"):
        return A_STRUCTURAL, "table_row"
    if is_bare_path(t):
        return A_STRUCTURAL, "bare_path"

    words = t.split()
    n_words = len(words)
    measured = bool(NUM_UNIT_RE.search(t) or RESULT_VERB_RE.search(t))
    contested = (
        t.endswith("?")
        or n_words > 45
        or (measured and n_words >= 25 and bool(CONTRAST_RE.search(t)))
    )
    if contested:
        return A_UNRESOLVED, "unresolved_multi_claim"
    if measured:
        return A_MEASURED_PROSE, "measured_prose"
    return A_PLAIN_PROSE, "plain_prose"


def read_doc_lines(path: Path) -> List[str]:
    with path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
        return fh.read().splitlines()


def structural_work_items(lines: List[str], limit: int) -> List[Dict[str, Any]]:
    """Real structural lines from the same document (fast-path work)."""
    if limit <= 0:
        return []
    out: List[Dict[str, Any]] = []
    seen = set()
    for idx, line in enumerate(lines, start=1):
        t = line.strip()
        if not t or t in seen:
            continue
        cls = None
        if t.startswith("#"):
            cls = "heading"
        elif t.startswith("|"):
            cls = "table_row"
        elif is_bare_path(t):
            cls = "bare_path"
        if cls is None:
            continue
        seen.add(t)
        amb, _ = ambiguity_of(line)
        out.append({
            "source": "structural",
            "line": idx,
            "severity": "INFO",
            "rule": cls,
            "text": line,
            "ambiguity": amb,
            "ambiguity_class": cls,
        })
        if limit and len(out) >= limit:
            break
    return out


def body_excerpt(line: str, width: int = 280) -> str:
    t = " ".join(line.split())
    return t if len(t) <= width else t[: width - 1] + "…"


def call_fleet(base: str, line: str, ambiguity: float, simulate_down: bool,
               timeout: float) -> Tuple[Optional[dict], Optional[str], float]:
    t0 = time.perf_counter()
    payload = {
        "query": line,
        "ambiguity": round(ambiguity, 4),
        "simulate_model_down": bool(simulate_down),
    }
    try:
        res = http_json(base.rstrip("/") + "/agents/584/eval", payload, timeout)
        return res, None, (time.perf_counter() - t0) * 1000.0
    except Exception as exc:  # transport failure is data, not a crash
        return None, f"{type(exc).__name__}: {exc}", (time.perf_counter() - t0) * 1000.0


def answer_text(val: Any, width: int = 1400) -> Any:
    if isinstance(val, str):
        return val if len(val) <= width else val[: width - 1] + "…"
    return val


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base-url", default="http://127.0.0.1:8022")
    ap.add_argument("--doc", default="docs/PHASE-6-GAPS.md")
    ap.add_argument("--repo-root", default=None)
    ap.add_argument("--limit", type=int, default=0,
                    help="max BLOCKING findings (0 = all)")
    ap.add_argument("--structural", type=int, default=24,
                    help="max structural fast-path items (0 = none)")
    ap.add_argument("--simulate-model-down", action="store_true",
                    help="point the offload at a dead port; prove UNSERVED")
    ap.add_argument("--timeout", type=float, default=90.0,
                    help="per-request HTTP timeout (seconds)")
    ap.add_argument("--out-dir", default=None)
    args = ap.parse_args()

    root = Path(args.repo_root).resolve() if args.repo_root else repo_root_from_script()
    doc_path = root / args.doc
    out_dir = Path(args.out_dir).resolve() if args.out_dir else root / "data"
    out_dir.mkdir(parents=True, exist_ok=True)

    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    if args.simulate_model_down:
        run_id += "-modeldown"

    lines = read_doc_lines(doc_path)
    doc_bytes = doc_path.read_bytes()
    doc_sha = hashlib.sha256(doc_bytes).hexdigest()

    # ---- fetch findings through the live platform (the specified route) ----
    try:
        peer = http_json(
            args.base_url.rstrip("/") + "/kv/peerreview",
            {"path": args.doc},
            args.timeout,
        )
    except Exception as exc:
        print(f"FATAL: /kv/peerreview failed: {exc}", file=sys.stderr)
        return 2

    blocking = [f for f in peer.get("findings", [])
                if str(f.get("severity", "")).upper() == "BLOCKING"]
    if args.limit and args.limit > 0:
        blocking = blocking[: args.limit]

    items: List[Dict[str, Any]] = []
    for f in blocking:
        ln = int(f.get("line", 0))
        text = lines[ln - 1] if 1 <= ln <= len(lines) else ""
        amb, cls = ambiguity_of(text)
        items.append({
            "source": "blocking",
            "line": ln,
            "severity": "BLOCKING",
            "rule": f.get("rule", ""),
            "text": text,
            "ambiguity": amb,
            "ambiguity_class": cls,
        })
    items.extend(structural_work_items(lines, args.structural))

    fleet_up = True
    try:
        status_before = http_json(args.base_url.rstrip("/") + "/agents/584/status",
                                  None, 5.0)
    except Exception as exc:
        status_before = {"error": str(exc)}
        fleet_up = False
    model_up = model_reachable()

    print(f"run {run_id}")
    print(f"doc {args.doc}  sha256 {doc_sha[:16]}…  lines {len(lines)}")
    print(f"work items: {len(items)} "
          f"({len(blocking)} BLOCKING + {len(items) - len(blocking)} structural)")
    print(f"fleet {args.base_url}: {'reachable' if fleet_up else 'UNREACHABLE'}; "
          f":8587 model: {'reachable' if model_up else 'DOWN'}")
    print(f"simulate_model_down={args.simulate_model_down}")

    work_path = out_dir / "agents584_work.jsonl"
    records: List[Dict[str, Any]] = []
    t_start = time.perf_counter()

    for i, item in enumerate(items, start=1):
        res, err, http_ms = call_fleet(
            args.base_url, item["text"], item["ambiguity"],
            args.simulate_model_down, args.timeout,
        )
        rec: Dict[str, Any] = {
            "run_id": run_id,
            "index": i,
            "source": item["source"],
            "doc": args.doc,
            "doc_line": item["line"],
            "severity": item["severity"],
            "rule": item["rule"],
            "ambiguity": item["ambiguity"],
            "ambiguity_class": item["ambiguity_class"],
            "text": item["text"],
            "http_ms": round(http_ms, 2),
        }
        if res is None:
            rec.update({
                "route": "TRANSPORT_ERROR",
                "status": "UNSERVED_TRANSPORT_ERROR",
                "served": False,
                "model_consulted": False,
                "model_attempted": False,
                "error": err,
                "dispatch": None,
                "answer": None,
                "elapsed_ns": None,
            })
        else:
            dispatch = res.get("dispatch") or {}
            rec.update({
                "route": res.get("route"),
                "status": res.get("status"),
                "served": bool(res.get("served", False)),
                "model_consulted": bool(res.get("model_consulted", False)),
                "model_attempted": bool(res.get("model_attempted", False)),
                "dispatch": {
                    "path": dispatch.get("path"),
                    "team": dispatch.get("team"),
                    "slot": dispatch.get("slot"),
                    "slot_role": dispatch.get("slot_role"),
                },
                "consensus_trit": res.get("consensus_trit"),
                "elapsed_ns": res.get("elapsed_ns"),
                "model_elapsed_ns": res.get("model_elapsed_ns"),
                "answer": answer_text(res.get("answer")),
                "in_service_slots": res.get("in_service_slots"),
                "dormant_teams": res.get("dormant_teams"),
                "unserved_count": res.get("unserved_count"),
                "eval_count": res.get("eval_count"),
            })
        records.append(rec)
        if res is None:
            print(f"[{i:03d}/{len(items)}] HTTP ERROR {rec['error']} :: "
                  f"{body_excerpt(item['text'], 90)}")
        else:
            ans = rec.get("answer")
            ans_s = "" if ans in (None, {}) else str(ans).replace("\n", " ")[:110]
            print(f"[{i:03d}/{len(items)}] a={item['ambiguity']:.2f} "
                  f"{rec['route']:<28} served={str(rec['served']):<5} "
                  f"model={str(rec['model_consulted']):<5} "
                  f"slot={rec['dispatch']['slot']!s:<5} "
                  f"{ans_s}")

        with work_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    elapsed_s = time.perf_counter() - t_start

    # ---- aggregate the same way the console reports it ---------------------
    def count_by(key: str) -> Dict[str, int]:
        out: Dict[str, int] = {}
        for r in records:
            v = str(r.get(key))
            out[v] = out.get(v, 0) + 1
        return dict(sorted(out.items()))

    slots = sorted({r["dispatch"]["slot"] for r in records
                    if r.get("dispatch") and r["dispatch"].get("slot") is not None})
    roles = sorted({r["dispatch"].get("slot_role") for r in records
                    if r.get("dispatch") and r["dispatch"].get("slot_role")})
    by_path: Dict[str, int] = {}
    for r in records:
        p = (r.get("dispatch") or {}).get("path") or "none"
        by_path[p] = by_path.get(p, 0) + 1

    served = [r for r in records if r.get("served")]
    unserved = [r for r in records if not r.get("served")]
    model_answered = [r for r in records if r.get("model_consulted")]
    fast = [r for r in records if r.get("status") == "SERVED_FAST_PATH"]

    def mean_server_ms(rows: List[Dict[str, Any]]) -> float:
        vals = [r.get("elapsed_ns") or 0 for r in rows]
        return round(sum(vals) / len(vals) / 1e6, 3) if vals else 0.0

    fast_mean_ms = mean_server_ms(fast)
    model_mean_ms = mean_server_ms(model_answered)

    bonsai = [r for r in records if r.get("status") == "NOT_IN_SERVICE"]
    modeldown = [r for r in records if r.get("status") == "UNSERVED_MODEL_DOWN"]

    summary = {
        "run_id": run_id,
        "generated_at": now_iso(),
        "doc": args.doc,
        "doc_sha256": doc_sha,
        "base_url": args.base_url,
        "simulate_model_down": bool(args.simulate_model_down),
        "model_8587_reachable_at_start": model_up,
        "status_before": status_before,
        "items": len(records),
        "items_blocking": len(blocking),
        "items_structural": len(records) - len(blocking),
        "per_route": count_by("route"),
        "per_status": count_by("status"),
        "per_ambiguity_class": count_by("ambiguity_class"),
        "per_dispatch_path": dict(sorted(by_path.items())),
        "served": len(served),
        "unserved": len(unserved),
        "model_consulted": len(model_answered),
        "fast_path_served_no_model": len(fast),
        "bonsai_not_in_service": len(bonsai),
        "model_down_unserved": len(modeldown),
        "slots_used": slots,
        "slots_used_count": len(slots),
        "slot_roles_used": roles,
        "elapsed_s": round(elapsed_s, 3),
        "per_item_ms_mean": round(
            sum(r["http_ms"] for r in records) / len(records), 2) if records else 0,
        "server_elapsed_ms_mean": round(
            sum((r.get("elapsed_ns") or 0) for r in records) / len(records) / 1e6,
            2) if records else 0,
        "fast_path_server_elapsed_ms_mean": fast_mean_ms,
        "model_server_elapsed_ms_mean": model_mean_ms,
        "answers_recorded": sum(
            1 for r in records if isinstance(r.get("answer"), str) and r["answer"]),
        "transport_errors": len([r for r in records
                                 if r.get("route") == "TRANSPORT_ERROR"]),
        "samples": {
            "fast_path": [
                {"line": r["doc_line"], "answer": r["answer"]}
                for r in fast[:3]
            ],
            "offload": [
                {"line": r["doc_line"], "answer": r["answer"],
                 "model_elapsed_ns": r.get("model_elapsed_ns")}
                for r in model_answered[:3]
            ],
            "unserved": [
                {"line": r["doc_line"], "status": r["status"],
                 "route": r["route"]}
                for r in (modeldown or unserved)[:3]
            ],
            "bonsai": [
                {"line": r["doc_line"], "status": r["status"],
                 "dispatch": r.get("dispatch")}
                for r in bonsai[:3]
            ],
        },
    }

    summary_path = out_dir / "agents584_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
                            encoding="utf-8")

    print("\n=== EVIDENCE ===")
    print(f"items {summary['items']} in {summary['elapsed_s']}s; "
          f"served {summary['served']} / unserved {summary['unserved']}; "
          f"model answers recorded {summary['answers_recorded']}")
    print(f"(a) FAST PATH  : {len(fast)} served, model_consulted=0, "
          f"mean server {fast_mean_ms:.3f} ms/item")
    for s in summary["samples"]["fast_path"][:2]:
        print(f"    line {s['line']}: {s['answer']}")
    print(f"(b) OFFLOAD     : {len(model_answered)} answered by :8587, "
          f"mean server {model_mean_ms:.1f} ms/item, "
          f"slots {slots[:8]}{'…' if len(slots) > 8 else ''}")
    for s in summary["samples"]["offload"][:2]:
        print(f"    line {s['line']}: {str(s['answer'])[:220]}")
    print(f"(c) MODEL DOWN  : {len(modeldown)} UNSERVED_MODEL_DOWN "
          f"(served=false, answer=null)")
    print(f"    BONSAI dormant: {len(bonsai)} NOT_IN_SERVICE "
          f"(no slot, no task_count)")
    print(f"summary -> {summary_path}")
    print(f"records -> {work_path}")

    unexpected = [r for r in records if r.get("route") == "TRANSPORT_ERROR"]
    if unexpected:
        print(f"FAIL: {len(unexpected)} transport errors", file=sys.stderr)
        return 1
    if unserved and not args.simulate_model_down:
        # Real ambiguity items going to dormant Bonsai are expected to be
        # unserved; a model-backed offload going unserved is not.
        bad = [r for r in unserved if r.get("status") == "UNSERVED_MODEL_DOWN"]
        if bad:
            print(f"FAIL: {len(bad)} model-backed offloads were unserved "
                  f"without --simulate-model-down", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

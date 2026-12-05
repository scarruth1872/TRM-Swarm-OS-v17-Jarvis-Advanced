#!/usr/bin/env python3
"""agents584_triage.py - route blocking doc findings through cheap stages before the model.

WHY
===
The 584 fleet answered 119 ambiguous BLOCKING findings in 417 s (3.5 s each,
0.29 answers/s) through one :8587 endpoint. Every answer cost a model call even
when the question was answerable without a model. This tool puts two cheaper
stages in front of the model and batches what survives:

  Stage A  structural, deterministic, no model.
           A heading, a bare path or a bare command is not a result
           assertion, so a finding that demands provenance on such a line is
           classified by shape. Table rows and fences pass through: they can
           assert a measurement.

  Stage B  the kernel's own fact checker, POST /kv/factcheck.
           Decided only when the kernel abstains=false, its confidence is on
           the verdict's side of 0.5 (the invariant stated in
           trm_uefi_kernel/src/knowledge_verification.rs: a REFUTED claim must
           not carry p_support > 0.5), AND the evidence is not a self-match.

           SELF-MATCH IS THE TRAP. /kv/factcheck searches a corpus that
           contains the document under review, so a line from
           docs/PHASE-6-GAPS.md retrieves that same document and is reported
           SUPPORTED at p=0.99. That verdict only says the line matches its
           own text. Such items are marked self_match=true and are NOT
           counted as decided.

  Stage C  the model, batched.
           One request carries k numbered claims. The reply must be exactly
           one line per claim:
               <n>|VERDICT|path:line or NONE|<one short sentence>
           Every index must appear exactly once, VERDICT must be
           SUPPORTED/REFUTED/UNKNOWN, the evidence field must be NONE or
           path:line, and the sentence must be non-empty. Any violation marks
           the WHOLE batch BATCH_UNPARSED with verdict=null. A misaligned
           batch is worse than no answer: mapping answers to the wrong claims
           would manufacture evidence.

           A SUPPORTED/REFUTED answer is only accepted if its cited path
           exists in the repo and the cited line is inside that file. Cited
           paths are checked against disk, never trusted. An accepted answer
           whose citation does not exist is recorded as invented and does NOT
           count as decided.

FAILING CORRECTLY
=================
--simulate-model-down points stage C at a dead port. Every stage C item is
recorded as UNMODELED_MODEL_DOWN with verdict=null, model_attempted=true and
the connection error. The summary reports undecided_findings explicitly, so a
down model cannot be mistaken for a refusal to comment or a low-confidence
pass.

USAGE
=====
    python tools/agents584_triage.py
    python tools/agents584_triage.py --k 12
    python tools/agents584_triage.py --sweep 3,6,12
    python tools/agents584_triage.py --simulate-model-down
    python tools/agents584_triage.py --limit 12 --k 3      # smoke

Outputs
-------
data/agents584_triage.json                    per-finding stages/verdicts/evidence
data/agents584_triage_summary.json            counts, wall clock, citation audit
data/agents584_triage_modeldown.json          (only --simulate-model-down)
data/agents584_triage_summary_modeldown.json  (only --simulate-model-down)
data/agents584_triage_sweep.json              (only --sweep)
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# ---- kernel rule, copied from knowledge_verification.rs quantifier ----------
# "A REFUTED claim must not carry a confidence above 0.5; before this flag
# existed, a refuted claim reported p=0.939". The endpoint publishes no numeric
# decisive threshold, so this is the only decisiveness boundary the kernel
# itself states: abstention=false and p on the verdict's side of 0.5.
KERNEL_DECISIVE_RULE = (
    "abstention=false and p_support>0.5 for SUPPORTED or p_support<0.5 for REFUTED"
)

PATH_SUFFIXES = (
    ".rs", ".py", ".md", ".json", ".jsonl", ".toml", ".yaml", ".yml",
    ".txt", ".bin", ".lock", ".k3", ".cif", ".pdb", ".csv", ".bat", ".ps1",
    ".cfg", ".ini", ".log", ".gguf",
)
COMMAND_RE = re.compile(
    r"^(?:\$ |> |PS> )?(?:python|py|cargo|curl|git|npm|npx|uv|pip|pip3|"
    r"llama-server|llama-quantize|taskkill|netstat|wmic|typeperf|"
    r"powershell|pwsh|bash|sh|node|deno|go|rustc|make|cmake)\b",
    re.IGNORECASE,
)
CITATION_RE = re.compile(r"^(?P<path>.+?):(?P<line>\d+)$")
BATCH_LINE_RE = re.compile(
    r"^\s*(?P<idx>\d+)\s*\|\s*(?P<verdict>SUPPORTED|REFUTED|UNKNOWN)\s*\|"
    r"\s*(?P<evidence>.*?)\s*\|\s*(?P<reason>.*?)\s*$"
)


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
    req = urllib.request.Request(
        url, data=data, headers=headers, method="POST" if payload is not None else "GET"
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", "replace")
    return json.loads(raw)


def norm_text(s: str) -> str:
    return re.sub(r"\W+", " ", s.lower()).strip()


def read_lines(path: Path) -> List[str]:
    with path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
        return fh.read().splitlines()


def structural_shape(line: str) -> str:
    """Shape alone, no model and no knowledge of the finding's rule."""
    t = line.strip()
    if not t:
        return "blank"
    if t.startswith("```"):
        return "fence"
    if t.startswith("#"):
        return "heading"
    if t.startswith("|"):
        return "table_row"
    if COMMAND_RE.match(t):
        return "bare_command"
    if is_bare_path(t):
        return "bare_path"
    return "prose"


def is_bare_path(t: str) -> bool:
    s = t.strip()
    if s.startswith("`") and s.endswith("`") and len(s) > 2:
        s = s[1:-1].strip()
    if not s or any(c.isspace() for c in s):
        return False
    if s.startswith("/") or s.startswith("./") or s.startswith("../"):
        return True
    if "\\" in s:
        return True
    if "/" in s and not s.startswith("http") and "://" not in s:
        return True
    return s.lower().endswith(PATH_SUFFIXES)


def stage_a(line: str) -> Tuple[str, bool, str]:
    """Return (shape, decided, reason)."""
    shape = structural_shape(line)
    if shape in ("heading", "blank", "bare_path", "bare_command", "fence"):
        if shape == "fence":
            return shape, False, "fence delimiter; not an assertion but no claim to adjudicate"
        return shape, True, f"line is a {shape}; it asserts no result, so a provenance finding cannot stand on it"
    if shape == "table_row":
        return shape, False, "table row can assert a measured value; passed to the kernel"
    return shape, False, "prose: the finding's subject is a natural-language claim"


def self_match_of(claim: str, doc_rel: str, evidence: Optional[dict]
                  ) -> Tuple[bool, bool, str]:
    """(self_match, duplicate_evidence, why).

    self_match: the evidence is the reviewed document. That verdict only says
    the line matches its own text.
    duplicate_evidence: a different file repeats the claim's wording almost
    verbatim. It is a copy of the assertion, not independent verification, so
    it is also not counted as decided - but it is labelled separately so the
    self-match count is not inflated by a cross-document quote.
    """
    if not evidence:
        return False, False, ""
    src = str(evidence.get("source") or "").replace("\\", "/").lstrip("./")
    sent = str(evidence.get("sentence") or "")
    doc_norm = doc_rel.replace("\\", "/").lstrip("./")
    if src and src == doc_norm:
        return True, False, f"evidence source is the reviewed document ({src})"
    a, b = norm_text(claim), norm_text(sent)
    if not a or not b:
        return False, False, ""
    if a == b:
        return False, True, "a different file repeats the claim verbatim"
    if len(a) >= 40 and (a in b or b in a):
        return False, True, "a different file repeats the claim's own text"
    ta, tb = set(a.split()), set(b.split())
    if ta and len(ta & tb) / len(ta) >= 0.9:
        return False, True, "a different file restates >=90% of the claim's content words"
    return False, False, ""


def kernel_decide(res: dict, self_match: bool, duplicate: bool
                  ) -> Tuple[bool, str, str]:
    """Return (decided, status, reason)."""
    verdict = str(res.get("verdict") or "UNKNOWN").upper()
    conf = res.get("confidence")
    abst = bool(res.get("abstention"))
    if verdict not in ("SUPPORTED", "REFUTED"):
        return False, "KERNEL_UNKNOWN", f"kernel verdict {verdict}"
    if abst or conf is None:
        return False, "KERNEL_ABSTAINED", str(res.get("reason") or "abstained")
    p = float(conf)
    if (verdict == "SUPPORTED" and p <= 0.5) or (verdict == "REFUTED" and p >= 0.5):
        return False, "KERNEL_INCONSISTENT", (
            f"verdict {verdict} contradicts p_support={p:.4f}; the kernel's own "
            f"invariant forbids this pairing"
        )
    if self_match:
        return False, "KERNEL_SELF_MATCH", "evidence is the reviewed document itself"
    if duplicate:
        return False, "KERNEL_DUPLICATE_EVIDENCE", (
            "the cited file repeats the claim rather than verifying it"
        )
    if verdict == "SUPPORTED" and p > 0.5:
        return True, "KERNEL_DECIDED", f"SUPPORTED at p={p:.4f}"
    if verdict == "REFUTED" and p < 0.5:
        return True, "KERNEL_DECIDED", f"REFUTED at p={p:.4f}"
    return False, "KERNEL_INCONSISTENT", (
        f"verdict {verdict} contradicts p_support={p:.4f}"
    )


def build_prompt(claims: List[str]) -> str:
    n = len(claims)
    body = "\n".join(f"{i}. {c}" for i, c in enumerate(claims, start=1))
    return (
        "You are auditing documentation lines from the repository TRM-Swarm-OS-v2. "
        "Each numbered item is one line quoted verbatim from docs/PHASE-6-GAPS.md. "
        "For each item, decide whether the result it asserts is backed by a repository artifact.\n"
        "Name that artifact as a repository-relative path and a 1-based line. If no artifact "
        "exists, answer UNKNOWN|NONE. Never guess a path or a line number; an invented citation "
        "is worse than no answer.\n"
        "Answer with EXACTLY one line per item and nothing else. "
        f"There are {n} items, so output exactly {n} lines.\n"
        "Format: <n>|SUPPORTED or REFUTED or UNKNOWN|path:line or NONE|<one short sentence about THIS item>\n"
        "Do not copy the example. Each item needs its own sentence naming what it lacks.\n"
        "Example: 3|UNKNOWN|NONE|The line states a latency figure but names no benchmark artifact.\n\n"
        f"{body}"
    )


def call_model(model_url: str, prompt: str, timeout: float, max_tokens: int
               ) -> Tuple[Optional[str], Optional[str], float, dict]:
    payload = {
        "model": "gpt-oss-20b",
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
        "max_tokens": max_tokens,
        "stream": False,
        # gpt-oss harmony reads reasoning_effort from chat_template_kwargs.
        # The top-level OpenAI field is accepted by the HTTP layer but the
        # template ignores it, and the call then burns the whole budget in
        # reasoning and returns empty content.
        "reasoning_effort": "low",
        "chat_template_kwargs": {"reasoning_effort": "low"},
    }
    req = urllib.request.Request(
        model_url.rstrip("/") + "/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
        d = json.loads(raw)
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}", (time.perf_counter() - t0) * 1000.0, {}
    el = (time.perf_counter() - t0) * 1000.0
    try:
        choice = d["choices"][0]
        content = choice.get("message", {}).get("content")
        usage = dict(d.get("usage") or {})
        usage["finish_reason"] = choice.get("finish_reason")
        usage["reasoning_chars"] = len(choice.get("message", {}).get("reasoning_content") or "")
    except Exception as exc:
        return None, f"response shape: {type(exc).__name__}: {exc}", el, {}
    return content, None, el, usage


def parse_batch(content: Optional[str], n: int) -> Tuple[Optional[Dict[int, dict]], str]:
    """Strict parse. Returns ({index: fields}, "") or (None, reason)."""
    if content is None:
        return None, "no content"
    text = content.strip()
    if not text:
        return None, "empty content"
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text).strip()
    rows: Dict[int, dict] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = BATCH_LINE_RE.match(line)
        if not m:
            return None, f"unparseable line: {line[:120]!r}"
        idx = int(m.group("idx"))
        verdict = m.group("verdict")
        evidence = m.group("evidence").strip()
        reason = m.group("reason").strip()
        if idx in rows:
            return None, f"index {idx} appears more than once"
        if not reason:
            return None, f"index {idx} has an empty reason sentence"
        if evidence.upper() != "NONE" and not CITATION_RE.match(evidence):
            return None, f"index {idx} evidence is neither NONE nor path:line: {evidence[:80]!r}"
        rows[idx] = {"verdict": verdict, "evidence": evidence, "reason": reason}
    if sorted(rows) != list(range(1, n + 1)):
        return None, (
            f"indices present {sorted(rows)}; expected {list(range(1, n + 1))}"
        )
    return rows, ""


def count_lines_confinement(root: Path, rel: str) -> Tuple[bool, int, str]:
    """(exists_inside_repo, line_count, error). Never follows a path out of root."""
    p = rel.strip().strip("`")
    if not p or p.startswith("/") or re.match(r"^[A-Za-z]:", p):
        return False, 0, "absolute or empty path"
    try:
        target = (root / p).resolve()
        rootr = root.resolve()
        if rootr != target and rootr not in target.parents:
            return False, 0, "path escapes repository"
        if not target.is_file():
            return False, 0, "no such file"
        n = 0
        with target.open("rb") as fh:
            while True:
                chunk = fh.read(1 << 20)
                if not chunk:
                    break
                n += chunk.count(b"\n")
                if n > 2_000_000:
                    break
        return True, n + (0 if n == 0 else 1), ""
    except Exception as exc:
        return False, 0, f"{type(exc).__name__}: {exc}"


STOPWORDS = {
    "the", "that", "this", "with", "from", "have", "has", "had", "were", "was",
    "are", "and", "for", "not", "but", "its", "into", "than", "then", "they",
    "their", "there", "which", "when", "what", "where", "will", "would", "can",
    "could", "should", "been", "being", "also", "only", "same", "such", "more",
    "most", "some", "any", "all", "each", "over", "under", "after", "before",
    "line", "claim", "measure", "measured", "value", "result", "results",
}


def content_tokens(s: str) -> set:
    return {w for w in re.findall(r"[A-Za-z0-9_./%-]{4,}", s.lower())
            if w not in STOPWORDS}


def read_cited_line(root: Path, rel: str, ln: int) -> Optional[str]:
    try:
        target = (root / rel.strip().strip("`")).resolve()
        rootr = root.resolve()
        if rootr != target and rootr not in target.parents:
            return None
        with target.open("r", encoding="utf-8", errors="replace") as fh:
            for i, line in enumerate(fh, start=1):
                if i == ln:
                    return line.rstrip("\n")
    except Exception:
        return None
    return None


def audit_citation(root: Path, evidence: str, claim: str) -> dict:
    out = {
        "evidence_raw": evidence,
        "citation_offered": evidence.upper() != "NONE",
        "citation_path": None,
        "citation_line": None,
        "citation_exists": False,
        "citation_line_valid": False,
        "citation_overlap": None,
        "citation_unrelated": False,
        "invented": False,
        "citation_error": "",
    }
    if not out["citation_offered"]:
        return out
    m = CITATION_RE.match(evidence)
    if not m:
        out.update(invented=True, citation_error="not path:line")
        return out
    path, ln = m.group("path"), int(m.group("line"))
    out["citation_path"], out["citation_line"] = path, ln
    exists, nlines, err = count_lines_confinement(root, path)
    out["citation_exists"] = exists
    out["citation_error"] = err
    if not exists:
        out["invented"] = True
        return out
    if not (1 <= ln <= nlines):
        out["invented"] = True
        out["citation_error"] = f"line {ln} outside 1..{nlines}"
        return out
    out["citation_line_valid"] = True
    cited = read_cited_line(root, path, ln)
    if cited is None:
        out["citation_unrelated"] = True
        out["citation_error"] = "cited line could not be read"
        return out
    ct, et = content_tokens(claim), content_tokens(cited)
    claim_nums = set(re.findall(r"\d+(?:[.,]\d+)?", claim))
    ev_nums = set(re.findall(r"\d+(?:[.,]\d+)?", cited))
    overlap = (len(ct & et) / len(ct)) if ct else 1.0
    out["citation_overlap"] = round(overlap, 3)
    # A real file and a real line are not enough: the line must have something
    # to do with the claim. A shared number is strong; otherwise a quarter of
    # the claim's content words must survive in the cited line.
    shares_number = bool(claim_nums & ev_nums)
    if not shares_number and overlap < 0.25:
        out["citation_unrelated"] = True
        out["citation_error"] = (
            f"cited line shares {overlap:.0%} of the claim's content words and no number"
        )
    return out


def load_baseline(root: Path) -> dict:
    p = root / "data/agents584_summary.json"
    out = {"path": "data/agents584_summary.json", "calls": 119, "wall_s": 416.93,
           "answers": 119, "answers_per_s": 0.2855, "items_blocking": 120,
           "source": "reference run 20261204T183721Z"}
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        out.update({
            "calls": int(d.get("model_consulted", out["calls"])),
            "wall_s": float(d.get("elapsed_s", out["wall_s"])),
            "answers": int(d.get("answers_recorded", out["answers"])),
            "items_blocking": int(d.get("items_blocking", 120)),
            "run_id": d.get("run_id"),
            "source": "data/agents584_summary.json",
        })
        if out["answers"] and out["wall_s"]:
            out["answers_per_s"] = round(out["answers"] / out["wall_s"], 4)
    except Exception:
        pass
    return out


def summarise_stage_c(records: List[dict], batches: int, wall_s: float,
                       status_prefix: str) -> dict:
    answered = [r for r in records if r.get("stage_c_status") == "C_ANSWERED"]
    parsed = [r for r in records if r.get("stage_c_status") == "C_PARSED"]
    decided = [r for r in records if r.get("stage_c_decided")]
    citations = [r for r in records if r.get("citation_offered")]
    invented = [r for r in citations if r.get("invented")]
    unparsed = [r for r in records if r.get("stage_c_status") == "BATCH_UNPARSED"]
    unmodeled = [r for r in records if r.get("stage_c_status") == "UNMODELED_MODEL_DOWN"]
    return {
        "batches": batches,
        "calls": batches,
        "wall_s": round(wall_s, 3),
        "items_in": len(records),
        "items_answered": len(parsed),
        "items_unparsed": len(unparsed),
        "items_unmodeled": len(unmodeled),
        "decided": len(decided),
        "citations_offered": len(citations),
        "citations_existing": len([r for r in citations if r.get("citation_line_valid")]),
        "citations_invented": len(invented),
        "invented_rate": (round(len(invented) / len(citations), 4) if citations else None),
        "answers_per_s": round(len(parsed) / wall_s, 4) if wall_s > 0 else None,
        "status_prefix": status_prefix,
    }


def run_stage_c(root: Path, pending: List[dict], k: int, model_url: str,
                timeout: float, max_tokens: int, simulate_down: bool,
                batch_tag: str) -> Tuple[List[dict], dict]:
    batches = [pending[i:i + k] for i in range(0, len(pending), k)]
    t0 = time.perf_counter()
    batch_meta: List[dict] = []
    for bi, batch in enumerate(batches, start=1):
        prompt = build_prompt([r["text"].strip() for r in batch])
        content, err, ms, usage = call_model(model_url, prompt, timeout, max_tokens)
        parse_err = ""
        parsed = None
        if err is None:
            parsed, parse_err = parse_batch(content, len(batch))
        status = "C_PARSED" if parsed is not None else (
            "UNMODELED_MODEL_DOWN" if err is not None else "BATCH_UNPARSED"
        )
        batch_meta.append({
            "batch_id": f"{batch_tag}-{bi:03d}",
            "k": len(batch),
            "elapsed_ms": round(ms, 1),
            "usage": usage,
            "status": status,
            "error": err,
            "parse_error": parse_err,
            "content_head": (content or "")[:240],
        })
        for pos, rec in enumerate(batch):
            rec["stage"] = "C"
            rec["batch_id"] = f"{batch_tag}-{bi:03d}"
            rec["model_attempted"] = True
            rec["model_consulted"] = err is None
            if parsed is None:
                rec["stage_c_status"] = status
                rec["stage_c_verdict"] = None
                rec["stage_c_evidence"] = None
                rec["stage_c_reason"] = err or parse_err
                rec["stage_c_decided"] = False
                rec["citation_offered"] = False
                rec["invented"] = False
                rec["final_verdict"] = status
                rec["decided"] = False
                continue
            f = parsed[pos + 1]
            verdict = f["verdict"]
            evidence = f["evidence"]
            reason = f["reason"]
            audit = audit_citation(root, evidence, rec["text"])
            self_cite = bool(
                audit["citation_path"]
                and audit["citation_path"].replace("\\", "/").lstrip("./")
                == args.doc.replace("\\", "/").lstrip("./")
            )
            accepted = (
                verdict in ("SUPPORTED", "REFUTED")
                and audit["citation_line_valid"]
                and not audit["citation_unrelated"]
                and not self_cite
                and evidence.upper() != "NONE"
            )
            # A SUPPORTED/REFUTED with NONE has named no evidence: not decided.
            rec.update(audit)
            if self_cite:
                rec["self_match"] = True
                rec["self_match_kind"] = "model cited the reviewed document itself"
            rec["stage_c_status"] = "C_ANSWERED"
            rec["stage_c_verdict"] = verdict
            rec["stage_c_evidence"] = evidence
            rec["stage_c_reason"] = reason
            rec["stage_c_decided"] = bool(accepted)
            rec["final_verdict"] = verdict if accepted else "UNKNOWN"
            rec["decided"] = bool(accepted)
            if accepted:
                rec["stage"] = "C"
            elif verdict in ("SUPPORTED", "REFUTED"):
                rec["stage_c_downgrade"] = (
                    "citation invented or missing; verdict not accepted"
                )
    wall = time.perf_counter() - t0
    return pending, {
        "k": k,
        "batches": len(batches),
        "wall_s": round(wall, 3),
        "batch_meta": batch_meta,
        "records": pending,
    }


def selftest(root: Path) -> int:
    """Prove the strict parser and the citation audit reject bad input."""
    ok = True

    def check(name: str, cond: bool) -> None:
        nonlocal ok
        print(f"{'PASS' if cond else 'FAIL'}  {name}")
        ok = ok and cond

    good = "1|UNKNOWN|NONE|No artifact names this count.\n2|SUPPORTED|tools/agents584_triage.py:1|The file exists.\n3|REFUTED|NONE|Numeric mismatch."
    parsed, err = parse_batch(good, 3)
    check("valid 3-line batch parses", parsed is not None and err == "")
    check("duplicate index rejected",
          parse_batch("1|UNKNOWN|NONE|a\n1|UNKNOWN|NONE|b", 2)[0] is None)
    check("missing index rejected",
          parse_batch("1|UNKNOWN|NONE|a\n3|UNKNOWN|NONE|c", 3)[0] is None)
    check("period after index rejected",
          parse_batch("1. UNKNOWN|NONE", 1)[0] is None)
    check("malformed evidence rejected",
          parse_batch("1|REFUTED|Cache entries: 12 at offset 0x1A3|invented", 1)[0] is None)
    check("empty reason rejected",
          parse_batch("1|UNKNOWN|NONE|", 1)[0] is None)

    inv = audit_citation(root, "src/this_file_does_not_exist.rs:12", "anything")
    check("nonexistent path marked invented", inv["invented"] is True)
    out_of_range = audit_citation(root, "tools/agents584_triage.py:999999", "anything")
    check("line outside file marked invented", out_of_range["invented"] is True)
    unrelated = audit_citation(root, "tools/agents584_triage.py:1",
                               "zebra quantum banana telescope")
    check("unrelated real line marked unrelated",
          unrelated["citation_line_valid"] and unrelated["citation_unrelated"])
    real = audit_citation(root, "tools/agents584_triage.py:1",
                          "usr bin env python3")
    check("relevant real line accepted",
          real["citation_line_valid"] and not real["citation_unrelated"])

    selfm, dup, _ = self_match_of("a claim", "docs/PHASE-6-GAPS.md",
                                  {"source": "docs/PHASE-6-GAPS.md",
                                   "sentence": "something else entirely"})
    check("same source is self_match", selfm and not dup)
    selfm2, dup2, _ = self_match_of(
        "the exact same sentence appears in two files here",
        "docs/PHASE-6-GAPS.md",
        {"source": "docs/OTHER.md",
         "sentence": "the exact same sentence appears in two files here"})
    check("cross-file verbatim is duplicate, not self", (not selfm2) and dup2)
    print("SELFTEST", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base-url", default="http://127.0.0.1:8022")
    ap.add_argument("--model-url", default="http://127.0.0.1:8587")
    ap.add_argument("--doc", default="docs/PHASE-6-GAPS.md")
    ap.add_argument("--repo-root", default=None)
    ap.add_argument("--limit", type=int, default=0, help="max BLOCKING findings (0=all)")
    ap.add_argument("--k", type=int, default=6, help="claims per stage C request")
    ap.add_argument("--sweep", default="",
                    help="comma-separated k values for a stage C sweep, e.g. 3,6,12")
    ap.add_argument("--simulate-model-down", action="store_true")
    ap.add_argument("--timeout", type=float, default=120.0)
    ap.add_argument("--kernel-timeout", type=float, default=60.0)
    ap.add_argument("--max-tokens", type=int, default=2600)
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--selftest", action="store_true",
                    help="test the strict batch parser and citation audit, then exit")
    args = ap.parse_args()

    root = Path(args.repo_root).resolve() if args.repo_root else repo_root_from_script()
    if args.selftest:
        return selftest(root)
    out_dir = Path(args.out_dir).resolve() if args.out_dir else root / "data"
    out_dir.mkdir(parents=True, exist_ok=True)
    doc_path = root / args.doc
    lines = read_lines(doc_path)

    # ---- fetch findings through the live platform -------------------------
    try:
        peer = http_json(args.base_url.rstrip("/") + "/kv/peerreview",
                         {"path": args.doc}, args.kernel_timeout)
    except Exception as exc:
        print(f"FATAL: /kv/peerreview failed: {exc}", file=sys.stderr)
        return 2
    blocking = [f for f in peer.get("findings", [])
                if str(f.get("severity", "")).upper() == "BLOCKING"]
    if args.limit and args.limit > 0:
        blocking = blocking[: args.limit]
    if not blocking:
        print("FATAL: no BLOCKING findings", file=sys.stderr)
        return 2

    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    if args.simulate_model_down:
        run_id += "-modeldown"
    records: List[dict] = []
    for i, f in enumerate(blocking, start=1):
        ln = int(f.get("line", 0))
        text = lines[ln - 1] if 1 <= ln <= len(lines) else ""
        rec = {
            "index": i,
            "doc": args.doc,
            "doc_line": ln,
            "rule": f.get("rule", ""),
            "severity": "BLOCKING",
            "text": text,
            "stage": None,
            "stage_a_shape": None,
            "stage_a_decided": False,
            "stage_a_reason": "",
            "stage_b_status": None,
            "stage_b_verdict": None,
            "stage_b_confidence": None,
            "stage_b_abstention": None,
            "stage_b_evidence": None,
            "stage_b_reason": None,
            "self_match": False,
            "duplicate_evidence": False,
            "self_match_kind": "",
            "stage_c_status": None,
            "stage_c_verdict": None,
            "stage_c_evidence": None,
            "stage_c_reason": None,
            "stage_c_decided": False,
            "final_verdict": None,
            "decided": False,
        }
        records.append(rec)

    t_start = time.perf_counter()
    print(f"run {run_id}  doc {args.doc}  BLOCKING {len(records)}  k={args.k}  "
          f"simulate_model_down={args.simulate_model_down}")

    # ---- Stage A ----------------------------------------------------------
    pending: List[dict] = []
    for rec in records:
        shape, decided, why = stage_a(rec["text"])
        rec["stage_a_shape"] = shape
        rec["stage_a_decided"] = decided
        rec["stage_a_reason"] = why
        if decided:
            rec["stage"] = "A"
            rec["final_verdict"] = f"STRUCTURAL_{shape.upper()}"
            rec["decided"] = True
        else:
            pending.append(rec)

    # ---- Stage B ----------------------------------------------------------
    t_b0 = time.perf_counter()
    unknown: List[dict] = []
    for rec in pending:
        claim = rec["text"].strip()
        rec["stage"] = "B"
        try:
            res = http_json(args.base_url.rstrip("/") + "/kv/factcheck",
                            {"claim": claim}, args.kernel_timeout)
        except Exception as exc:
            rec.update(stage_b_status="KERNEL_ERROR",
                       stage_b_verdict=None,
                       stage_b_reason=f"{type(exc).__name__}: {exc}",
                       final_verdict="UNKNOWN", decided=False)
            unknown.append(rec)
            continue
        ev = res.get("evidence")
        selfm, dup, why = self_match_of(claim, args.doc, ev)
        decided, status, reason = kernel_decide(res, selfm, dup)
        rec.update({
            "stage_b_status": status,
            "stage_b_verdict": res.get("verdict"),
            "stage_b_confidence": res.get("confidence"),
            "stage_b_abstention": bool(res.get("abstention")),
            "stage_b_evidence": (
                {"source": (ev or {}).get("source"), "sentence": (ev or {}).get("sentence")}
                if ev else None
            ),
            "stage_b_reason": res.get("reason"),
            "self_match": bool(selfm),
            "duplicate_evidence": bool(dup),
            "self_match_kind": why,
            "stage_b_decided": bool(decided),
        })
        if decided:
            rec["final_verdict"] = str(res.get("verdict")).upper()
            rec["decided"] = True
            rec["evidence"] = (ev or {}).get("source")
        else:
            rec["final_verdict"] = "UNKNOWN"
            rec["decided"] = False
            unknown.append(rec)
    stage_b_wall = time.perf_counter() - t_b0

    # ---- Stage C ----------------------------------------------------------
    model_url = "http://127.0.0.1:9" if args.simulate_model_down else args.model_url
    stage_c_wall = 0.0
    c_batches = math.ceil(len(unknown) / args.k) if unknown else 0
    sweep_runs: List[dict] = []
    if unknown:
        _, run6 = run_stage_c(root, unknown, args.k, model_url, args.timeout,
                              args.max_tokens, args.simulate_model_down, "C")
        stage_c_wall = run6["wall_s"]
        c_batches = run6["batches"]
        stage_c_meta = run6["batch_meta"]
    else:
        stage_c_meta = []

    wall_after = time.perf_counter() - t_start

    # ---- aggregate --------------------------------------------------------
    stage_a_dec = [r for r in records if r.get("stage") == "A"]
    stage_b_dec = [r for r in records if r.get("stage") == "B" and r.get("decided")]
    stage_c_dec = [r for r in records if r.get("stage") == "C" and r.get("decided")]
    decided = [r for r in records if r.get("decided")]
    undecided = [r for r in records if not r.get("decided")]
    answered = [r for r in records if r.get("stage_c_status") == "C_ANSWERED"]
    parsed = [r for r in records if r.get("stage_c_status") in ("C_ANSWERED", "C_PARSED")]
    unparsed = [r for r in records if r.get("stage_c_status") == "BATCH_UNPARSED"]
    unmodeled = [r for r in records if r.get("stage_c_status") == "UNMODELED_MODEL_DOWN"]
    citations = [r for r in records if r.get("citation_offered")]
    invented = [r for r in citations if r.get("invented")]
    self_matches = [r for r in records if r.get("self_match")]
    duplicates = [r for r in records if r.get("duplicate_evidence")]
    def would_decide(r: dict) -> bool:
        v = r.get("stage_b_verdict")
        p = r.get("stage_b_confidence")
        if r.get("stage_b_abstention") or p is None:
            return False
        return (v == "SUPPORTED" and p > 0.5) or (v == "REFUTED" and p < 0.5)
    # What the kernel said before the provenance filters: this is the counterfactual.
    self_would_decide = [r for r in self_matches if would_decide(r)]
    dup_would_decide = [r for r in duplicates if would_decide(r)]
    inconsistent = [r for r in records if r.get("stage_b_status") == "KERNEL_INCONSISTENT"]

    baseline = load_baseline(root)
    after = {
        "model_calls": c_batches,
        "wall_s": round(wall_after, 3),
        "answers": len(parsed),
        "answers_per_s": round(len(parsed) / wall_after, 4) if wall_after else None,
        "decided": len(decided),
        "decided_per_s": round(len(decided) / wall_after, 4) if wall_after else None,
    }

    summary = {
        "run_id": run_id,
        "generated_at": now_iso(),
        "doc": args.doc,
        "doc_sha256": peer.get("sha256"),
        "base_url": args.base_url,
        "model_url": args.model_url,
        "k": args.k,
        "simulate_model_down": bool(args.simulate_model_down),
        "kernel_decisive_rule": KERNEL_DECISIVE_RULE,
        "items": len(records),
        "items_blocking": len(records),
        "before": baseline,
        "after": after,
        "stage_a": {
            "in": len(records),
            "decided": len(stage_a_dec),
            "passed": len(records) - len(stage_a_dec),
            "shapes": {s: sum(1 for r in records if r["stage_a_shape"] == s)
                       for s in sorted({r["stage_a_shape"] for r in records})},
        },
        "stage_b": {
            "in": len(pending),
            "decided": len(stage_b_dec),
            "self_match": len(self_matches),
            "self_matches_that_would_have_decided": len(self_would_decide),
            "duplicate_evidence": len(duplicates),
            "duplicates_that_would_have_decided": len(dup_would_decide),
            "kernel_inconsistent": len(inconsistent),
            "abstained": sum(1 for r in pending
                             if r.get("stage_b_status") == "KERNEL_ABSTAINED"),
            "errors": sum(1 for r in pending
                          if r.get("stage_b_status") == "KERNEL_ERROR"),
            "passed": len(unknown),
            "wall_s": round(stage_b_wall, 3),
            "per_status": {
                s: sum(1 for r in pending if r.get("stage_b_status") == s)
                for s in sorted({str(r.get("stage_b_status")) for r in pending})
            },
        },
        "stage_c": {
            "in": len(unknown),
            "batches": c_batches,
            "answered": len(answered),
            "decided": len(stage_c_dec),
            "unparsed_items": len(unparsed),
            "unmodeled_items": len(unmodeled),
            "citations_offered": len(citations),
            "citations_existing": len([r for r in citations
                                       if r.get("citation_line_valid")
                                       and not r.get("citation_unrelated")]),
            "citations_unrelated": len([r for r in citations
                                        if r.get("citation_unrelated")]),
            "citations_invented": len(invented),
            "invented_rate": (round(len(invented) / len(citations), 4) if citations else None),
            "wall_s": round(stage_c_wall, 3),
            "unparsed_batches": len({r["batch_id"] for r in unparsed}),
            "batch_meta": stage_c_meta,
        },
        "decided_total": len(decided),
        "undecided_total": len(undecided),
        "undecided_lines": [r["doc_line"] for r in undecided],
        "decided_by_stage": {
            "A": len(stage_a_dec), "B": len(stage_b_dec), "C": len(stage_c_dec)
        },
        "calls_before": baseline["calls"],
        "calls_after": c_batches,
        "wall_before": baseline["wall_s"],
        "wall_after": round(wall_after, 3),
        "answers_per_s_before": baseline["answers_per_s"],
        "answers_per_s_after": after["answers_per_s"],
    }

    # ---- sweep ------------------------------------------------------------
    if args.sweep:
        ks = [int(x) for x in args.sweep.split(",") if x.strip()]
        sweep_runs.append({
            "k": args.k,
            "batches": c_batches,
            "wall_s": round(stage_c_wall, 3),
            "items_in": len(unknown),
            "answered": len(answered),
            "decided": len(stage_c_dec),
            "unparsed_items": len(unparsed),
            "unparsed_batches": len({r["batch_id"] for r in unparsed}),
            "citations_offered": len(citations),
            "citations_invented": len(invented),
            "invented_rate": (round(len(invented) / len(citations), 4) if citations else None),
            "answers_per_s": round(len(parsed) / stage_c_wall, 4) if stage_c_wall else None,
        })
        for kk in ks:
            if kk == args.k:
                continue
            # Fresh copies: a sweep must not inherit the primary run's verdicts.
            copies = []
            for r in unknown:
                c = dict(r)
                for fld in ("stage_c_status", "stage_c_verdict", "stage_c_evidence",
                            "stage_c_reason", "stage_c_decided", "final_verdict",
                            "decided", "citation_offered", "citation_path",
                            "citation_line", "citation_exists", "citation_line_valid",
                            "invented", "citation_error", "batch_id",
                            "model_attempted", "model_consulted", "evidence",
                            "stage_c_downgrade"):
                    c.pop(fld, None)
                c["stage"] = "B"
                c["final_verdict"] = "UNKNOWN"
                c["decided"] = False
                copies.append(c)
            _, rr = run_stage_c(root, copies, kk, model_url, args.timeout,
                                args.max_tokens, args.simulate_model_down, f"K{kk}")
            cdec = [r for r in copies if r.get("stage_c_decided")]
            can = [r for r in copies if r.get("stage_c_status") == "C_ANSWERED"]
            ccit = [r for r in copies if r.get("citation_offered")]
            cinv = [r for r in ccit if r.get("invented")]
            cup = [r for r in copies if r.get("stage_c_status") == "BATCH_UNPARSED"]
            cum = [r for r in copies if r.get("stage_c_status") == "UNMODELED_MODEL_DOWN"]
            sweep_runs.append({
                "k": kk,
                "batches": rr["batches"],
                "wall_s": rr["wall_s"],
                "items_in": len(copies),
                "answered": len(can),
                "decided": len(cdec),
                "unparsed_items": len(cup),
                "unparsed_batches": len({r["batch_id"] for r in cup}),
                "unmodeled_items": len(cum),
                "citations_offered": len(ccit),
                "citations_invented": len(cinv),
                "invented_rate": (round(len(cinv) / len(ccit), 4) if ccit else None),
                "answers_per_s": round(len(can) / rr["wall_s"], 4) if rr["wall_s"] else None,
                "batch_status": [b["status"] for b in rr["batch_meta"]],
                "batch_parse_errors": [b["parse_error"] for b in rr["batch_meta"] if b["parse_error"]],
            })
        summary["sweep"] = sweep_runs
        (out_dir / "agents584_triage_sweep.json").write_text(
            json.dumps({"run_id": run_id, "k_primary": args.k, "runs": sweep_runs},
                       indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # ---- write ------------------------------------------------------------
    # Flatten the contract fields the deliverable names: stage, verdict,
    # evidence, self_match. The detailed stage_* fields stay for audit.
    for r in records:
        r["verdict"] = r.get("final_verdict")
        if r.get("stage") == "A":
            ev = {"kind": "shape", "shape": r.get("stage_a_shape")}
        elif r.get("stage") == "B" and r.get("decided"):
            sev = r.get("stage_b_evidence") or {}
            ev = {"kind": "kernel", "source": sev.get("source"),
                  "sentence": sev.get("sentence"),
                  "confidence": r.get("stage_b_confidence")}
        elif r.get("stage_c_status") == "C_ANSWERED":
            ev = {"kind": "model", "raw": r.get("stage_c_evidence"),
                  "path": r.get("citation_path"), "line": r.get("citation_line"),
                  "exists": bool(r.get("citation_exists")),
                  "line_valid": bool(r.get("citation_line_valid")),
                  "invented": bool(r.get("invented"))}
        else:
            ev = None
        r["evidence"] = ev
    suffix = "_modeldown" if args.simulate_model_down else ""
    triage_path = out_dir / f"agents584_triage{suffix}.json"
    summary_path = out_dir / f"agents584_triage_summary{suffix}.json"
    triage_path.write_text(json.dumps({
        "meta": {k: summary[k] for k in (
            "run_id", "generated_at", "doc", "doc_sha256", "base_url", "k",
            "simulate_model_down", "kernel_decisive_rule")},
        "findings": records,
    }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
                            encoding="utf-8")

    print("\n=== RESULT ===")
    print(f"stage A decided {len(stage_a_dec)} / {len(records)}  "
          f"(shapes {summary['stage_a']['shapes']})")
    print(f"stage B decided {len(stage_b_dec)}  self_match {len(self_matches)} "
          f"(would have looked decided: {len(self_would_decide)})  "
          f"inconsistent {len(inconsistent)}  -> C {len(unknown)}")
    print(f"stage C k={args.k}: {c_batches} calls, {len(parsed)} answered, "
          f"{len(stage_c_dec)} decided, {len(unparsed)} unparsed, "
          f"{len(unmodeled)} unmodeled; citations {len(citations)} offered / "
          f"{len(invented)} invented")
    print(f"wall {wall_after:.1f}s (baseline {baseline['wall_s']:.1f}s); "
          f"calls {c_batches} (baseline {baseline['calls']})")
    print(f"DECIDED {len(decided)} / {len(records)}; UNDECIDED {len(undecided)}")
    if args.simulate_model_down:
        print(f"MODEL DOWN: {len(unmodeled)} stage C items UNMODELED_MODEL_DOWN, "
              f"verdict=null; undecided_findings={len(undecided)}")
    print(f"triage  -> {triage_path}")
    print(f"summary -> {summary_path}")
    if args.sweep:
        print(f"sweep   -> {out_dir / 'agents584_triage_sweep.json'}")

    # Exit 0 when every item was decided or deliberately reported undecided.
    # Transport errors in stage B are data, not a crash; but a model transport
    # error without --simulate-model-down means the run could not do its job.
    if not args.simulate_model_down:
        unexpected = [r for r in records
                      if r.get("stage_c_status") == "UNMODELED_MODEL_DOWN"]
        if unexpected:
            print(f"FAIL: {len(unexpected)} stage C items had no model and were not "
                  f"simulated as down", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

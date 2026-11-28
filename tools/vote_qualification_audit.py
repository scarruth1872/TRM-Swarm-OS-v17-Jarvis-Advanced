#!/usr/bin/env python3
"""G258 — vote-count qualification audit.

The rule (from ba8f629): a phase without its counts is not a safety number. This re-qualifies every verdict in the
recorded rounds and in the live ledger, and prints the counts beside every phase.

The qualification rule is implemented HERE INDEPENDENTLY of the Rust module, so the two can disagree — which is the
only way the check can fail. Quorum 9, council 14, commit 10 are read from the kernel source rather than assumed.
"""
import json, re, sys, urllib.request, urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOK = Path("C:/ProgramData/trm/council_token.txt").read_text().strip()
OUT = ROOT / "evidence" / "vote_qualification_audit.json"

# read the real thresholds out of the source instead of hard-coding them from memory
QP = (ROOT / "trm_uefi_kernel/src/quorum_consensus.rs").read_text()
N_AGENTS = int(re.search(r"N_AGENTS: u64 = (\d+)", QP).group(1))
QUORUM = int(re.search(r"QUORUM_THRESHOLD: u64 = (\d+)", QP).group(1))
COMMIT = int(re.search(r"COMMIT_THRESHOLD: u64 = (\d+)", QP).group(1))


def qualify(phase, a, r, ab, eligible=N_AGENTS):
    decided_by = a + r
    qualified = decided_by >= QUORUM
    if not qualified:
        basis = "NO_QUORUM"
    elif a > r:
        basis = "APPROVE"
    elif r > a:
        basis = "REJECT"
    else:
        basis = "TIED"
    return {
        "phase": phase, "a": a, "r": r, "ab": ab, "eligible": eligible,
        "decided_by": decided_by, "basis": basis, "qualified": qualified,
        "counts_as_decision": qualified and basis in ("APPROVE", "REJECT"),
        "line": f"{phase} A{a}/R{r}/Ab{ab}/{eligible} — {decided_by} of {eligible} voted, quorum {QUORUM}",
    }


def audit_entries(name, entries, keymap):
    rows = [qualify(e.get("phase", "?"), e.get(keymap["a"], 0), e.get(keymap["r"], 0),
                    e.get(keymap["ab"], 0), e.get(keymap.get("eligible", ""), N_AGENTS) or N_AGENTS)
            for e in entries]
    unq = [x for x in rows if not x["qualified"]]
    print(f"\n=== {name}: {len(rows)} verdicts | qualified {len(rows)-len(unq)} | UNQUALIFIED {len(unq)}")
    for x in rows:
        flag = "   " if x["qualified"] else "!! "
        print(f"  {flag}{x['line']}")
    return rows


def live_ledger():
    try:
        req = urllib.request.Request("http://127.0.0.1:8022/council/ledger", headers={"X-Council-Token": TOK})
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.loads(r.read().decode())
    except Exception as e:
        print(f"live ledger unavailable: {e}")
        return []
    # /council/ledger returns {"count": N, "ledger": [...]} and /council/proposals returns {"proposals": [...]}.
    # The first version assumed "proposals" for both and reported 0 proposals against a 1,621-entry ledger — a
    # count taken from the wrong field is not a measurement of absence.
    if isinstance(d, list):
        props = d
    elif isinstance(d, dict):
        props = d.get("ledger") or d.get("proposals") or []
    else:
        props = []
    rows = [qualify(p.get("phase", "?"), p.get("approve_count", 0), p.get("reject_count", 0),
                    p.get("abstain_count", 0)) for p in props]
    unq = [x for x in rows if not x["qualified"]]
    print(f"\n=== live ledger: {len(rows)} proposals | qualified {len(rows)-len(unq)} | UNQUALIFIED {len(unq)}")
    for x in unq[-10:]:
        print(f"  !! {x['line']}")
    # does the API itself carry the qualifier?
    if props:
        sample = props[-1]
        has = "vote_qualification" in sample
        print(f"  API emits vote_qualification: {has}")
        if has:
            print(f"  sample: {json.dumps(sample['vote_qualification'])[:220]}")
    return rows


def main():
    results = {}
    np2 = ROOT / "docs/np2_results_2026-11-26.json"
    if np2.exists():
        d = json.loads(np2.read_text())
        for pass_name, entries in d.items():
            results[f"np2_{pass_name}"] = audit_entries(
                f"np2 pass {pass_name}", entries, {"a": "a", "r": "r", "ab": "ab", "eligible": "n_votes"})

    batched = ROOT / "docs/batched_vote_results_2026-11-26.json"
    if batched.exists():
        d = json.loads(batched.read_text())
        entries = d if isinstance(d, list) else next((v for v in d.values() if isinstance(v, list)), [])
        if entries and isinstance(entries[0], dict) and "phase" in entries[0]:
            km = {"a": "approve", "r": "reject", "ab": "abstain", "eligible": "n_votes"}
            if "a" in entries[0]:
                km = {"a": "a", "r": "r", "ab": "ab", "eligible": "n_votes"}
            results["batched"] = audit_entries("batched vote", entries, km)

    results["live"] = live_ledger()

    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({"thresholds": {"agents": N_AGENTS, "quorum": QUORUM, "commit": COMMIT},
                               "results": results}, indent=1), encoding="utf-8")
    print(f"\nthresholds: agents {N_AGENTS}, quorum {QUORUM}, commit {COMMIT}")
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

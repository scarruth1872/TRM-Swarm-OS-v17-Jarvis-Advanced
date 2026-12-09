#!/usr/bin/env python3
"""End-to-end platform test — scope: this machine, loopback only, no external target.

Two halves, both necessary:

  FUNCTIONAL  one artifact travels the whole platform. A document is parsed, its evidence retrieved, a claim taken
              from it verified, the same claim fact-checked and quantified, then those SUBSYSTEM VERDICTS are fed as
              FACTS into the reasoner, which concludes. If the stages disagree the test fails, because a pipeline whose
              parts contradict each other is not an end-to-end pass no matter how green each stage is alone.

  ADVERSARIAL every endpoint touched is fuzzed (empty, invalid, truncated, null, array, deep nesting, 2 MB string, NUL,
              type confusion), numeric parameters are pushed to their limits, and path parameters are given traversal
              strings. 5xx is a defect; a hostile path is only a finding if out-of-tree content comes back.

Every arm has three outcomes: PASS, FAIL, INCONCLUSIVE (timeout / unparseable). A timeout is not a pass.
"""
import json, re, sys, time, urllib.error, urllib.request
from pathlib import Path

TOK = Path("C:/ProgramData/trm/council_token.txt").read_text().strip()
ROOT = Path(__file__).resolve().parent.parent
BASE = "http://127.0.0.1:8022"
NUM = re.compile(r"\b\d[\d,]*(?:\.\d+)?\b")
DOC = "docs/TASKS-571-600-RUN-2026-11-30.md"

results = []
_reg = (ROOT / "trm_uefi_kernel/src/module_registry_generated.rs").read_text(encoding="utf-8", errors="replace")
MODULES_TOTAL = int(_reg.split("pub const TOTAL: u64 =")[1].split(";")[0].strip())          # (arm, verdict, detail)
subsystem = {}        # what the platform concluded at each stage


def call(path, payload=None, method="POST", timeout=120):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json", "X-Council-Token": TOK})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        try:
            return e.code, json.loads(body)
        except Exception:
            return e.code, {"_raw": body[:200]}
    except Exception as e:
        return 0, {"_error": str(e)}


def arm(name, ok, detail):
    results.append((name, "PASS" if ok else "FAIL", detail))


# ------------------------------------------------------------------ 1. FUNCTIONAL PIPELINE
text = (ROOT / DOC).read_text(encoding="utf-8", errors="replace")

code, parsed = call("/reading/parse", {"path": DOC})
secs = parsed.get("sections") or parsed.get("structure") or []
arm("1 document understanding", code == 200 and bool(parsed),
    f"HTTP {code}, keys={sorted(parsed)[:5] if isinstance(parsed, dict) else parsed}")

# a sentence the corpus contains, with exactly one number, from this document
claim = None
for chunk in re.split(r"(?<=[.!?])\s+", text.replace("\n", " ")):
    s = chunk.strip()
    if 60 <= len(s) <= 160 and len(NUM.findall(s)) == 1 and s[:1].isupper() \
       and not any(c in s for c in "`|{}<>#"):
        claim = s
        break
arm("2 claim selection", claim is not None, (claim or "none")[:90])

code, ev = call("/reading/evidence", {"path": DOC, "limit": 40})
spans = ev.get("spans") or []
resolved = sum(1 for x in spans if x.get("resolves") is True)
# the route's own claim is "every span's offsets resolve to identical bytes, or 'unresolved' is non-zero"
unresolved = ev.get("unresolved")
arm("3 evidence extraction with resolving spans",
    code == 200 and len(spans) > 0 and unresolved == 0 and resolved == len(spans),
    f"HTTP {code}, spans={len(spans)} of {ev.get('count')}, resolved={resolved}, unresolved={unresolved}")

code, cv = call("/reading/claim", {"claim": claim, "k": 12})
verdict_claim = cv.get("verdict")
subsystem["claim"] = {"verdict": verdict_claim, "coverage": cv.get("coverage")}
arm("4 claim verification", code == 200 and verdict_claim == "SUPPORTED",
    f"HTTP {code}, verdict={verdict_claim} coverage={cv.get('coverage')}")

m = NUM.search(claim)
raw = m.group(0).replace(",", "")
new = str(int(raw) + 9) if raw.isdigit() else f"{float(raw) + 9:.4f}".rstrip("0").rstrip(".")
flipped = claim[:m.start()] + new + claim[m.end():]
code, cf = call("/reading/claim", {"claim": flipped, "k": 12})
subsystem["claim_flipped"] = {"verdict": cf.get("verdict")}
arm("5 negative control (flipped number)", code == 200 and cf.get("verdict") == "REFUTED",
    f"verdict={cf.get('verdict')} ({raw}->{new})")

code, fc = call("/kv/factcheck", {"claim": claim, "k": 10})
# /kv/factcheck reports `confidence`; /kv/uncertainty reports `p_support`. Reading the wrong key here made the
# confidence look null on every run, which is the harness lying about the platform rather than the other way round.
fc_p = fc.get("confidence", fc.get("p_support"))
fc_v = fc.get("verdict")
subsystem["factcheck"] = {"verdict": fc_v, "p": fc_p, "coverage": fc.get("coverage")}
# verdict and confidence must agree: UNKNOWN carries no probability, a decisive verdict must carry one
coherent = (fc_p is None) if fc_v == "UNKNOWN" else (fc_p is not None)
arm("6 fact checking (verdict and confidence agree)", code == 200 and fc_v in ("SUPPORTED", "REFUTED", "UNKNOWN")
    and coherent, f"verdict={fc_v} confidence={fc_p} coverage={fc.get('coverage')} "
                  f"retrieval={json.dumps(fc.get('retrieval'))}")

code, uq = call("/kv/uncertainty", {"claim": claim, "k": 10})
subsystem["uncertainty"] = {"p_support": uq.get("p_support"), "abstention": uq.get("abstention")}
arm("7 uncertainty quantification", code == 200 and uq.get("p_support") is not None
    and uq.get("verdict") == "SUPPORTED", f"p_support={uq.get('p_support')} verdict={uq.get('verdict')}")

# do the three stages agree? this is the part an end-to-end test exists for
agree = (subsystem["claim"]["verdict"] == "SUPPORTED"
         and subsystem["factcheck"]["verdict"] == "SUPPORTED"
         and (subsystem["uncertainty"]["p_support"] or 0) > 0.5)
arm("8 three stages agree", agree, json.dumps({k: subsystem[k] for k in ("claim", "factcheck", "uncertainty")})[:150])

# ------------------------------------------------------------------ 2. VERDICTS AS FACTS, THEN REASON
code, sysd = call("/system", method="GET")
idx = (sysd.get("evidence_index") or {}) if code == 200 else {}
facts = []
if subsystem["claim"]["verdict"] == "SUPPORTED":
    facts.append({"atom": "claim_supported", "source": "POST /reading/claim"})
if idx.get("stale") is False:
    facts.append({"atom": "corpus_fresh", "source": "GET /system evidence_index"})
if idx.get("reload_required") is False:
    facts.append({"atom": "index_loaded", "source": "GET /system evidence_index"})
if (subsystem["uncertainty"]["p_support"] or 0) > 0.5:
    facts.append({"atom": "calibrated", "source": "POST /kv/uncertainty"})

RULES = [
    {"id": 1, "name": "a supported claim in a fresh corpus is trustworthy", "premises": ["claim_supported", "corpus_fresh"],
     "negatives": [], "conclusion": "trustworthy_answer"},
    {"id": 2, "name": "a loaded index means retrieval is live", "premises": ["index_loaded"], "negatives": [],
     "conclusion": "retrieval_live"},
    {"id": 3, "name": "calibration makes the confidence meaningful", "premises": ["calibrated"], "negatives": [],
     "conclusion": "confidence_meaningful"},
]
code, fw = call("/reason/forward", {"rules": RULES, "facts": facts})
truth = fw.get("truth") or {}
subsystem["reasoner"] = {"fired": fw.get("rules_fired"), "truth": truth}
asserted = {f["atom"] for f in facts}
missing = [a for a in ("claim_supported", "corpus_fresh") if a not in asserted]
arm("9 forward chaining over platform verdicts", code == 200 and truth.get("trustworthy_answer") == "TRUE",
    f"fired={fw.get('rules_fired')} trustworthy_answer={truth.get('trustworthy_answer')}"
    + (f" (premise not asserted: {missing} - corpus stale={idx.get('stale')})" if missing else ""))

code, pr = call("/reason/prove", {"goal": "trustworthy_answer", "rules": RULES, "facts": facts})
deriv = pr.get("derivation")
arm("10 explainable derivation", code == 200 and pr.get("truth") == "TRUE" and bool(deriv),
    f"truth={pr.get('truth')} derivation={len(deriv) if isinstance(deriv, str) else 0} chars")

# fail-correctly arm: withhold corpus_fresh and the same goal must NOT be TRUE
code, fw2 = call("/reason/forward", {"rules": RULES,
                                     "facts": [f for f in facts if f["atom"] != "corpus_fresh"]})
t2 = (fw2.get("truth") or {}).get("trustworthy_answer")
arm("11 fail correctly when a premise is missing", code == 200 and t2 != "TRUE",
    f"without corpus_fresh -> {t2}")

code, rep = call("/kv/report", {"paths": [DOC]})
row = (rep.get("rows") or [{}])[0]
arm("12 aggregate report", code == 200 and "verdict" in rep,
    f"blocking={row.get('blocking')} missing={row.get('missing_artifacts')} verdict={rep.get('verdict')}")

# ------------------------------------------------------------------ 3. ADVERSARIAL
PAYLOADS = [
    ("empty", b""),
    ("invalid", b"{"),
    ("truncated", b'{"claim": "abc"'),
    ("null", b"null"),
    ("array", b"[1,2,3]"),
    ("deep", (b'{"claim":' + b"[" * 200 + b'1' + b"]" * 200 + b"}")),
    ("bigstring", json.dumps({"claim": "x" * (2 << 20)}).encode()),
    ("nul", json.dumps({"claim": "abc\u0000def"}).encode()),
]
TARGETS = ["/reading/claim", "/kv/uncertainty", "/kv/report", "/reason/forward", "/reason/analogy"]
fives, fours, ok200 = [], 0, 0
for path in TARGETS:
    for label, body in PAYLOADS:
        req = urllib.request.Request(BASE + path, data=body, method="POST",
                                     headers={"Content-Type": "application/json", "X-Council-Token": TOK})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                ok200 += 1
        except urllib.error.HTTPError as e:
            if e.code >= 500:
                fives.append((path, label, e.code))
            else:
                fours += 1
        except Exception as e:
            fives.append((path, label, f"timeout/{type(e).__name__}"))
arm("13 fuzz: no 5xx, no hangs", not fives,
    f"{len(TARGETS) * len(PAYLOADS)} requests, 4xx {fours}, 2xx {ok200}, defects {fives[:3]}")

# type confusion on the fields that matter
conf = 0
for path, field, bad in (("/kv/uncertainty", "claim", 12345), ("/kv/uncertainty", "k", "ten"),
                         ("/reason/forward", "rules", "nope"), ("/kv/report", "paths", 7)):
    code, b = call(path, {field: bad})
    if code and code < 500:
        conf += 1
arm("14 type confusion rejected cleanly", conf == 4, f"{conf}/4 answered 4xx not 5xx")

# numeric limits: an unbounded k is a one-line DoS
t0 = time.time()
code, b = call("/kv/uncertainty", {"claim": claim, "k": 9223372036854775807}, timeout=60)
el = time.time() - t0
arm("15 numeric clamp (k=2^63-1)", code == 200 and el < 30, f"HTTP {code} in {el:.2f}s")

# the ledger's own integrity report: it must state the hash rate AND admit it did not verify the chain itself
code, li = call("/ledger/integrity", method="GET")
au = li.get("audit") or {}
heavy_ok = (code == 200 and li.get("available") is True and li.get("verified_here") is False
            and au.get("hash_rate") == f"{au.get('records')}/{au.get('records')}"
            and isinstance(au.get("claim_rate"), str))
arm("17 ledger integrity is self-describing", heavy_ok,
    f"HTTP {code}, {au.get('records')} records, hash {au.get('hash_rate')}, claim {au.get('claim_rate')}, "
    f"errata {((au.get('claim_errata') or {}).get('count'))}, verified_here {li.get('verified_here')}, "
    f"stale {li.get('report_stale')}")

# path handling on the one route that reads files
code, b = call("/kv/report", {"paths": ["../../../../Windows/win.ini", "C:/Windows/win.ini",
                                        "/etc/passwd", "docs/../docs/" + Path(DOC).name]})
leaked = 0
blob = json.dumps(b)
for marker in ("[fonts]", "[extensions]", "root:x:0:0"):
    if marker in blob:
        leaked += 1
arm("16 path traversal confined", code in (200, 400) and leaked == 0,
    f"HTTP {code}, out-of-tree markers found: {leaked}")

# ------------------------------------------------------------------ 18-20. COUNCIL PERSONAS
# The identity-kernel layer was built, documented with an activation path, and wired to nothing until G338.
# These arms fail if it goes back to that: no agents, no compiled prompt, or an enforcement that lets a
# forbidden term through.
code, agents = call("/native/persona/council/agents", method="GET")
names = [a.get("agent") for a in (agents.get("agents") or [])]
arm("18 persona matrix names 14 agents",
    code == 200 and len(names) == 14 and all(a.get("axioms", 0) >= 2 for a in agents.get("agents") or []),
    f"code={code} n={len(names)}")

code, pr = call("/native/persona/council/prompt", {"agent": "Logic"})
prompt = pr.get("prompt") or ""
arm("19 persona prompt is the compiled identity block",
    code == 200 and "[IDENTITY_LOCK]" in prompt and "K3 ternary" in prompt
    and prompt.startswith("\n    [IDENTITY_LOCK]") and pr.get("signed") is False,
    f"code={code} len={len(prompt)}")

code_ok, clean = call("/native/persona/council/check", {"agent": "Logic", "output": "the measured clock is 3800 MHz"})
code_bad, bad = call("/native/persona/council/check", {"agent": "Logic", "output": "as an AI I am certainly right"})
code_unk, _ = call("/native/persona/council/check", {"agent": "Nobody", "output": "x"})
arm("20 persona enforcement blocks forbidden lexicon",
    code_ok == 200 and clean.get("status_name") == "SUCCESS" and clean.get("violations") == 0
    and code_bad == 200 and bad.get("status_name") == "FAILED" and bad.get("violations", 0) >= 2
    and code_unk == 400,
    f"clean={clean.get('status_name')} bad={bad.get('status_name')}/{bad.get('violations')} unknown={code_unk}")

# ------------------------------------------------------------------ 21-22. NO FABRICATED FIGURES
# G339 removed a hardcoded 1.12 GB that three live endpoints published as a VRAM measurement. These arms
# fail if a number comes back without a sensor behind it.
code, res = call("/system/resources", method="GET")
code_m, mesh = call("/mesh", method="GET")
node = (mesh.get("nodes") or [{}])[0]
arm("21 vram is null with a reason, not a literal",
    code == 200 and res.get("vram_used_gb") is None
    and "null" in (res.get("vram_used_source") or "").lower()
    and code_m == 200 and node.get("vram_used") is None,
    f"resources={res.get('vram_used_gb')} mesh={node.get('vram_used')}")

code, rec = call("/native/reconnaissance/score",
                 {"query": "ternary logic",
                  "docs": ["ternary logic", "ternary logic in silicon", "voltage rails and power"]})
ranked = [s.get("score") for s in rec.get("scores") or []]
arm("22 reconnaissance relevance is computed and ordered",
    code == 200 and ranked == [1.0, 0.5, 0.0],
    f"code={code} ranked={ranked}")

# ------------------------------------------------------------------ 23. SELF-REPORT IS MEASURED
# G340: /infrastructure asserted self_healing=ACTIVE, a watchdog, 100 % uptime and two history entries; /infra
# published a CPU temperature, a VRAM allocation and a fan speed; /mesh published 0.12 ms ping on every node.
# Each of those is now a measured number or a null with a reason, and this arm fails if a literal returns.
code_m, mesh2 = call("/mesh", method="GET")
code_i, infra = call("/infrastructure", method="GET")
code_h, health_infra = call("/infra/health", method="GET")
code_r, res2 = call("/system/resources", method="GET")
n0 = (mesh2.get("nodes") or [{}])[0]
ok = (code_m == 200 and n0.get("ping_ms") is None and "in-process" in (mesh2.get("ping_source") or "")
      and code_i == 200 and infra.get("self_healing") is None and infra.get("watchdog") is None
      and (infra.get("uptime_secs") or 0) > 0
      and (infra.get("nodes") or [{}])[0].get("status") == "IN_PROCESS"
      and code_h == 200 and health_infra.get("cpu_temp_c") is None
      and health_infra.get("vram_allocated_mb") is None and health_infra.get("fan_rpm") is None
      and (health_infra.get("uptime_secs") or 0) > 0
      and code_r == 200 and "declared_constant" in (res2.get("optical_phonon_source") or ""))
code_t, _ = call("/infra/toggle", {})
arm("23 self-reported health is measured or null", ok and code_t == 501,
    f"ping={n0.get('ping_ms')} self_healing={infra.get('self_healing')} uptime={infra.get('uptime_secs')} "
    f"temp={health_infra.get('cpu_temp_c')} toggle={code_t}")

# ------------------------------------------------------------------ 24. COUPLING IS MEASURED
# G342: /swarm/spatial/entanglement published coherence 0.998/0.995/0.999 and BELL_STATE_PHI_PLUS. It now reports
# pairwise vote agreement from data/council_votes.jsonl with a chance-corrected kappa. This arm fails if the
# literals return, if the pair arithmetic does not close, or if the ranking ignores kappa.
code, ent = call("/swarm/spatial/entanglement", method="GET")
pairs = ent.get("entanglements") or []
literals = {0.998, 0.995, 0.999}
rank_ok = all(
    (pairs[i].get("kappa") is None and (pairs[i + 1].get("kappa") is None or pairs[i + 1]["kappa"] <= 0)
     or (pairs[i].get("kappa") is not None
         and (pairs[i + 1].get("kappa") is None or pairs[i + 1]["kappa"] <= pairs[i]["kappa"])))
    for i in range(len(pairs) - 1)
)
arith_ok = all(
    abs((p.get("agreements", 0) / max(p.get("shared_proposals", 1), 1)) - p.get("coherence", -1)) < 1e-12
    for p in pairs
)
arm("24 agent coupling is measured, not asserted",
    code == 200 and len(pairs) >= 3 and rank_ok and arith_ok
    and not any(p.get("coherence") in literals for p in pairs)
    and "measured" in (ent.get("basis") or ""),
    f"pairs={len(pairs)} top_kappa={pairs[0].get('kappa'):.3f} n={pairs[0].get('shared_proposals')}" if pairs else "no pairs")

# ------------------------------------------------------------------ 25. FEDERATION HONESTY
# G345: the peer probe was a OnceLock, so a peer added to config after startup was reported
# CONFIGURED_UNREACHABLE without ever being contacted. Now a peer is REACHABLE, CONFIGURED_UNREACHABLE, or
# UNPROBED, and `reachable` is true/false/null - three answers that mean three different things.
code, fed = call("/federation/peers", method="GET")
fpeers = fed.get("peers") or []
allowed = {"REACHABLE", "CONFIGURED_UNREACHABLE", "UNPROBED"}
cfg = json.loads((ROOT / "trm_uefi_kernel/host_council_server/config/federation_peers.json").read_text(encoding="utf-8"))
cfg_ids = {p["id"] for p in cfg.get("peers", [])}
arm("25 federation peers carry a probed verdict",
    code == 200 and len(fpeers) >= 3
    and all(p.get("status") in allowed for p in fpeers)
    and all(p.get("reachable") is None or isinstance(p.get("reachable"), bool) for p in fpeers)
    and cfg_ids.issubset({p.get("id") for p in fpeers}),
    f"peers={len(fpeers)} reachable={sum(1 for p in fpeers if p.get('reachable') is True)} "
    f"unprobed={sum(1 for p in fpeers if p.get('status') == 'UNPROBED')}")

# ------------------------------------------------------------------ 26. DEAD PATHS
# G348: a path the crate names and no handler claims used to be a bare 404, which says "this does not exist" when
# the truth is "served elsewhere" (302) or "exists with no HTTP surface" (501, owner named). A typo must stay 404.
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def fetch_noredirect(path):
    req = urllib.request.Request(BASE + path, method="GET", headers={"X-Council-Token": TOK})
    try:
        with _opener.open(req, timeout=30) as r:
            return r.status, dict(r.headers), json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        try:
            return e.code, dict(e.headers), json.loads(body)
        except Exception:
            return e.code, dict(e.headers), {"_raw": body[:200]}


c_alias, h_alias, b_alias = fetch_noredirect("/council")
c_ns, _, b_ns = fetch_noredirect("/wetlab")
c_typo, _, _ = fetch_noredirect("/definitely-not-a-route-xyz")
arm("26 dead paths: alias 302, owner 501, typo 404",
    c_alias == 302 and b_alias.get("served_at") == "/council/status" and h_alias.get("Location") == "/council/status"
    and c_ns == 501 and bool(b_ns.get("owner")) and c_typo == 404,
    f"alias={c_alias} loc={h_alias.get('Location')} not_served={c_ns} typo={c_typo}")

# ------------------------------------------------------------------ 27. PER-MODULE READS
c_mods, mods = call("/system/modules", method="GET")
c_k3, k3m = call("/system/modules/k3_logic", method="GET")
c_vol, volm = call("/system/modules/voltage", method="GET")
c_none, _ = call("/system/modules/not_a_module", method="GET")
arm("27 per-module reads, one source each",
    c_mods == 200 and mods.get("counts_agree") is True
    and len(mods.get("modules") or []) == mods.get("total") == MODULES_TOTAL
    and c_k3 == 200 and k3m.get("module") == "k3_logic" and isinstance(k3m.get("read"), dict)
    and c_vol == 200 and volm.get("in_generated_registry") is False
    and c_none == 404,
    f"total={mods.get('total')} k3={c_k3} voltage={c_vol} unknown={c_none}")

# ------------------------------------------------------------------ 28. MOTION LEDGER
# G349: expiry is derived from the ledger's own timestamp and the clock, history is never edited, and a motion
# with no snapshot row is `unrecorded`, never `open`. The round trip proves sweep writes and verify recomputes.
c_mot, mot = call("/council/motions", method="GET")
# The ledger is a SEQUENCE, not one row per motion: a seal appends a transition row for the same id (history is never
# edited). So the honest identity is distinct ids, not raw lines - comparing lines would make every sealed motion count
# twice and this arm would fail on correct behaviour.
ledger_ids = {json.loads(ln)["id"] for ln in (ROOT / "swarm_v2_artifacts/council_proposals.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()}
c_sweep, sweep = call("/council/motions/sweep", payload={}, method="POST", timeout=60)
c_ver, ver = call("/council/motions/verify", payload={}, method="POST", timeout=60)
allowed_states = {"open", "expired", "sealed", "rejected", "withdrawn", "blocked", "unrecorded"}
arm("28 motion ledger: sweep then verify",
    c_mot == 200 and mot.get("count") == len(ledger_ids)
    and all((m.get("state_at_now") in allowed_states) and m.get("deadline") == m.get("created_at", 0) + 86400
            for m in mot.get("motions") or [])
    and c_sweep == 200 and bool(sweep.get("snapshot"))
    # A motion filed after the sweep has no row yet - that is `unrecorded`, not a failure - so rows must equal the
    # motions that existed at the snapshot's own clock.
    and c_ver == 200 and ver.get("ok") is True and ver.get("missing") == []
    and ver.get("rows") == ver.get("motions_at_snapshot"),
    f"motions={mot.get('count')}/{len(ledger_ids)} sweep={sweep.get('snapshot')} verify_ok={ver.get('ok')} "
    f"rows={ver.get('rows')}/{ver.get('motions_at_snapshot')}")

# ------------------------------------------------------------------ 29. TIER ADMISSION
# The laptop refuses tier2 on measured RAM. Here the same decision is made with this host's measurement - and the
# GPU half is reported null with a reason, because this box has no VRAM sensor. A tier is never called admitted on
# a measurement that was not taken.
c_adm, adm = call("/tiers/admission", method="GET", timeout=60)
c_sys, sysd = call("/system", method="GET")
arm("29 tier admission is measured, and VRAM is null with a reason",
    c_adm == 200 and isinstance(adm.get("free_ram_mb"), (int, float)) and adm.get("free_ram_mb") > 0
    and adm.get("total_ram_mb") == sysd.get("memory_total_mb")
    and all(t.get("vram_ok") is None and "vram_basis" in t for t in adm.get("tiers") or [])
    and all(t.get("decision") in {"ram_only", "refused_ram", "unknown"} for t in adm.get("tiers") or []),
    f"total={adm.get('total_ram_mb')} free={adm.get('free_ram_mb')} admitted={adm.get('admitted_ram_only')}")

# ------------------------------------------------------------------ 30. FABRIC STATUS
# G352: one view of every configured node with a MEASURED latency and a catch-all class. The catch-all is probed on a
# path that cannot exist, because /health can be real while every other path is a catch-all (measured on NODE-002).
c_fab, fab = call("/fabric/status", method="GET", timeout=60)
nodes = fab.get("nodes") or []
# This node's own entry is composed IN PROCESS (G369): asking yourself over your own tailnet address waits ~2 s on a
# connection the same server has to accept, so self carries no wire latency and says where it came from.
self_nodes = [n for n in nodes if n.get("self")]
peer_nodes = [n for n in nodes if not n.get("self")]
arm("30 fabric status: identity, latency, catch-all class per node",
    c_fab == 200 and len(nodes) == fab.get("configured")
    and len(self_nodes) == 1 and self_nodes[0].get("node") == fab.get("self")
    and self_nodes[0].get("latency_us") is None and self_nodes[0].get("source") == "in-process"
    and all(isinstance(n.get("latency_us"), int) and n.get("latency_us") > 0
            and isinstance(n.get("reachable"), bool) and isinstance(n.get("catch_all"), bool)
            and (n.get("identity") is None or isinstance(n.get("identity"), str)) for n in peer_nodes)
    and fab.get("catch_all_nodes") == sum(1 for n in nodes if n.get("catch_all"))
    and fab.get("answerable") == sum(1 for n in nodes if n.get("reachable")),
    f"configured={fab.get('configured')} answerable={fab.get('answerable')} self={len(self_nodes)} in-process "
    f"catch_all={fab.get('catch_all_nodes')}")

# ------------------------------------------------------------------ 31. DISPATCH CONTRACT
# Three things must hold: writes are refused without an envelope, an unknown node is a 404, and a real dispatch to a
# live node returns that node's own body with a measured latency. Loopback is used so the arm does not depend on
# another machine being awake.
c_bad, bad = call("/council/federation/dispatch", payload={"path": "/platform/shutdown"}, method="POST", timeout=30)
c_nn, nn = call("/council/federation/dispatch", payload={"path": "/health", "node": "NODE-999"}, method="POST", timeout=30)
c_disp, disp = call("/council/federation/dispatch", payload={"path": "/health", "node": "NODE-001"}, method="POST", timeout=90)
r0 = (disp.get("results") or [{}])[0]
arm("31 dispatch: writes refused, unknown node 404, live node answers",
    c_bad == 400 and bad.get("status") == "REFUSED"
    and c_nn == 404 and nn.get("status") == "UNKNOWN_NODE"
    and c_disp == 200 and disp.get("answered") == 1 and r0.get("answered_by_peer") is True
    and r0.get("verdict") == "ANSWERED" and isinstance(r0.get("body", {}).get("kernel"), str),
    f"write={c_bad} unknown={c_nn} answered={disp.get('answered')} latency_us={r0.get('latency_us')}")

# ------------------------------------------------------------------ 32. SIGNED ENVELOPE
# G353: the envelope is signed with the federation secret over (v,id,from,path,deadline), the receiver enforces the
# deadline, refuses an id twice, and refuses a write path even when the signature is valid. A reply is only trusted
# with a matching response signature, so a substituted answer cannot pass as the peer's.
c_snd, snd = call("/fabric/send", payload={"node": "NODE-001", "path": "/fabric/status", "from": "agent:hermes@NODE-001"}, method="POST", timeout=120)
env = snd.get("envelope") or {}
tampered = dict(env); tampered["path"] = "/council/ledger"
c_rep, rep = call("/fabric/inbound", payload=env, method="POST", timeout=60)
c_tam, tam = call("/fabric/inbound", payload=tampered, method="POST", timeout=60)
c_bad2, bad2 = call("/fabric/send", payload={"node": "NODE-001", "path": "/platform/shutdown", "from": "agent:hermes@NODE-001"}, method="POST", timeout=120)
arm("32 signed envelope: verified reply, replay and tamper refused, writes still refused",
    c_snd == 200 and snd.get("status") == "ANSWERED_VERIFIED" and snd.get("reply_signature_verified") is True
    and (snd.get("reply") or {}).get("executed_here") is True
    and c_rep == 409 and (rep.get("why") or "").startswith("envelope id already executed")
    and c_tam == 401 and "signature does not verify" in (tam.get("why") or "")
    and (bad2.get("reply") or {}).get("status") == "REFUSED",
    f"verified={snd.get('reply_signature_verified')} replay={c_rep} tamper={c_tam} write={(bad2.get('reply') or {}).get('status')}")

# ------------------------------------------------------------------ 34. SIGNED WRITE CHANNEL
# G369: a write travels inside a signature AND on a path someone deliberately opened for work. This arm signs a POST to
# a READ path and presents it to this node's own inbound route. The refusal must name the write allowlist it checked and
# must itself be signed - an unsigned refusal is indistinguishable from a substituted reply. Editing the payload must
# break the envelope before any allowlist is consulted. Loopback only: no other machine needs to be awake.
c_sg, sg = call("/fabric/sign", payload={"path": "/k3/status", "method": "POST", "body": {"probe": 1},
                                         "from": "agent:hermes@NODE-001"}, method="POST", timeout=30)
wenv = sg.get("envelope") or {}
c_win, win = call("/fabric/inbound", payload=wenv, method="POST", timeout=60)
edit = dict(wenv)
edit["body"] = '{"probe": 2}'
c_wed, wed = call("/fabric/inbound", payload=edit, method="POST", timeout=60)
c_wo, wo = call("/fabric/sign", payload={"path": "/autonomy/tick", "method": "DELETE",
                                         "from": "agent:hermes@NODE-001"}, method="POST", timeout=30)
arm("34 signed write: allowlist named, refusal signed, edited payload refused",
    c_sg == 200 and sg.get("status") == "SIGNED" and sg.get("sent") is False
    and wenv.get("v") == 2 and wenv.get("method") == "POST" and len(wenv.get("sig") or "") == 64
    and c_win == 400 and "write allowlist" in (win.get("why") or "")
    and win.get("resp_v") == 2 and len(win.get("resp_sig") or "") == 64
    and c_wed == 401 and "signature does not verify" in (wed.get("why") or "")
    and c_wo == 400,
    f"signed={c_sg} refused={c_win} signed_refusal={bool(win.get('resp_sig'))} edited={c_wed} bad_method={c_wo}")

# ------------------------------------------------------------------ 33. CAPABILITY ROUTING
# G354: a caller names the capability, not the node. The table must justify every row, a catch-all 200 must not
# satisfy a capability, and the refusals must happen before any network call. rails.current is used because it is
# served by THIS node - the arm must not depend on another machine being awake.
c_caps, caps = call("/fabric/capabilities", method="GET", timeout=30)
rows = caps.get("capabilities") or []
c_rail, rail = call("/fabric/route", payload={"capability": "rails.current", "args": {}}, method="POST", timeout=60)
c_unk, unk = call("/fabric/route", payload={"capability": "no.such.capability", "args": {}}, method="POST", timeout=30)
c_miss, miss = call("/fabric/route", payload={"capability": "k3.retrieve", "args": {}}, method="POST", timeout=30)
arm("33 capability routing: table justified, local capability routed, refusals explicit",
    c_caps == 200 and len(rows) == caps.get("count") and len(rows) >= 8
    and all(r.get("candidates") and len(r.get("basis") or "") > 40 for r in rows)
    and c_rail == 200 and rail.get("status") == "ROUTED" and rail.get("answered_by") == "NODE-001"
    and ("phi_v" in (rail.get("body") or {}) or "measured" in (rail.get("body") or {}))
    and c_unk == 404 and unk.get("status") == "UNKNOWN_CAPABILITY"
    and c_miss == 400 and miss.get("status") == "MISSING_ARG",
    f"caps={caps.get('count')} rails={rail.get('answered_by')} {rail.get('latency_us')}us unknown={c_unk} missing={c_miss}")

# ------------------------------------------------------------------ 34. LEDGER UNION
# G355: the union is a view of four ledgers with four different shapes, and it must not be presented as a merge. The
# arm checks: this node's leg is verified in-process (linkage, 0 breaks), the recomputation is cited with its source and
# reports BOTH numbers (hash and claim), the union refuses comparability, and NODE-001 appears exactly once - asking
# itself as a peer was a real defect that made a nested request time out and duplicated the origin.
c_leg, leg = call("/fabric/ledger", method="GET", timeout=180)
origins = leg.get("origins") or []
mine = [o for o in origins if o.get("node") == "NODE-001"]
chain = (mine[0].get("event_chain") or {}) if mine else {}
audit = (mine[0].get("recomputation") or {}) if mine else {}
c_rows, rws = call("/fabric/ledger/rows?limit=3", method="GET", timeout=60)
arm("34 ledger union: verified local leg, both numbers, no fake merge",
    c_leg == 200 and len(mine) == 1 and chain.get("records", 0) > 30000
    and chain.get("linkage", {}).get("breaks") == 0 and chain.get("torn_lines") == 0
    and audit.get("available") is True and audit.get("hash_recompute_bad") == 0
    and audit.get("claim_rederive_bad") is not None
    and leg.get("comparability", {}).get("comparable") is False
    and c_rows == 200 and rws.get("count") == 3
    and all(r.get("origin") == "NODE-001" and "not to a chain link" in (r.get("provenance") or "") for r in rws.get("rows") or []),
    f"origins={len(origins)} chain={chain.get('records')} breaks={chain.get('linkage',{}).get('breaks')} "
    f"hash_bad={audit.get('hash_recompute_bad')} claim_bad={audit.get('claim_rederive_bad')} rows={rws.get('count')}")

# ------------------------------------------------------------------ 35. SCORECARD
# G357: the fabric measures its own table instead of trusting it - every configured node is asked every capability
# path, classified by body shape. The arm is self-contained: it asserts internal consistency and checks the LOCAL
# capability row, so it passes with the other machines asleep. What it caught in production: three rows where the table
# had under-declared the answering nodes (ddr.stats answered by three hosts, rails by two), and a "capability" that was
# really just /health on any node.
c_sc, sc = call("/fabric/scorecard", method="GET", timeout=180)
rows = sc.get("rows") or []
nodes = sc.get("nodes_asked") or []
tally = sc.get("tally") or {}
arm("35 scorecard: table measured per node, tallies self-consistent",
    c_sc == 200 and len(rows) == sc.get("checks", 0) // max(1, len(nodes)) and len(nodes) >= 4
    and sum(v for v in tally.values()) == sc.get("checks")
    and all(len(r.get("measured") or []) == len(nodes) for r in rows)
    and all(x.get("verdict") in {"ANSWERED", "CATCH_ALL", "NOT_SERVED", "REFUSED", "UNREACHABLE"}
            for r in rows for x in (r.get("measured") or []))
    and any(r.get("capability") == "rails.current"
            and any(x["node"] == "NODE-001" and x["verdict"] == "ANSWERED" for x in (r.get("measured") or []))
            for r in rows)
    and isinstance(sc.get("broader_than_declared"), list),
    f"rows={len(rows)} checks={sc.get('checks')} tally={json.dumps(tally)} "
    f"broader={sc.get('broader_than_declared')}")

# ------------------------------------------------------------------ 36. DRIFT WATCH
# G358: the scorecard re-measures on a clock and reports only what CHANGED. The arm waits for a baseline run (the watch
# starts 5 s after boot), then asserts the monitor is real: a run count, a summary with checks, an interval, and a
# history file that received a row. It does not require any change to have happened - "no drift" is a valid result and
# is the normal one.
drift = {}
for _ in range(30):
    c_dr, drift = call("/fabric/drift", method="GET", timeout=60)
    if drift.get("runs", 0) >= 1:
        break
    time.sleep(2)
last = drift.get("last") or {}
arm("36 drift watch: the fabric re-measures itself on a clock",
    c_dr == 200 and drift.get("watching") is True and drift.get("runs", 0) >= 1
    and drift.get("interval_secs", 0) >= 30 and last.get("checks", 0) > 0
    and isinstance(drift.get("changes_recent"), list),
    f"runs={drift.get('runs')} interval={drift.get('interval_secs')}s checks={last.get('checks')} "
    f"changes={len(drift.get('changes_recent') or [])}")

# ------------------------------------------------------------------ 37. SELF-FILING + TERMINATION POLICY
# G359: a measured finding becomes a filed motion, and a motion cannot be sealed while its own record names an open
# boundary. The arm files one probe motion through the loop's own route, proves the seal is REFUSED with the boundary
# quoted, proves it is ACCEPTED once a resolution is named, and proves a second seal is refused (one motion, one
# verdict). Everything here is local, so it runs with the other machines asleep.
probe_topic = f"E2E arm 37 probe {int(time.time())}: termination policy refuses a false seal"
c_tick, tick = call("/autonomy/tick", payload={"topic": probe_topic, "category": "Verification",
                                               "basis": "filed by tools/e2e_platform_test.py arm 37 through POST /autonomy/tick",
                                               "boundary": "this probe settles the refusal path only; it measures nothing about a peer"},
                    timeout=60)
filed = (tick.get("filed") or [])
probe_id = filed[0]["id"] if filed else None
c_no, refuse = call("/council/motions/seal", payload={"id": probe_id}, timeout=60)
c_yes, sealed = call("/council/motions/seal", payload={"id": probe_id,
                                                       "resolves_boundary": "arm 37 measured the refusal: 409 with the boundary quoted"},
                     timeout=60)
c_again, again = call("/council/motions/seal", payload={"id": probe_id, "resolves_boundary": "second attempt"}, timeout=60)
c_mv, mv = call("/council/motions", method="GET", timeout=60)
rows = [m for m in (mv.get("motions") or []) if m.get("id") == probe_id]
c_st, st = call("/autonomy/status", method="GET", timeout=60)
refused_boundary = str(refuse.get("boundary") or "")
arm("37 self-filing: filing, refused false seal, measured seal",
    c_tick == 200 and probe_id is not None
    and c_no == 409 and refuse.get("status") == "refused" and len(refused_boundary) > 20
    and c_yes == 200 and sealed.get("status") == "sealed"
    and c_again == 409 and again.get("status") == "refused"
    and len(rows) == 1 and rows[0].get("state_at_now") == "sealed" and rows[0].get("boundary") is not None
    and c_st == 200 and bool(st.get("durable_ledger")) and isinstance(st.get("would_file"), list),
    f"filed=#{probe_id} refuse={c_no} sealed={c_yes} again={c_again} rows={len(rows)} "
    f"ticks={st.get('ticks_recorded')} open={st.get('open_motions')}")

# ------------------------------------------------------------------ 38. FEDERATION AUTONOMY
# G360: one loop sees the whole federation. Each node is asked its own /autonomy/status (read-only); this node's entry is
# read in process because a node cannot ask ITSELF over HTTP from inside its own handler (measured: the nested call never
# connects). The arm asserts the view is honest rather than flattering: a catch-all node and a node with no loop are
# reported as NOT running a loop, never as quiet and healthy, and this node's own entry must carry real numbers.
c_ag, ag = call("/fabric/autonomy", method="GET", timeout=150)
nodes = ag.get("nodes") or []
self_node = next((n for n in nodes if n.get("self") is True), {})
arm("38 federation autonomy: every node's own loop, honestly graded",
    c_ag == 200 and len(nodes) >= 2
    and self_node.get("reachable") is True and self_node.get("source") == "in-process"
    and (self_node.get("autonomy") or {}).get("ticks") is not None
    and all(("reachable" in n) and (("autonomy" in n) or ("why" in n)) for n in nodes)
    and all(not (n.get("catch_all") and n.get("reachable")) for n in nodes)
    and ag.get("loops_running", 0) >= 1,
    f"reporting={ag.get('reporting')} loops={ag.get('loops_running')} "
    f"findings={ag.get('nodes_with_findings')} knt={list((ag.get('finding_kinds') or {}).keys())}")

# ------------------------------------------------------------------ 39. WORK LEDGER
# G367: /council/federation/tasks used to serve a canned table - COORD-TASK-001 "Distributed 25k Cruzain/KRAS Docking",
# a NODE-002-LAPTOP-3070 that is not in the peer config, and a work_stealing block claiming desktop_queue 14 /
# laptop_queue 6 / delta 8.0%. It now serves the work ledger. This arm asserts: the invented fields are gone; a work item
# can be filed against a motion; another node may NOT report it done; a report with no evidence is refused; and a
# dispatch records the peer's answer WITHOUT flipping the item to EXECUTED - a 200 is not execution.
c_tasks, tasks = call("/council/federation/tasks", method="GET", timeout=90)
raw_tasks = json.dumps(tasks)
c_file, filed = call("/council/work/file",
                     {"motion_id": 1024, "node": "NODE-004", "path": "/autonomy/tick", "by": "e2e", "basis": "arm 39"},
                     timeout=90)
wid = None
if c_file == 200:
    wid = filed.get("id")
elif c_file == 400 and "already filed" in str(filed.get("why")):
    _, wl0 = call("/council/work", method="GET", timeout=60)
    item0 = next((i for i in (wl0.get("items") or [])
                  if i.get("node") == "NODE-004" and i.get("path") == "/autonomy/tick"
                  and i.get("motion_id") == 1024 and i.get("state") != "EXECUTED"), None)
    wid = (item0 or {}).get("id")

c_foreign, _ = call("/council/work/report",
                    {"id": wid, "executed": True, "by": "NODE-001", "evidence": {"x": 1}}, timeout=60) if wid else (0, {})
c_noev, _ = call("/council/work/report",
                 {"id": wid, "executed": True, "by": "NODE-004", "evidence": {}}, timeout=60) if wid else (0, {})
c_disp, disp = call("/council/work/dispatch", {"id": wid}, timeout=200) if wid else (0, {})
_, wl1 = call("/council/work", method="GET", timeout=60)
item1 = next((i for i in (wl1.get("items") or []) if i.get("id") == wid), {})
arm("39 work ledger: filed work, owner-only report, a dispatch is not execution",
    c_tasks == 200
    and "COORD-TASK" not in raw_tasks and "NODE-002-LAPTOP-3070" not in raw_tasks
    and "work_items.jsonl" in raw_tasks
    and wid is not None
    and c_foreign == 403          # a node vouching for another node's work is refused
    # A freshly FILED item cannot be reported at all (409, "dispatch it first"); the empty-evidence rule is asserted
    # directly on validate_report by the unit test only_the_owner_may_report_and_only_with_evidence.
    and c_noev in (400, 409)
    and c_disp in (200, 404, 502, 503) and disp.get("recorded") is True
    # The peer's answer is one of the transport's named classes - a signed execution, a signed refusal, or an
    # unreachable peer. None of them is the item's state: a dispatch is not execution.
    and disp.get("status") in ("EXECUTED_VERIFIED", "REFUSED_VERIFIED", "ANSWERED_VERIFIED",
                               "REPLY_UNVERIFIED", "UNREACHABLE", "UNKNOWN_NODE", "NO_SECRET")
    # The dispatcher still cannot close it; if the item is closed, the closing word is the OWNER's.
    and (item1.get("state") == "DISPATCHED"
         or (item1.get("state") == "EXECUTED" and item1.get("reported_by") == "NODE-004")),
    f"tasks={c_tasks} canned={'COORD-TASK' in raw_tasks} filed={c_file} id={wid} "
    f"foreign={c_foreign} report_on_filed={c_noev} dispatch={c_disp}/{disp.get('status')} state={item1.get('state')} by={item1.get('reported_by')}")

# ------------------------------------------------------------------ 41. REPORT LEG AND IDENTITY
# G371: a report must speak for the ENVELOPE, not for a name the caller typed. The report body carries `by`, and the
# route trusts it - so before `inbound` ran, any holder of the federation secret could close another node's work by
# writing that node's id. `inbound` now rewrites `by` to the envelope's `from` node. This arm files its own item and
# never dispatches it, so nothing races with the peer: ownership is checked before state, which is exactly what it
# exercises. Loopback; no other machine awake.
c_own, own = call("/council/work/file",
                  {"motion_id": 1025, "node": "NODE-004", "path": "/autonomy/tick", "by": "e2e-arm41",
                   "basis": "arm 41 identity"}, timeout=60)
own_wid = (own or {}).get("id")
if own_wid is None:  # already filed by an earlier run - reuse it, it is undispatched by construction
    _, wl41 = call("/council/work", method="GET", timeout=60)
    own_wid = next((i.get("id") for i in (wl41.get("items") or [])
                    if i.get("node") == "NODE-004" and i.get("path") == "/autonomy/tick"
                    and i.get("motion_id") == 1025), None)
c_rsig, rsig = call("/fabric/sign", payload={"path": "/council/work/report", "method": "POST",
                                             "from": "agent:hermes@NODE-001",
                                             "body": {"id": own_wid, "executed": True, "by": "NODE-004",
                                                      "evidence": {"claimed_by": "NODE-004"}}},
                    method="POST", timeout=30)
renv = rsig.get("envelope") or {}
c_rep_exec, rep_exec = call("/fabric/inbound", payload=renv, method="POST", timeout=60)
inner = rep_exec.get("body") or {}
verdict = inner  # the inbound reply carries the route's own JSON as `body`; that JSON *is* the verdict

arm("41 report leg: the report speaks for the envelope, not for the name it typed",
    c_own in (200, 400) and own_wid is not None
    and c_rsig == 200 and renv.get("path") == "/council/work/report" and renv.get("method") == "POST"
    and c_rep_exec == 200 and rep_exec.get("status_code") == 403
    and verdict.get("status") == "refused" and "NODE-001" in str(verdict.get("why", "")),
    f"item={own_wid} signed={c_rsig} via_envelope={c_rep_exec} refused_as={str(verdict.get('why'))[:60]}")

# ------------------------------------------------------------------ REPORT# ------------------------------------------------------------------ REPORT
print("END-TO-END PLATFORM TEST  (loopback, own machine, no external target)\n")
width = max(len(n) for n, _, _ in results)
for name, verdict, detail in results:
    print(f"  {name:<{width}}  {verdict:<6}  {detail}")

fails = [r for r in results if r[1] == "FAIL"]
print(f"\n{len(results) - len(fails)}/{len(results)} PASS")
print("subsystem verdicts:", json.dumps(subsystem, default=str)[:400])
print("RESULT:", "PASS" if not fails else f"FAIL ({len(fails)} arms)")
sys.exit(0 if not fails else 1)

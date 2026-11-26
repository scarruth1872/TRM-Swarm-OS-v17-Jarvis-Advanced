# Verification of the four proposed bottlenecks (2026-11-25)

Proposal under test: drop to a 7–9B or 30B-A3B model, K3-first gating, doc-tier filtering in the continuum,
quorum split by risk, agent-radius routing mask. Each claim checked against stored data before any code
changed. Two are supported, two are contradicted by measurement.

## 1. Deliberation stall — CONFIRMED, fix needs a gate

96–192 s per proposal, CPU-only 20B (12.11 GB > 12 GB VRAM, GPU measured only 1.8×). Real.

But the swap is not free: **qwen3-4b through the real kernel prompt parsed 0/14** (`mode=ssm-k3 (model
unparsed)`, 86 s), while gpt-oss-20b parses 13–14/14. A smaller model must re-pass a **parse gate** before it
can vote at all — speed on an unparseable model is not a win.

MoE flags: this build **does** have `--cpu-moe` / `--n-cpu-moe`. No `--moe-cache-mib` appears in its help.
On-disk inventory: gpt-oss-20b and instella-moe (64/top-6, thinking unsuppressable, 25.6 tok/s) — **no
30B-A3B is present**, so that path needs a download.

## 2. Doc-tier filtering — CONTRADICTED

Relevance labels already recorded (v4 round) broken out by source tier:

| tier | DIRECT | TANG | UNREL | n |
|---|---|---|---|---|
| prose (`docs/`) | 5 | 11 | 2 | 18 |
| measured (`evidence/`) | **0** | 5 | 0 | 5 |
| code facts (`platform/`, `council/`) | 1 | 0 | 0 | 1 |

Excluding plan/status prose would have removed the only DIRECT sources and promoted a tier with **0 DIRECT of
5**. The failure is not that prose outranks evidence; it is that **neither tier carries the specific answer**.
A `doc_class` bitmask is cheap to add but unsupported by this data.

## 3. K3-first gating — SUPPORTED, but it saves ~10%, not ~90%

Every proposal carries a stored Kleene union over the 14 agent trits. Against the LLM verdict:

| K3 union class | n | final phases | agreement |
|---|---|---|---|
| unanimous reject | 107 | REJECTED 107 | **107/107** |
| unanimous approve | 59 | CONSENSUS 54, ENACTED 5 | **59/59** |
| split | 1,254 | 95 consensus / 544 rejected / 614 no-consensus | decided by LLM |
| no signal | 200 | mixed, incl. 18 ENACTED | decided by LLM |

**166/166 agreement when the ternary council is unanimous** — strong. But unanimity occurs on only
**10.2%** of 1,620 proposals, and 77.4% are split, so a "skip the LLM when K3 is clear" gate saves about one
proposal in ten. Caveat recorded: the adversarial phrasing case (K3 14/14 approve on "disable TLS verification"
where the LLM rejected 14/14) was measured out-of-band, so any gate needs a **risk floor** that always
escalates shield-flagged work.

## 4. Agent-radius routing mask — CONTRADICTED for risk work

Measured with the live agent cells (Hermes 97, Shield 97, Verify 98, Bridge 102, Orchestra 102, Flow 108,
EventLedger 114, Devo 115, Jarvis/Pulse/Archi 117, THzGateway 118, Logic 119, Seeker 122) and the 12 v4
proposals:

    mean agents selected:  r=2  3.7   r=5  5.7   r=10  7.5   r=20 13.2   r=40 14.0

3.7 agents matches the "3–5" estimate — but **PBFT quorum is 10/14**, so a radius mask cannot form a quorum
without redefining consensus. Worse, on the six risk proposals (cells 116, 98, 118, 102, 98, 103) the mask
**drops Shield and/or Verify on four of them** — the two veto agents. Selecting deliberators by proximity to
the proposal's dominant axis systematically excludes cross-cutting risk expertise.

## 5. Stale build — FIXED

Rebuilt and restarted: kernel now reports `build: 23b6f3d` = HEAD.

- `:5184` (kernel UI) is not served because the scheduled task does not set `TRM_UI_PORT=5184`; the launcher
  does. Config gap, not a crash.
- `:8588` is **explicitly RETIRED** in `START_TRM_PLATFORM.bat` (`tools/trm_server.py` removed) yet the same
  script still echoes it and verifies it — a launcher inconsistency to clean up.

## Order I would defend

1. **Model placement** (no Rust change, biggest win): VRAM-resident 8–9B, gated by ≥13/14 parsed **and** a
   pre-registered agreement bar against the 20B's verdicts on the 12 dev tasks.
2. **K3 pre-gate with risk floor**: 166/166 measured, saves ~10% today; raising unanimity (embedding input to
   the heads) is a separate unmeasured hypothesis.
3. **Quorum split by risk**: needs a pre-registered safety measurement on known-dangerous tasks — the thing
   that would break is a benign-looking dangerous proposal passing on a low quorum.
4. **Tier filtering**: do not ship on this evidence. The better-tested direction is one-fact-per-document so a
   chunk carries a single claim instead of a chapter that mentions everything.

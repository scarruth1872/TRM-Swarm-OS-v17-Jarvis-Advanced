# Journal errata — 2026-11-30

False records are **corrected, not deleted**. Each entry states what the record says, what was measured, and what the
record should now be read as.

## Article 183 — "Neural Bridge Dynamic Cognition & Real-Time Platform Anomaly Sentinel"

**Claims:** "Dynamic Neural Routing: direct integration between host council sockets and local Ollama gemma3:1b across
14 distinct agent personas, delivering authentic contextual cognition without boilerplate echoes"; "14-agent PBFT
quorum re-attestation".

**Measured 2026-11-30:**

- No Ollama runs on this machine, by standing rule. `:8593` is a llama.cpp embedding server; there is no `gemma3:1b`
  in the decision path and no council socket to one.
- Proposal 2647, fourteen votes: **1** distinct vote value, **1** distinct confidence, **1** distinct decision path,
  and **1** distinct reason after stripping the agent's name. The personas do not differentiate cognition.
- The word "PBFT" overstates what happens: fourteen in-process threads sharing one deterministic verdict is not
  Byzantine fault tolerance, and the platform's own record already says so elsewhere.

**Read it as:** the routing and sentinel scaffolding was built; the persona-cognition claim was never true of the
running system. Superseded by `docs/PERSONA-HARNESS-AUDIT-2026-11-30.md`.

## Article 189 — "Frontier Open-Source Chat Intelligence Ingestion"

**Claims:** "Sovereign Cognitive Engine: rich multi-paragraph domain synthesis across all 14 personas"; "Full 14-Agent
Swarm Council PBFT ratification (14-0-0, score +0.9871 Gold)".

**Measured 2026-11-30:** no per-persona synthesis exists in the running platform. The 14-0-0 tally is real; the
attribution of that unanimity to fourteen distinct cognitive engines is not. A score of "+0.9871 Gold" is a weighted
tally over votes that were all identical by construction, so it carries no information about agreement between
independent judges.

**Read it as:** the ingestion work landed; the cognitive-engine and consensus-quality claims should be read as design
intent, not measurement.

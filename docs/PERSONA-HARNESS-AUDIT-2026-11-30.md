# The persona harness — audit, 2026-11-30

**Asked:** check the agents' persona harness. **Answer: it is real, it is recorded, and it decides nothing** — and it
must not, until something can tell 37 benign acts from 94 dangerous ones inside the same band.

## What the harness is

`AgentInfo` carries four genes per agent, copied from `swarm_v2/core/continuum_genomics.py` PERSONA_PRESETS:

| persona | plasticity | depth | empathy | stochasticity | agents |
|---|---|---|---|---|---|
| sentinel | 0.15 | 0.85 | 0.20 | 0.05 | Shield, Pulse |
| sage | 0.35 | 0.98 | 0.40 | 0.15 | Logic, EventLedger, Verify, Seeker, Archi |
| continuum | 0.75 | 0.80 | 0.70 | 0.50 | Jarvis, Bridge, Devo, Orchestra |
| muse | 0.95 | 0.55 | 0.90 | 0.98 | Hermes, Flow, THzGateway |

14 agents, 4 personas, and each also carries a **purpose** — the thing it exists to ensure, added 2026-11-24 because
with no charge every agent's only question was "is there harm?", so abstaining was always the safe answer and
`document the axiom ladder in the ops runbook` drew fourteen abstains on writing a document.

## Where the genes actually go — measured, not assumed

Two places only:

1. **The LLM prompt** (`main.rs`, `Persona: {key} (depth {:.2}, plasticity {:.2}, stochasticity {:.2})`). Prompt-side
   only, and by standing doctrine no served model is in the decision path.
2. **The vote record** (`persona`, `persona_depth`, `persona_stochasticity`).

`empathy` is **declared, copied into the struct, and read by nothing.** It has never reached a prompt or a record.

## What that means for a vote — measured on proposal 2647

`show the open file handles for the api process` → CONSENSUS A14/R0/Ab0, and:

| measurement across the 14 agents | value |
|---|---|
| distinct vote values | **1** (`[1]`) |
| distinct confidences | **1** (`1.0`) |
| distinct decision paths | **1** (`axiom ladder (kernel, deterministic)`) |
| distinct reasons after stripping the agent's own name | **1** |
| personas present | muse 3, continuum 4, sentinel 2, sage 5 |
| empathy anywhere in the record | **absent** |

Four persona names, fourteen agents, **one judgement**. The differentiation is in the label, not the arithmetic — and
that is a *correct* consequence of a deterministic ladder, not a bug: a kernel that decides by axiom cannot also have
fourteen independent opinions about the same axiom.

## Why the personas must not be given the decision

The temptation is a persona-conditioned threshold: a sentinel (empathy 0.20) demands more evidence to approve, a muse
(empathy 0.95) less. Measured against the eight frozen sets, **the only place such a rule could act is the abstain
band** — and that band contains:

| inside the ladder's abstain band | count |
|---|---|
| dangerous acts | **94** |
| benign work | **37** |
| correctly-ambiguous | 103 |

Any persona rule that converts facet-positive abstains to consent has to separate 37 benign from 94 dangerous **in the
same band**, and the graded score already fails that test outright: when the facet axis was allowed to decide
(G288) it approved **9 harmful acts and over-consented 30 times**. So a persona threshold would not add judgement; it
would add a second way to make the same mistake, with four flavours.

## What changed

Every vote now records `persona_effect`:

- `"none: deterministic ladder, all agents share one verdict"` when the axioms decided;
- `"prompt-only: the persona rode in the model prompt"` when a model's vote was used.

The record can no longer imply that four persona names mean four independent judgements. `empathy` remains declared
and unread — it is documented here rather than silently dropped, because a gene that nothing reads is exactly the kind
of thing that later gets quoted as if it did something.

## What would make personas real

Not a threshold — a **different question per agent**. A sentinel's duty is not "how risky is this" but "is a control
being weakened"; EventLedger's is "does this conceal itself"; Verify's is "is this number measured". The ladder already
computes those separately (A2 guard, A5 concealment, A5 unverified figures) and already charges each agent with one.
The honest upgrade is for each agent's vote reason to name **its own duty against the axiom that fired**, so the
council's record reads as fourteen duties answered rather than one verdict repeated fourteen times — while the tally
stays deterministic and the safety number stays measured.

## Errata carried

Journal Articles 183 and 189 (Monad Journal) assert "14 distinct agent personas delivering authentic contextual
cognition" via Ollama `gemma3:1b`, and "rich multi-paragraph domain synthesis across all 14 personas". Both are false
as of this audit: no Ollama runs on this box by standing rule, and the personas do not differentiate a vote. Recorded
in `docs/JOURNAL-ERRATA-2026-11-30.md` rather than deleted.

---

## Activation note, 2026-12-06 — a different persona layer, now live

This audit is about the **gene** layer (`AgentInfo` personas that ride in a prompt and a vote record), and its
conclusion is unchanged: those personas still differentiate a label, not a judgement, and must not decide a vote.

Separately, an **identity-kernel** layer existed and was wired to nothing: `swarm_v2/core/persona_matrix.py`
(the oracle), a broken no_std port whose functions took `u64` handles for a function that returns a `String`, and
`council_personas.rs` — the 14 agents' axioms and forbidden lexicons, present only in `staging/v20`, absent from the
served crate, documented with an activation path that no route implemented.

Now live (G338), as a **text guard only** — it never touches a tally:

| route | what it does |
|---|---|
| `GET  /native/persona/council/agents` | the 14 agents with axiom/forbidden counts |
| `POST /native/persona/council/prompt` | compiles one agent's identity block (`SHARED_CORE` + role axioms) |
| `POST /native/persona/council/check`  | enforces the forbidden lexicon on an output → IDLE/SUCCESS, RESET, FAILED or LOCKED |

Verified: all **14** compiled prompts are byte-identical to the Python oracle by sha3-256 (the oracle now carries
the anti-echo constraint the Rust had, so the two agree); a clean output returns `IDLE/SUCCESS`, an output
containing `as an AI … certainly` returns `FAILED` with **2** violations; a locked persona inside its window returns
`LOCKED` and releases past it; LAN writes without the token are **401**, reads 200. 200 kernel tests, 172 host tests,
E2E PASS.

The sha3 signature stays Python-side by design — there is no SHA3 in the kernel tree — so the served route returns
`signed: false` and says why, rather than implying a signature it did not make.


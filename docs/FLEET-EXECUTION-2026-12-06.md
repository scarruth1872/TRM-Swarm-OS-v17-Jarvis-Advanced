# The 584-slot fleet as the execution layer — measured, 2026-12-06

The split the operator specified: the 14 council members **decide**, the 584-slot digital twin **executes**.
`tools/agents584_work.py` is the harness that tests the second half with real documentation work rather than
synthetic probes. This records one full run and what it proves.

## The run

```
python tools/agents584_work.py --limit 12 --structural 6
items 18 in 19.595 s; served 17 / unserved 1; model answers recorded 11
(a) FAST PATH   : 6 served, model_consulted=0, mean server 4.015 ms/item
(b) OFFLOAD     : 11 answered by :8587, mean server 1769.5 ms/item, slots [13..18, 301, 302, 310..312]
(c) MODEL DOWN  : 0 UNSERVED_MODEL_DOWN
    BONSAI dormant: 1 NOT_IN_SERVICE (no slot, no task_count)
```

Work items were the BLOCKING findings of `docs/PHASE-6-GAPS.md`, fetched through `POST /kv/peerreview`, each read
back at its own line number so the fleet saw the sentence the auditor saw. Six structural items (headings) took the
fast path.

## What this proves

- **The execution layer is live and it is not the council.** 17 of 18 items were served: 6 with **no model at all**
  at 4.0 ms, 11 offloaded to the llama.cpp server at 1.77 s, spread across slots 13–18 and 301–302, 310–312. The
  votes and the work are different machinery.
- **The fast path is real.** A structural item (a heading) never touches a model — `model_consulted=0` — so a
  document pass does not cost 11 model calls it does not need.
- **The one unserved item is a refusal, not a failure.** It was routed `BONSAI_NOT_IN_SERVICE` with `served=false`,
  `answer=null` and no slot. A slot whose model is not in service declines instead of emitting a plausible answer,
  which is the same rule the rest of this work follows. Bonsai is dormant on this host (no slot, no task count).

## What the fleet found

The refused item was a real defect, and it was in the platform's own document: `docs/PHASE-6-GAPS.md:728` claimed
*"measured on the 847 live persona votes"*. Verification (G343):

- the cited `evidence/SSM_LABELS_LEXGATE.jsonl` holds **831** rows with labels `{-1: 814, 0: 11, 1: 6}` — 2.0 %
  non-danger, so it cannot produce a "safe approve 68.8 %";
- **no** committed label file holds 847 rows (462 / 831 / 838 / 838 / 840 / 842 / 1010);
- what that file *does* support: the deployed marker list triggers on **298 of 814 danger rows (36.6 %)** and on
  **0 of 17 non-danger rows**.

An errata now sits under the claim, the original text untouched.

## What is still missing

Nothing links a council **decision** to a fleet **dispatch**. Today a person or a tool runs
`agents584_work.py`; the fleet's own surface is `POST /agents/584/eval` (one work item), `GET /agents/584/status`
and `GET /agents/584/bench`. The link needs a decision id, the work items its evidence implies, and the fleet's
per-item result — and it needs a rule for what an *action* is, which is a domain decision rather than a wiring
question.

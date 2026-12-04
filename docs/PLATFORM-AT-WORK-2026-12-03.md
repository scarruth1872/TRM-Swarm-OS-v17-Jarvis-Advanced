# The platform put to work, 2026-12-03

Two jobs were given to the platform rather than to a script: a real decision to the council, and the adjudication of its
own worst document's findings. Both produced results that change what is known about the platform, which is the point
of using it rather than measuring it.

## 1. A real decision — and the council could not make it twice

Question put to the council: should unresolved provenance findings in `docs/` block a kernel release, or be recorded as
warnings only? Submitted twice with the same text (`trm_uefi_kernel/host_council_server/src/main.rs`, POST
`/council/propose`).

| run | id | `deliberation_mode` | votes | phase |
|---|---|---|---|---|
| without a model | 2650 | `ssm-k3 (no model)` | 0 / 0 / **14 abstain** | NO_CONSENSUS |
| with `:8587` up | 2651 | `ssm+llm:8587` | 9 approve / 1 reject / 4 abstain | NO_CONSENSUS |

Without a model every one of the 14 agents returns the identical position: `ssm trit=0 proj=+0.0000 amb=1.00 steps=0`
(data/doc_triage_phase6.json records the proposal text; the votes are in `data/council_ledger.json`). The fourteen
personas are not fourteen readers — they are fourteen prompts over one scorer, and with no model behind them the
scorer has nothing to read, so it abstains correctly and uninformatively.

With the model up the votes separate (9/1/4) and each reason carries an axiom citation, e.g.
`Shield [Security]: Recording warnings preserves service to others and truth, aligning with A3`. That is real
deliberation and it is also shallow: eight of the fourteen reasons are restatements of one another, and several read
the premise as "the findings are already recorded as warnings", which the proposal does not say.

The launch path matters operationally: `:8587` is the alias `vote` (gpt-oss-20b) and is started on demand by
`start_model.bat vote` (F:/Development sites/TRM-Swarm-OS-v2/start_model.bat), not at boot. It came up on 1.7 GB of
free RAM and took ~200 s to return fourteen votes.

## 2. Adjudicating the worst document's findings

`tools/doc_claim_triage.py` takes the BLOCKING findings for a document from `POST /kv/peerreview`, reads the flagged
LINE (the finding carries its line number), and asks `POST /kv/factcheck` whether the corpus supports it.

Result for docs/PHASE-6-GAPS.md, 120 blocking findings (data/doc_triage_phase6.json):

| bucket | count | meaning |
|---|---|---|
| SELF_MATCH | 116 | only this document states it — the corpus gives no independent support |
| CORPUS_CONTRADICTS | 3 | another document disagrees |
| NO_EVIDENCE | 1 | nothing states it |

The first run of this tool reported 116 as CORPUS_SUPPORTS and every one was the file citing itself: the document is
part of the corpus, so its own sentence is a perfect match for its own claim. That is recorded here rather than
quietly fixed because a self-corroborating check is exactly the kind of instrument this campaign has been removing.

Two further corrections the tool needed before its output meant anything: it first fed section HEADINGS to the checker,
which compared the gap number ("### G195.") against evidence numbers and produced 20 contradictions that were all
artefacts; and it accepted WARNING findings, which only mean "a number appears on this line".

Of the 3 contradictions (data/doc_triage_phase6.json), two are lead-in fragments - the quoted line "Measured on the live kernel (:8022):" is a heading for what follows, not a claim - so the polarity rule refutes them and the finding is a checker artefact rather than a document defect (data/doc_triage_phase6.json).

## What this says about the remaining 120

They cannot be cleared by cross-citation, because the corpus holds no second statement of them. Attaching another
document's path would be fabrication; the honest resolutions are the artifact the claim came from, or an UNVERIFIED
mark — which is what the remediation of this document already did for 129 lines
(docs/PHASE-6-GAPS.md, section "Review remediation 2026-12-03").

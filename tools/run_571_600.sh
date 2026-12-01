#!/usr/bin/env bash
# run_571_600.sh — every task 571-600 executed BY THE PLATFORM via its own verify harnesses.
# Nothing here implements a capability: it drives tools/*_verify.py against :8022 and records what came back.
set -u
cd "F:/Development sites/TRM-Swarm-OS-v2"
PY=/c/Users/shawn/AppData/Local/Programs/Python/Python312/python
OUT="$HOME/AppData/Local/hermes/cache/scratch/tasks_571_600.log"
RES="$HOME/AppData/Local/hermes/cache/scratch/tasks_571_600.jsonl"
: > "$OUT"; : > "$RES"

rails() {
  local s core gpu soc clk
  s=$(curl -s -m 12 http://127.0.0.1:8022/system)
  [ -z "$s" ] && { echo "$1 NA NA NA NA"; return; }
  core=$(printf '%s' "$s" | grep -o '"v_core":[0-9][0-9.]*' | head -1 | cut -d: -f2)
  gpu=$(printf '%s' "$s"  | grep -o '"v_gpu":[0-9][0-9.]*'  | head -1 | cut -d: -f2)
  soc=$(printf '%s' "$s"  | grep -o '"v_soc":[0-9][0-9.]*'  | head -1 | cut -d: -f2)
  clk=$(printf '%s' "$s"  | grep -o '"cpu_clock_mhz":[0-9][0-9.]*' | head -1 | cut -d: -f2)
  echo "$1 ${core:-NA} ${gpu:-NA} ${soc:-NA} ${clk:-NA}"
}

TOOLS="reasoning_verify reasoning_cbr_verify reasoning_analogical_verify reasoning_abduction_verify
reasoning_temporal_verify reasoning_spatial_verify reasoning_suite_verify
reading_document_verify reading_qa_verify reading_summarize_verify reading_evidence_verify
reading_claim_verify reading_suite_verify reading_scientific_verify reading_recommend_verify
reading_contradiction_verify reading_synthesis_verify
kv_factcheck_verify kv_consistency_verify kv_source_verify kv_conflict_verify kv_uncertainty_verify
kv_suite_verify kv_report_verify kv_peerreview_verify kv_reproducibility_verify kv_retraction_verify"

echo "RAILS_START $(rails start)" | tee -a "$OUT"

for t in $TOOLS; do
  f="tools/$t.py"
  if [ ! -f "$f" ]; then echo "MISSING $t" | tee -a "$OUT"; continue; fi
  s=$(date +%s%N)
  out=$(timeout 300 "$PY" "$f" 2>&1)
  rc=$?
  ms=$(( ( $(date +%s%N) - s ) / 1000000 ))
  # a verdict is the tool's own last non-empty line, plus its exit code
  last=$(printf '%s\n' "$out" | grep -v '^[[:space:]]*$' | tail -1 | cut -c1-150)
  # Word boundaries matter: the previous pattern was `MISMATCH` with none, so a harness line saying
  # "preview mismatches 0" counted as a failure while its own verdict said PASS. Three harnesses reported
  # fails=1 beside RESULT: PASS for exactly that reason.
  fails=$(printf '%s' "$out" | grep -ciE "\bFAIL(ED|URE)?\b|\bMISMATCH\b|TRACE_ERROR" || true)
  # A harness whose counter says it failed and whose verdict says PASS is contradicting itself. Surface it
  # instead of letting the verdict win.
  contra=""
  if [ "$fails" -gt 0 ] && printf '%s' "$last" | grep -qi "PASS"; then contra=" CONTRADICTION"; fi
  echo "TOOL $t rc=$rc ms=$ms fails=$fails verdict=$last$contra" | tee -a "$OUT"
  printf '{"tool":"%s","rc":%d,"ms":%d,"fails":%d,"verdict":%s}\n' \
    "$t" "$rc" "$ms" "$fails" "$(printf '%s' "$last" | "$PY" -c 'import json,sys; print(json.dumps(sys.stdin.read().strip()))')" >> "$RES"
  printf '%s\n' "$out" > "$HOME/AppData/Local/hermes/cache/scratch/tool_$t.out"
done

echo "RAILS_END $(rails end)" | tee -a "$OUT"
echo "DONE" | tee -a "$OUT"

"""Prove the ledger writer seals phoenix_status from content — the path app_v2_lifespan relies on.

app_v2.py:357 writes a WARNING shutdown with NO explicit phoenix_status, so its correctness rests entirely on the
writer's derivation. No WARNING has been written since the fix, so the path is unexercised: this writes the three
records the ledger skill prescribes (WARNING, INFO, forced explicit) into a TEMP ledger and asserts the statuses plus
an intact chain, without touching the live file.
"""
import hashlib, json, os, sys
from pathlib import Path

# the probe lives outside the repo, so the repo root comes from the working directory
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from swarm_v2.core.cognitive_ingestion_engine import SystemEventLedger  # noqa: E402

TMP = Path(os.environ.get("TMPDIR") or ".") / "ledger_probe.jsonl"
if TMP.exists():
    TMP.unlink()

led = SystemEventLedger(path=str(TMP))
# exactly the call shape app_v2.py:357 uses — severity WARNING, no explicit status
led.record("SYSTEM", "Swarm OS Kernel shutdown initiated", source="app_v2_lifespan", severity="WARNING")
led.record("SYSTEM", "probe info event", source="probe", severity="INFO")
led.record("SYSTEM", "probe forced status", source="probe", severity="INFO", phoenix_status="PARTIAL")

recs = [json.loads(l) for l in TMP.read_text(encoding="utf-8").splitlines() if l.strip()]
GENESIS = SystemEventLedger.GENESIS_HASH
chain_ok = recs[0]["prev_hash"] == GENESIS and all(
    recs[i]["prev_hash"] == recs[i - 1]["hash"] for i in range(1, len(recs)))
hash_ok = all(
    hashlib.sha256(json.dumps({k: v for k, v in r.items() if k != "hash"}, sort_keys=True).encode()).hexdigest()
    == r["hash"] for r in recs)

checks = [
    ("WARNING with no explicit status -> PARTIAL", recs[0]["phoenix_status"] == "PARTIAL", recs[0]["phoenix_status"]),
    ("INFO -> CONFIRMED", recs[1]["phoenix_status"] == "CONFIRMED", recs[1]["phoenix_status"]),
    ("explicit status wins", recs[2]["phoenix_status"] == "PARTIAL", recs[2]["phoenix_status"]),
    ("chain intact", chain_ok, f"{len(recs)} records"),
    ("hashes rederive", hash_ok, "sha256 sort_keys"),
]
for name, ok, got in checks:
    print(f"  {'PASS' if ok else 'FAIL'}  {name:<44} {got}")
print("RESULT:", "PASS" if all(c[1] for c in checks) else "FAIL", f"({sum(c[1] for c in checks)}/{len(checks)})")
TMP.unlink(missing_ok=True)
sys.exit(0 if all(c[1] for c in checks) else 1)

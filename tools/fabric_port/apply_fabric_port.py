"""Apply the fabric port to the v20 kernel tree: additive, idempotent, backed up.

Two insertions only:
  1. four `mod` declarations
  2. one early-return block after the auth gate, before the route chain

Everything else is new files, so the existing 5,000-line route chain is untouched.
"""
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(r"C:\Users\shawn\Downloads\TRM-Swarm-OS-v19-Sovereign-Private-main\TRM-Swarm-OS-v19-Sovereign-Private-main")
KERNEL = ROOT / "trm_uefi_kernel" / "host_council_server"
MAIN = KERNEL / "src" / "main.rs"

MOD_ANCHOR = "mod council_expiry;"
GATE_ANCHOR = "    // The unclaimed-path sentinel."
MAIN_ANCHOR = "fn main() {"

# Without this the ported node serves the fabric but never MONITORS it: the scorecard would only run when a human asked,
# and a peer outage would go unrecorded. Third insertion, same rule - additive and idempotent.
WATCH_CALL = """
    // FABRIC WATCH (G358): re-measure the fabric scorecard on a clock and record what changed.
    {
        let secs = std::env::var("TRM_FABRIC_WATCH_SECS")
            .ok()
            .and_then(|v| v.trim().parse::<u64>().ok())
            .unwrap_or(300);
        crate::fabric_dispatch::spawn_watch(secs);
    }
"""

BLOCK = '''    // FABRIC SURFACE (G356, ported from the desktop): one route to any node, signed envelopes, capability routing
    // and a ledger view. Handled here - after the auth gate, before the route chain - so the chain below is not
    // touched. `None` means "not a fabric path" and the kernel proceeds exactly as it did before this port.
    if let Some((payload, code)) = crate::fabric_port::handle(&method, &url, &mut request) {
        let body = serde_json::to_string(&payload).unwrap_or_else(|_| "{}".to_string());
        let _ = request.respond(
            Response::from_string(body)
                .with_status_code(code)
                .with_header(Header::from_bytes(&b"Content-Type"[..], &b"application/json"[..]).unwrap()),
        );
        return;
    }

'''


def main() -> int:
    text = MAIN.read_text(encoding="utf-8")
    if all(marker in text for marker in ("mod fabric_port;", "fabric_port::handle", "spawn_watch")):
        print("already applied (modules, route block and watch start all present) - nothing to do")
        return 0

    for anchor in (MOD_ANCHOR, GATE_ANCHOR):
        if text.count(anchor) != 1:
            print(f"ABORT: anchor {anchor!r} appears {text.count(anchor)} times, expected exactly 1")
            return 2

    backup = MAIN.with_suffix(f".rs.bak-fabric-{time.strftime('%Y%m%d-%H%M%S')}")
    shutil.copy2(MAIN, backup)
    print(f"backup: {backup.name}")

    if "mod fabric_port;" not in text:
        text = text.replace(MOD_ANCHOR, MOD_ANCHOR + "\nmod fabric_crypto;\nmod fabric_dispatch;\nmod fabric_ledger;\nmod fabric_port;", 1)
        print("inserted 4 mod declarations")

    if "fabric_port::handle" not in text:
        text = text.replace(GATE_ANCHOR, BLOCK + GATE_ANCHOR, 1)
        print("inserted the early-return block after the auth gate")

    if "spawn_watch" not in text:
        if text.count(MAIN_ANCHOR) != 1:
            print(f"ABORT: {MAIN_ANCHOR!r} appears {text.count(MAIN_ANCHOR)} times; cannot place the watch start")
            return 3
        text = text.replace(MAIN_ANCHOR, MAIN_ANCHOR + WATCH_CALL, 1)
        print("inserted the fabric watch start into main()")

    MAIN.write_text(text, encoding="utf-8")
    print("main.rs patched")
    return 0


if __name__ == "__main__":
    sys.exit(main())

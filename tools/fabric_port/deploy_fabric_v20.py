"""Build the v20 kernel with the fabric surface and deploy it as a pinned release, without a BOM.

Written in Python because two PowerShell writes put a UTF-8 BOM on current.json and trm_binds.json, and the supervisor
then refused both files and fell back to the flat (old) binary - which is why /fabric/* answered 404 after a build that
had succeeded. json.dump writes no BOM.
"""
import hashlib
import json
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(r"C:\Users\shawn\Downloads\TRM-Swarm-OS-v19-Sovereign-Private-main\TRM-Swarm-OS-v19-Sovereign-Private-main")
KERNEL = ROOT / "trm_uefi_kernel" / "host_council_server"


def ps(cmd: str) -> str:
    r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True)
    return (r.stdout or "") + (r.stderr or "")


def main() -> int:
    print("== 1. build")
    # cargo on this box is a .cmd launcher (the .exe shims were 0 bytes), and CreateProcess needs a shell to run one.
    b = subprocess.run("cargo build --release --offline", cwd=str(KERNEL), capture_output=True, text=True, shell=True)
    if b.returncode != 0:
        print((b.stderr or "")[-2500:])
        print(f"BUILD FAILED rc={b.returncode}")
        return 1
    exe = KERNEL / "target" / "release" / "host_council_server.exe"
    print(f"   built {exe.stat().st_size} B")

    print("== 2. stage as a pinned release")
    sha = hashlib.sha256(exe.read_bytes()).hexdigest()
    dest = ROOT / "bin" / "releases" / sha[:8]
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy2(exe, dest / "host_council_server.exe")
    print(f"   sha256={sha}")
    print(f"   staged {dest}")

    print("== 3. current.json (no BOM)")
    cur = ROOT / "bin" / "current.json"
    prev = {}
    if cur.exists():
        try:
            prev = json.loads(cur.read_text(encoding="utf-8-sig"))
        except Exception:
            prev = {}
    obj = {
        "sha256": sha,
        "path": f"bin/releases/{sha[:8]}/host_council_server.exe",
        "built_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "size": exe.stat().st_size,
    }
    if prev.get("path"):
        obj["prev_path"] = prev["path"]
        obj["prev_sha256"] = prev.get("sha256")
    cur.write_text(json.dumps(obj, indent=1) + "\n", encoding="utf-8")
    print("   " + json.dumps(obj)[:160])

    print("== 4. restart the supervisor generation (watchdog FIRST, or it resurrects a second one)")
    # Measured 2026-12-07: stopping only the supervisor let TRM-Swarm-Supervisor-Watchdog relaunch one mid-restart, so
    # two supervisors ran - one with stale binds (loopback only) driving the OLD release while current.json named the
    # new one. The watchdog must be down for the whole window.
    for task in ("TRM-Swarm-Supervisor-Watchdog", "TRM-Swarm-Supervisor"):
        ps(f"Stop-ScheduledTask -TaskName '{task}' -ErrorAction SilentlyContinue")
    ps("Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -match 'swarm_supervisor' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }")
    time.sleep(3)
    ps("Get-Process host_council_server -ErrorAction SilentlyContinue | Stop-Process")
    time.sleep(3)
    # A stale listener is why a correctly-bound kernel never starts: measured 2026-12-07, a loopback-only kernel held
    # 8022, the new one failed to bind, and the supervisor adopted the stale process ("already active ... adopted PID").
    # Refuse to start until the port is genuinely free.
    for i in range(30):
        held = ps("(Get-NetTCPConnection -State Listen -LocalPort 8022 -ErrorAction SilentlyContinue | Measure-Object).Count").strip()
        if held in ("", "0"):
            print(f"   port 8022 free after {i}s")
            break
        ps("Get-NetTCPConnection -State Listen -LocalPort 8022 -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }")
        time.sleep(1)
    else:
        print("   PORT 8022 STILL BUSY - refusing to start a kernel that would silently fall back to loopback")
        return 3

    ps("Start-ScheduledTask -TaskName 'TRM-Swarm-Supervisor'")
    time.sleep(5)
    ps("Start-ScheduledTask -TaskName 'TRM-Swarm-Supervisor-Watchdog'")
    for i in range(40):
        time.sleep(2)
        out = ps("try { (Invoke-RestMethod -TimeoutSec 3 -Uri 'http://127.0.0.1:8022/health').kernel } catch { '' }").strip()
        if out:
            print(f"   health after {(i + 1) * 2}s: {out}")
            break

    n_sup = ps("(Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -match 'swarm_supervisor' }).Count")
    print(f"   supervisors running: {n_sup.strip()}")
    print("== 5. running binary + listeners")
    print("   " + ps("(Get-Process host_council_server -ErrorAction SilentlyContinue | ForEach-Object { $_.Id.ToString() + ' ' + $_.Path }) -join \"`n   \"").strip())
    print("   " + ps("(Get-NetTCPConnection -State Listen -LocalPort 8022 -ErrorAction SilentlyContinue | ForEach-Object { $_.LocalAddress + ':8022' }) -join ', '").strip())

    lis = ps("(Get-NetTCPConnection -State Listen -LocalPort 8022 -ErrorAction SilentlyContinue | ForEach-Object { $_.LocalAddress }) -join ','").strip()
    print(f"   listeners: {lis}")
    if "127.0.0.1" not in lis or lis.count(".") < 6:
        print("   WARNING: the tailnet bind is missing - this node will be UNREACHABLE from its peers")

    print("== 6. this node's own ledger leg must name ITSELF")
    out = ps("(Invoke-RestMethod -TimeoutSec 40 -Uri 'http://127.0.0.1:8022/fabric/ledger').origins[0] | ConvertTo-Json -Depth 3 -Compress")
    print("   " + out.strip()[:220])
    return 0


if __name__ == "__main__":
    sys.exit(main())

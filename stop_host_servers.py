"""Stop host_council_server + trm_companion_bridge (and their pwsh wrappers) so the
release binaries can be relinked, then report what is left running.

Targeted by command line so trm_swarm_boot.exe and unrelated pwsh (npm run dev) survive.
"""
import re
import subprocess
import time

TARGETS = ("host_council_server", "trm_companion_bridge")
KEEP = ("trm_swarm_boot", "npm run dev", "trm_companion_proxy")


def processes():
    # wmic is gone from Windows 11; Get-CimInstance reads the same Win32_Process
    # fields on the server side. Rows are 'pid|name|cmdline' with whitespace and
    # pipes collapsed, so a multi-line command line cannot split a row. `$PID`
    # drops this query's own powershell child, whose command line contains the
    # target names and would otherwise match is_target().
    out = subprocess.run(
        ['powershell', '-NoProfile', '-Command',
         "Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID } "
         "| ForEach-Object { '{0}|{1}|{2}' -f $_.ProcessId, $_.Name, "
         "((($_.CommandLine -replace '\\s+',' ')) -replace '\\|',' ') }"],
        capture_output=True, text=True).stdout
    rows = []
    for line in out.splitlines():
        parts = line.strip().split('|', 2)
        if len(parts) < 3:
            continue
        pid, name, cmd = parts[0].strip(), parts[1], parts[2]
        if pid.isdigit():
            rows.append((int(pid), name, cmd))
    return rows


def is_target(cmd):
    if any(k in cmd for k in KEEP):
        return False
    return any(t in cmd for t in TARGETS)


killed = []
for _ in range(4):
    found = [(p, n, c) for p, n, c in processes() if is_target(c)]
    if not found:
        break
    # kill exes first, then wrappers
    for p, n, c in sorted(found, key=lambda r: "exe" not in r[1]):
        r = subprocess.run(['taskkill', '/PID', str(p), '/F'], capture_output=True, text=True)
        if 'SUCCESS' in (r.stdout + r.stderr):
            killed.append((p, n))
    time.sleep(1.5)

print("killed:", killed if killed else "nothing")
print("still running:")
for p, n, c in processes():
    if is_target(c):
        print(f"  {p:>7} {n}")

"""Stop the companion proxy (port 3001) so it can be restarted with the corrected
health port list. Matches by command line so nothing else is touched."""
import re
import subprocess
import time

for attempt in range(6):
    # wmic is gone from Windows 11; Get-CimInstance filters on the same
    # Win32_Process.CommandLine. `$PID` drops this query's own powershell child,
    # whose command line contains the LIKE pattern.
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "Get-CimInstance Win32_Process -Filter \"CommandLine LIKE '%trm_companion_proxy%'\" "
         "| Where-Object { $_.ProcessId -ne $PID } "
         "| ForEach-Object { '{0}|{1}' -f $_.ProcessId, $_.Name }"],
        capture_output=True, text=True,
    ).stdout
    pids = []
    for line in out.splitlines():
        parts = line.strip().split("|")
        if len(parts) == 2 and parts[0].strip().isdigit() and "python" in parts[1].lower():
            pids.append(parts[0].strip())
    if not pids:
        print(f"round {attempt}: no proxy running")
        break
    for p in pids:
        r = subprocess.run(["taskkill", "/PID", p, "/F"], capture_output=True, text=True)
        print(f"  killed {p}: {(r.stdout or r.stderr).strip()[:60]}")
    time.sleep(1)

# confirm the port is actually released
for _ in range(10):
    ns = subprocess.run(["netstat", "-ano"], capture_output=True, text=True).stdout
    if not any(":3001" in l and "LISTENING" in l for l in ns.splitlines()):
        print("port 3001 FREE")
        break
    time.sleep(1)
else:
    print("port 3001 STILL HELD")

@echo off
REM Start the native council server on the LAN so the laptop can reach it.
REM
REM Why this file exists: the server refuses to bind off-loopback without COUNCIL_AUTH_TOKEN (FATAL, by design),
REM and a plain restart with neither variable silently falls back to 127.0.0.1 - which looks like the laptop
REM "losing" the platform rather than a configuration drift. Both variables must be set on every start.
REM
REM Posture this produces (measured 2026-12-06):
REM   LAN  http://<this-host>:8022/health  -> 200
REM   write from the LAN without the token -> 401
REM   write from the LAN with the token    -> 200
REM   loopback writes are still exempt (TRM_LOOPBACK_TRUST=local); do NOT tighten that while Jarvis (:3000)
REM   proxies /api to :8022, because it does not send the header.
setlocal
set "TRM_BIND_HOST=0.0.0.0"
set "TRM_FABRIC_WATCH_SECS=120"
set "TRM_CADENCE_WORKERS=8"
set "TOKEN_FILE=C:\ProgramData\trm\council_token.txt"
if not exist "%TOKEN_FILE%" (
  echo FATAL: %TOKEN_FILE% missing - refusing to bind the LAN unauthenticated.
  exit /b 1
)
set /p COUNCIL_AUTH_TOKEN=<"%TOKEN_FILE%"
set "EXE=%~dp0trm_uefi_kernel\host_council_server\target\release\host_council_server.exe"
if not exist "%EXE%" (
  echo FATAL: %EXE% not found - build it first: cargo build --release --offline
  exit /b 1
)
REM Refuse to start over a live listener. Windows lets one process bind 0.0.0.0:8022 and another bind
REM 127.0.0.1:8022 at the same time, and loopback then goes to the MORE SPECIFIC binding - measured 2026-12-06:
REM two instances ran for minutes, loopback probes answered the older one while LAN probes answered the newer one,
REM and BOTH wrote the council ledger.
REM Check for a second SERVER, not for the port: tailnet_bridge.py legitimately listens on :8022 at the Tailscale
REM address, so a port test refuses to start on a healthy host. Measured 2026-12-06.
tasklist /FI "IMAGENAME eq host_council_server.exe" 2>nul | findstr /I "host_council_server.exe" >nul 2>&1
if not errorlevel 1 (
  echo REFUSING: a host_council_server.exe is already running. Two instances can bind 0.0.0.0 and 127.0.0.1 at
  echo the same time, loopback then reaches the older one, and BOTH write the council ledger. Stop it first.
  exit /b 1
)
REM Detach through PowerShell's Start-Process. `start "" /b` leaves the child attached to this console, and when the
REM caller's shell exits the server goes with it - measured 2026-12-06.
powershell -NoProfile -Command "Start-Process -FilePath '%EXE%' -WindowStyle Hidden" || (
  echo FATAL: could not start %EXE%
  exit /b 1
)
echo Started on 0.0.0.0:8022 with token auth for off-box writes.

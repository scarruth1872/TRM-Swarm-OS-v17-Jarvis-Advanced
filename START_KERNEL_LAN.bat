@echo off
REM Start the native council server on the LAN so the laptop can reach it.
REM
REM Why this file exists: the server refuses to bind off-loopback without COUNCIL_AUTH_TOKEN (FATAL, by design),
REM and a plain restart with neither variable silently falls back to 127.0.0.1 — which looks like the laptop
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
set "TRM_CADENCE_WORKERS=8"
set "TOKEN_FILE=C:\ProgramData\trm\council_token.txt"
if not exist "%TOKEN_FILE%" (
  echo FATAL: %TOKEN_FILE% missing - refusing to bind the LAN unauthenticated.
  exit /b 1
)
set /p COUNCIL_AUTH_TOKEN=<"%TOKEN_FILE%"
set "EXE=%~dp0..\trm_uefi_kernel\host_council_server\target\release\host_council_server.exe"
if not exist "%EXE%" (
  echo FATAL: %EXE% not found - build it first: cargo build --release --offline
  exit /b 1
)
REM Detach through PowerShell's Start-Process. `start "" /b` leaves the child attached to this console, and when the
REM caller's shell exits the server goes with it - measured 2026-12-06: the batch form returned with :8022 dead while
REM the same env launched via Start-Process stayed up.
powershell -NoProfile -Command "Start-Process -FilePath '%EXE%' -WindowStyle Hidden" || (
  echo FATAL: could not start %EXE%
  exit /b 1
)
echo Started on 0.0.0.0:8022 with token auth for off-box writes.

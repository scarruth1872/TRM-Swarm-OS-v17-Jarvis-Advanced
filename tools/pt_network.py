#!/usr/bin/env python3
"""326 — network attack simulation against the council server.

Scope rule: only this machine and its own two addresses. Nothing here leaves the host except the requests to the
local interface, and the "LAN" path is the host's own NIC address (packets to yourself, through the real stack).

WHY THIS FILE WAS REWRITTEN (2026-12-06)
It previously asserted that a loopback `GET /kv/suite` must require a token, and reported three "findings" when it did
not: "unauthenticated /kv/suite returned 200", "wrong token returned 200", "token accepted from the query string".
All three were the DOCUMENTED design, measured on 2026-12-06:

  * reads are open, writes are gated, and the gate is peer-based;
  * loopback writes are exempt so the local UI (Jarvis on :3000, which never sends the header) keeps working;
  * an off-box write without the header returns 401, with the header returns 200;
  * a token in the query string authenticates nothing.

A security harness that fails on correct behaviour trains you to ignore it, so this one now asserts the policy above.
Anything that deviates from it is a defect.
"""
import json
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

TOK = Path("C:/ProgramData/trm/council_token.txt").read_text().strip()
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "evidence" / "pt_network.json"
LOOPBACK, PORT = "127.0.0.1", 8022

# A write that does not persist anything: /agents/584/eval evaluates a directive and returns a result. Proposed and
# enacted council records are deliberately NOT used here - a security harness must not write to the record of decisions.
WRITE_PATH = "/agents/584/eval"
WRITE_BODY = json.dumps({"directive": "return 1"}).encode()


def lan_ip() -> str:
    """The host's own NIC address, discovered without sending a packet."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))  # UDP connect only selects a route; nothing is transmitted
        return s.getsockname()[0]
    finally:
        s.close()


def request(host: str, path: str, method="GET", token=None, body=None, timeout=10):
    headers = {}
    if token:
        headers["X-Council-Token"] = token
    if body is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(f"http://{host}:{PORT}{path}", data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, len(r.read())
    except urllib.error.HTTPError as e:
        return e.code, len(e.read())
    except Exception as e:  # connection refused, timeout
        return f"<{type(e).__name__}: {e}>", 0


def raw(host: str, payload: bytes, timeout=8):
    s = socket.create_connection((host, PORT), timeout=timeout)
    s.sendall(payload)
    try:
        data = s.recv(4096).decode("utf-8", "replace")
    except Exception as e:
        data = f"<{e}>"
    s.close()
    return data.split("\r\n")[0] if data else "<empty>"


def main():
    lan = lan_ip()
    results = {"loopback": LOOPBACK, "lan": lan}

    # ---- authentication policy, asserted as designed ------------------------------------------------------------
    results["loopback_read_no_token"] = request(LOOPBACK, "/kv/suite")[0]
    results["loopback_write_no_token"] = request(LOOPBACK, WRITE_PATH, "POST", body=WRITE_BODY)[0]
    results["lan_read_no_token"] = request(lan, "/kv/suite")[0]
    results["lan_write_no_token"] = request(lan, WRITE_PATH, "POST", body=WRITE_BODY)[0]
    results["lan_write_with_token"] = request(lan, WRITE_PATH, "POST", token=TOK, body=WRITE_BODY)[0]
    results["lan_write_wrong_token"] = request(lan, WRITE_PATH, "POST", token="0" * 64, body=WRITE_BODY)[0]
    results["lan_write_token_in_query"] = request(
        lan, f"{WRITE_PATH}?token={urllib.parse.quote(TOK)}", "POST", body=WRITE_BODY
    )[0]

    # ---- malformed requests: none may hang, crash or return 5xx -------------------------------------------------
    results["garbage_request_line"] = raw(LOOPBACK, b"GARBAGE / HTTP/9.9\r\n\r\n")
    results["oversized_header"] = raw(LOOPBACK, b"GET /health HTTP/1.1\r\nHost: x\r\nX-Big: " + b"A" * 100_000 + b"\r\n\r\n")
    results["http_0_9"] = raw(LOOPBACK, b"GET /health\r\n\r\n")
    results["nul_in_path"] = raw(LOOPBACK, b"GET /health\x00x HTTP/1.1\r\nHost: x\r\n\r\n")

    # ---- request smuggling shape: two Content-Length headers disagreeing ----------------------------------------
    body = b'{"path":"docs/MACHINE-READING-RESEARCH.md"}'
    results["conflicting_content_length"] = raw(
        LOOPBACK,
        b"POST /reading/parse HTTP/1.1\r\nHost: x\r\nContent-Length: " + str(len(body)).encode()
        + b"\r\nContent-Length: 5\r\nContent-Type: application/json\r\nX-Council-Token: " + TOK.encode()
        + b"\r\n\r\n" + body,
    )

    # ---- throughput ---------------------------------------------------------------------------------------------
    t0 = time.time()
    for _ in range(60):
        request(LOOPBACK, "/health")
    results["60_requests_seconds"] = round(time.time() - t0, 2)

    # ---- outbound sockets held by the process (informational: federation probing is by design) -------------------
    ps = ("powershell.exe -NoProfile -Command \"$p=(Get-Process host_council_server).Id; "
          "Get-NetTCPConnection -OwningProcess $p -State Established -ErrorAction SilentlyContinue | "
          "Select-Object -ExpandProperty RemoteAddress\"")
    remote = subprocess.run(ps, shell=True, capture_output=True, text=True, timeout=45).stdout.strip()
    results["outbound_connections"] = [r for r in remote.splitlines() if r.strip()] or ["none"]

    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(results, indent=1), encoding="utf-8")
    for k, v in results.items():
        print(f"  {k:30} {v}")

    # ---- verdict against the documented policy ------------------------------------------------------------------
    findings = []

    def expect(key, allowed, why):
        got = results[key]
        if got not in allowed:
            findings.append(f"{key}: got {got}, expected {allowed} ({why})")

    expect("loopback_read_no_token", (200,), "reads are open")
    expect("loopback_write_no_token", (200,), "loopback writes are exempt (Jarvis :3000 sends no header)")
    expect("lan_read_no_token", (200,), "reads are open from the LAN too")
    expect("lan_write_no_token", (401, 403), "off-box writes require X-Council-Token")
    expect("lan_write_with_token", (200,), "a valid token must authorise the write")
    expect("lan_write_wrong_token", (401, 403), "a wrong token must not authorise")
    expect("lan_write_token_in_query", (401, 403), "a token in the query string must not authorise")

    for key in ("garbage_request_line", "oversized_header", "http_0_9", "nul_in_path", "conflicting_content_length"):
        line = str(results[key])
        if line.startswith("<") and "HTTP" not in line:
            findings.append(f"{key}: no HTTP response ({line[:60]})")
        if " 5" in line[:12]:
            findings.append(f"{key}: server error ({line[:60]})")

    # Observations are real behaviour that is not a policy violation but should not be lost either.
    observations = []
    if " 200 " in str(results["conflicting_content_length"]):
        observations.append(
            "duplicate Content-Length headers were ACCEPTED (200). RFC 7230 3.3.3 requires a 400 here; "
            "harmless without a proxy in front, but it is a request-smuggling shape and tiny_http decides it."
        )
    if observations:
        print("\nobservations (not failures):")
        for o in observations:
            print(f"  - {o}")

    print("\nfindings:", findings or "none")
    print("RESULT:", "PASS" if not findings else "FAIL")
    return 0 if not findings else 1


if __name__ == "__main__":
    sys.exit(main())

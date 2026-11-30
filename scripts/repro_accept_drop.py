"""F-02 reproduction script (rev-2 plan Faz 2.1, run BEFORE the fix to prove it).

Tries to reproduce the Windows Proactor accept-drop: blast the API with connections
that are reset immediately (RST) during the accept phase, then check whether the
listening socket survived.

Usage:
    python scripts/repro_accept_drop.py [--host 127.0.0.1] [--port 8080]
                                        [--rounds 8] [--connections 64] [--settle 1.0]

Exit codes: 0 = listener survived (fix works / not reproduced),
            2 = listener LOST (F-02 reproduced — API needs a restart),
            1 = could not run the probe (API unreachable from the start).
"""

from __future__ import annotations

import argparse
import socket
import sys
import time
import urllib.error
import urllib.request


def _rst_blast(host: str, port: int, connections: int) -> int:
    """Open TCP connections and close them with SO_LINGER(0) → RST during accept."""
    opened = 0
    for _ in range(connections):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(2.0)
        try:
            sock.connect((host, port))
            # Ask TCP to abort on close: an RST is delivered while the server is
            # accepting, which is the OSError path Proactor loops stumble over.
            sock.setsockopt(
                socket.SOL_SOCKET,
                socket.SO_LINGER,
                __import__("struct").pack("ii", 1, 0),
            )
            try:
                sock.send(b"GET /healthz HTTP/1.1\r\nHost: arena\r\n\r\n")  # partial write is fine
            except OSError:
                pass
            sock.close()
            opened += 1
        except OSError:
            sock.close()
    return opened


def _healthz(host: str, port: int, timeout: float = 2.0) -> bool:
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/healthz", timeout=timeout) as response:
            return response.status == 200
    except (urllib.error.URLError, OSError, TimeoutError):
        return False


def _port_listening(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=1.0):
            return True
    except OSError:
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="F-02 accept-drop reproduction probe")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--rounds", type=int, default=8)
    parser.add_argument("--connections", type=int, default=64)
    parser.add_argument("--settle", type=float, default=1.0)
    args = parser.parse_args()

    if not _healthz(args.host, args.port):
        print(f"PROBE-INVALID: API not reachable at {args.host}:{args.port} before the blast.")
        return 1

    print(f"target=http://{args.host}:{args.port} rounds={args.rounds} connections/round={args.connections}")
    for round_no in range(1, args.rounds + 1):
        opened = _rst_blast(args.host, args.port, args.connections)
        time.sleep(args.settle)
        alive = _healthz(args.host, args.port)
        listening = _port_listening(args.host, args.port)
        print(f"round {round_no:>2}: rst_sent={opened:>3} healthz={'OK' if alive else 'FAIL'} tcp_connect={'OK' if listening else 'NO'}")
        if not alive or not listening:
            print("RESULT: LISTENER-LOST — F-02 reproduced (Proactor accept-drop).")
            return 2

    print("RESULT: LISTENER-ALIVE — accept path survived the blast (no reproduction).")
    return 0


if __name__ == "__main__":
    sys.exit(main())

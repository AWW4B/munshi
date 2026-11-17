"""Prove a running Munshi server works, from outside it. Written to be run later, when the VM is up.

    # with the SSH tunnel open (see deploy/TESTING.md)
    python scripts/smoke_prod.py --base http://localhost:8080
    python scripts/smoke_prod.py --base http://localhost:8080 --username <user> --password-env SMOKE_PASSWORD

It talks HTTP only. It never connects to a database, never reads a wallet, and never needs a credential of its own
beyond the account you give it. Without an account it runs the checks that need no sign-in and says which it
skipped.

A password is read from an environment variable you name, never from the command line, so it stays out of the shell
history and out of the process list.

Exit code 0 means every check that ran passed.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

TIMEOUT = 20


class Result:
    def __init__(self) -> None:
        self.rows: list[tuple[str, bool | None, str]] = []

    def add(self, name: str, ok: bool | None, detail: str = "") -> None:
        self.rows.append((name, ok, detail))
        mark = "ok" if ok else ("SKIP" if ok is None else "FAILED")
        print(f"[{mark:>6}] {name}{': ' + detail if detail else ''}")

    @property
    def failed(self) -> int:
        return sum(1 for _, ok, _ in self.rows if ok is False)


def call(base: str, path: str, *, method: str = "GET", body=None, token: str | None = None):
    """(status, parsed json or raw text, headers). Never raises for an HTTP error status."""
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(base.rstrip("/") + path, data=data, method=method)
    request.add_header("Accept", "application/json")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310 - the base URL is the operator's own
            raw, status, headers = response.read(), response.status, dict(response.headers)
    except urllib.error.HTTPError as exc:
        raw, status, headers = exc.read(), exc.code, dict(exc.headers)
    except Exception as exc:  # noqa: BLE001
        return 0, str(exc), {}
    try:
        return status, json.loads(raw or b"{}"), headers
    except ValueError:
        return status, raw.decode("utf-8", "replace")[:400], headers


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Smoke-test a running Munshi server over HTTP.")
    parser.add_argument("--base", required=True, help="http://localhost:8080 through the SSH tunnel, or https://api.example.com")
    parser.add_argument("--username", default="", help="an existing account; without it the signed-in checks are skipped")
    parser.add_argument("--password-env", default="SMOKE_PASSWORD", help="the environment variable holding that account's password")
    parser.add_argument("--ask", action="store_true", help="also ask the assistant one question (uses a real AI request and costs money)")
    args = parser.parse_args(argv)
    base = args.base.rstrip("/")
    out = Result()

    # ---------------------------------------------------------------- reachable and healthy
    started = time.monotonic()
    status, body, _ = call(base, "/healthz")
    out.add("Health", status == 200, f"{status} in {(time.monotonic() - started) * 1000:.0f} ms, {body}")
    if status == 0:
        print("\nThe server is not reachable at that address. Is the SSH tunnel open?")
        return 1

    # ---------------------------------------------------------------- the pages a browser needs
    for path, name in (("/", "Public site"), ("/app/", "Shop portal"), ("/admin/", "Admin console")):
        status, _, headers = call(base, path)
        out.add(name, status in (200, 302, 401), f"{status}")
        if path == "/app/":
            frame = headers.get("X-Frame-Options", "")
            out.add("Clickjacking header", frame.upper() in {"DENY", "SAMEORIGIN"}, frame or "missing")

    # ---------------------------------------------------------------- the cloud must serve no shop data
    # MUNSHI_ROLE=cloud removes these routes. A 404 or 405 here is the check passing.
    for path in ("/api/customers", "/api/entries", "/api/daybook", "/api/records/tables"):
        status, _, _ = call(base, path)
        out.add(f"No shop data at {path}", status in (404, 405), f"{status}")

    # ---------------------------------------------------------------- a wrong password must be refused
    status, body, _ = call(base, "/api/auth/login", method="POST", body={"username": "nobody-smoke-test", "password": "wrong-password-here"})
    out.add("Bad login refused", status in (401, 403, 429), f"{status}")

    # ---------------------------------------------------------------- signed in
    password = os.environ.get(args.password_env, "")
    if not args.username or not password:
        out.add("Signed-in checks", None, f"no --username, or {args.password_env} is not set")
        print()
        print(f"{out.failed} failed, {sum(1 for _, ok, _ in out.rows if ok)} passed.")
        return 1 if out.failed else 0

    status, body, _ = call(base, "/api/auth/login", method="POST", body={"username": args.username, "password": password})
    token = body.get("token") if isinstance(body, dict) else None
    out.add("Login", bool(token), f"{status}")
    if not token:
        print()
        print(f"{out.failed} failed. Nothing else could be checked without a session.")
        return 1

    status, body, _ = call(base, "/api/me", token=token)
    out.add("Session accepted", status == 200, f"{status}")

    if args.ask:
        status, body, _ = call(base, "/api/assistant/ask", method="POST", body={"question": "What can you do?"}, token=token)
        out.add("Assistant", status in (200, 501), f"{status}" + ("" if status != 501 else " (no provider configured, which is a valid answer)"))

    # The usage row for this session is written to the Logs database through a queue, so it may lag a moment.
    time.sleep(2)
    status, body, _ = call(base, "/api/dev/usage?days=1", token=token)
    out.add("Usage readable", status in (200, 401, 403), f"{status}" + ("" if status == 200 else " (this account is not a developer, which is fine)"))

    status, _, _ = call(base, "/api/auth/logout", method="POST", token=token)
    out.add("Logout", status in (200, 204), f"{status}")
    status, _, _ = call(base, "/api/me", token=token)
    out.add("Token revoked", status in (401, 403), f"{status}")

    print()
    print(f"{out.failed} failed, {sum(1 for _, ok, _ in out.rows if ok)} passed, {sum(1 for _, ok, _ in out.rows if ok is None)} skipped.")
    return 1 if out.failed else 0


if __name__ == "__main__":
    sys.exit(main())

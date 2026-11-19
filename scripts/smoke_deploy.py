"""Smoke test for a deployed Munshi cloud server. Run it from your own PC after a deploy:

    python scripts/smoke_deploy.py                                   # against https://munshi-api-fast.duckdns.org
    python scripts/smoke_deploy.py --base-url https://other.example  # against another server
    python scripts/smoke_deploy.py --cleanup                         # then switch the test account off (asks for a staff login)
    python scripts/smoke_deploy.py --cleanup-only --tenant-id T --agent-id A   # switch off the account of an earlier run

It uses only the Python standard library. It checks, in order:

    1. GET  /healthz                      answers 200 {"status": "ok"}
    2. POST /api/auth/login               a wrong password for an unknown user is 401
    3. POST /api/auth/signup              a new throwaway account is created (201, with a token); it sends a phone number, which
                                           exercises the users.phone column that Oracle only has after core migration 002
    4. POST /api/auth/login               the wrong password for that account is 401, the right one returns a token
    5. POST /api/shop/agent-code, /api/agent/enroll, /api/agent/chat
                                           the new owner links a pretend shop computer and asks the AI one short question;
                                           an answer comes back (this makes ONE small model call, a fraction of a cent)

It creates one throwaway tenant, one owner, one shop and one linked agent, all named smoke-<time>-<random>. It prints those names
(never a password or a token). The account's password is random and is not shown or saved: the account is only ever used by this run.
There is no "delete account" call in the API. --cleanup uses a staff login to revoke the test agent and suspend the test tenant,
which stops its login and its AI calls. The rows stay in the database (the audit trail is append-only by design); see
deploy/README-deploy.md for what that means.

Exit code 0 when every check passed, 1 otherwise.
"""

from __future__ import annotations

import argparse
import getpass
import json
import secrets
import sys
import time
import urllib.error
import urllib.request

DEFAULT_BASE = "https://munshi-api-fast.duckdns.org"
RESULTS: list[tuple[str, bool, str]] = []


def call(base: str, method: str, path: str, body: dict | None = None, headers: dict | None = None, timeout: float = 30) -> tuple[int, dict | str]:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(base + path, data=data, method=method,
                                     headers={"Accept": "application/json", "User-Agent": "munshi-smoke/1", **({"Content-Type": "application/json"} if data is not None else {}), **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status, raw = response.status, response.read()
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return 0, f"could not reach the server: {getattr(exc, 'reason', exc)}"
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, raw.decode("utf-8", "replace")[:200]


def check(name: str, ok: bool, detail: str = "") -> bool:
    RESULTS.append((name, ok, detail))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""))
    return ok


def message(payload) -> str:
    return (payload.get("error") or payload.get("detail") or "")[:120] if isinstance(payload, dict) else str(payload)[:120]


def run(base: str) -> dict:
    """Returns what was created, for --cleanup. Stops early (but still reports) if a step the later ones depend on fails."""
    created: dict = {}
    username = f"smoke-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}"
    password = secrets.token_urlsafe(24)                         # 32 characters, never printed
    print(f"Server: {base}\nTest account: {username}\n")

    status, body = call(base, "GET", "/healthz")
    if not check("healthz answers ok", status == 200 and isinstance(body, dict) and body.get("status") == "ok", f"HTTP {status} {message(body)}"):
        return created

    status, body = call(base, "POST", "/api/auth/login", {"username": f"nobody-{secrets.token_hex(4)}", "password": "definitely-not-the-password"})
    check("login with a wrong password is 401", status == 401, f"HTTP {status} {message(body)}")

    status, body = call(base, "POST", "/api/auth/signup", {"username": username, "password": password, "shop_name": "Smoke Test Shop", "phone": "923000000000"})
    if not check("signup returns 201 with a token", status == 201 and isinstance(body, dict) and bool(body.get("token")), f"HTTP {status} {message(body)}"):
        return created
    created.update(username=username, tenant_id=body.get("tenant_id"), shop_id=body.get("shop_id"))

    status, body = call(base, "POST", "/api/auth/login", {"username": username, "password": password + "x"})
    check("the new account rejects a wrong password (401)", status == 401, f"HTTP {status}")
    status, body = call(base, "POST", "/api/auth/login", {"username": username, "password": password})
    token = body.get("token") if isinstance(body, dict) else None
    if not check("login as the new account returns a token", status == 200 and bool(token), f"HTTP {status} {message(body)}"):
        return created
    auth = {"Authorization": f"Bearer {token}"}

    status, body = call(base, "POST", "/api/shop/agent-code", {}, auth)
    code = body.get("code") if isinstance(body, dict) else None
    if not check("the owner can ask for a one-time link code", status == 200 and bool(code), f"HTTP {status} {message(body)}"):
        return created
    status, body = call(base, "POST", "/api/agent/enroll", {"code": code, "agent_version": "smoke-1"})
    agent_id, agent_token = (body.get("agent_id"), body.get("token")) if isinstance(body, dict) else (None, None)
    if not check("a pretend shop computer links with that code", status == 200 and bool(agent_id and agent_token), f"HTTP {status} {message(body)}"):
        return created
    created["agent_id"] = agent_id

    status, body = call(base, "POST", "/api/agent/chat", {"messages": [{"role": "user", "content": "Reply with the single word: ready"}], "max_tokens": 20},
                        {"X-Munshi-Agent": agent_id, "Authorization": f"Bearer {agent_token}"}, timeout=60)
    check("an authenticated /api/agent/chat call returns an answer", status == 200 and isinstance(body, dict) and bool(str(body.get("content", "")).strip()),
          f"HTTP {status} {message(body) or 'answer received'}")
    status, body = call(base, "POST", "/api/agent/chat", {"messages": [{"role": "user", "content": "hi"}]})
    check("/api/agent/chat without the agent's credentials is refused (401)", status == 401, f"HTTP {status}")
    return created


def cleanup(base: str, created: dict) -> bool:
    print("\nCleanup: this needs a staff login for the server.")
    staff = input("Staff username: ").strip()
    password = getpass.getpass("Staff password (not shown): ")
    status, body = call(base, "POST", "/api/auth/login", {"username": staff, "password": password})
    token = body.get("token") if isinstance(body, dict) else None
    if status != 200 or not token or (body.get("user") or {}).get("role") not in {"staff", "admin"}:
        print(f"  [FAIL] staff login (HTTP {status}); nothing was changed.")
        return False
    auth, ok = {"Authorization": f"Bearer {token}"}, True
    if created.get("agent_id"):
        status, body = call(base, "POST", f"/api/admin/agents/{created['agent_id']}/revoke", {}, auth)
        ok &= check("test agent revoked", status == 200, f"HTTP {status} {message(body)}")
    if created.get("tenant_id"):
        status, body = call(base, "POST", f"/api/admin/tenants/{created['tenant_id']}/status", {"status": "suspended"}, auth)
        ok &= check("test tenant suspended", status == 200, f"HTTP {status} {message(body)}")
    call(base, "POST", "/api/auth/logout", {}, auth)
    return bool(ok)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Smoke test for a deployed Munshi cloud server.")
    parser.add_argument("--base-url", default=DEFAULT_BASE, help=f"default {DEFAULT_BASE}")
    parser.add_argument("--cleanup", action="store_true", help="afterwards, revoke the test agent and suspend the test tenant (asks for a staff login)")
    parser.add_argument("--cleanup-only", action="store_true", help="do not test; switch off the account of an earlier run (needs --tenant-id, optionally --agent-id)")
    parser.add_argument("--tenant-id")
    parser.add_argument("--agent-id")
    args = parser.parse_args(argv)
    base = args.base_url.rstrip("/")
    if not base.startswith(("https://", "http://127.0.0.1", "http://localhost")):
        sys.exit("Use an https:// address (plain http is accepted only for localhost).")

    if args.cleanup_only:
        if not args.tenant_id:
            sys.exit("--cleanup-only needs --tenant-id (printed at the end of the test run).")
        return 0 if cleanup(base, {"tenant_id": args.tenant_id, "agent_id": args.agent_id}) else 1

    created = run(base)
    failed = [name for name, ok, _ in RESULTS if not ok]
    print(f"\n{len(RESULTS) - len(failed)} passed, {len(failed)} failed.")
    if created.get("tenant_id"):
        print(f"Created: username={created.get('username')} tenant_id={created.get('tenant_id')} shop_id={created.get('shop_id')} agent_id={created.get('agent_id', '-')}")
        if not args.cleanup:
            print(f"Switch it off later with:  python scripts/smoke_deploy.py --cleanup-only --tenant-id {created['tenant_id']}"
                  + (f" --agent-id {created['agent_id']}" if created.get("agent_id") else ""))
    if args.cleanup:
        cleanup(base, created)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

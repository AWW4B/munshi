"""Shared FastAPI dependencies: current user, owner gate, table permissions."""
import json
import os
import re

from fastapi import Depends, HTTPException, Request

from ..security import get_current_user, AuthError, role_of
from .backup import maintenance_active


async def current_user(request: Request):
    """Authenticate the session. On the phone listener the certificate is the identity."""
    if maintenance_active():
        raise HTTPException(503, "Database recovery is in progress.")
    if "pos_phone" in request.scope:
        # On the phone listener the certificate is the only identity; cookies mean nothing there.
        user = request.scope.get("pos_phone_user")
        if not user:
            raise HTTPException(401, "This phone is not connected to the shop any more.")
    else:
        try:
            user = get_current_user(request)
        except AuthError:
            raise HTTPException(401, "Please sign in.")
    if maintenance_active():
        raise HTTPException(503, "Database recovery is in progress.")
    return user


def owner_only(user=Depends(current_user)):
    if role_of(user) not in ("owner", "superadmin"):
        raise HTTPException(403, "Only the Owner can change structure, users, "
                                 "or backups.")
    return user


def super_only(user=Depends(current_user)):
    """Platform super admin gate (tenant management, cross-tenant overview)."""
    if role_of(user) != "superadmin":
        raise HTTPException(403, "Only the platform super admin can do this.")
    return user


def backup_admin(user=Depends(current_user)):
    """Who may back up, download and restore. On a Shop PC the database is that
    one shop's, so its Owner; on a shared server only the platform admin."""
    allowed = ("owner", "superadmin") if os.environ.get("POS_LOCAL") else ("superadmin",)
    if role_of(user) not in allowed:
        raise HTTPException(403, "Only the Owner can manage backups.")
    return user


def can(table: dict, user, action: str) -> bool:
    """Per-role record permission for a custom table. Owner always allowed."""
    if role_of(user) in ("owner", "superadmin"):
        return True
    role = role_of(user)
    perms = table.get("perms") or {}
    rule = perms.get(role) or {}
    if action in rule:
        return bool(rule[action])
    defaults = {
        "manager": {"view": True, "add": True, "edit": True, "delete": True,
                    "export": True},
        "cashier": {"view": True, "add": True, "edit": False, "delete": False,
                    "export": True},
    }
    return defaults.get(role, {}).get(action, False)


def ensure_can(table: dict, user, action: str):
    if not can(table, user, action):
        raise HTTPException(403, f"Your role does not allow '{action}' here.")


def biz_id(user) -> int:
    """Business scope of the signed-in user. Every business-owned table carries
    business_id; people only ever see their own business's rows. Platform
    accounts have no shop data at all."""
    if role_of(user) == "superadmin":
        raise HTTPException(403, "Platform accounts do not see shop data.")
    try:
        v = user["business_id"]
        if v:
            return int(v)
    except (KeyError, IndexError, TypeError, ValueError):
        pass
    raise HTTPException(403, "This account is not assigned to a business.")


_SECRET_KEY = re.compile(
    r"(?:password|passwd|secret|token|api[_-]?key|credential|private[_-]?key|"
    r"authorization|session)", re.I)


def is_secret_key(key) -> bool:
    """Conservative secret detector shared by settings and audit responses."""
    return bool(_SECRET_KEY.search(str(key or "")))


def redact_sensitive(value):
    """Recursively remove credential values from JSON-compatible audit data."""
    if isinstance(value, dict):
        return {k: ("***" if is_secret_key(k) else redact_sensitive(v))
                for k, v in value.items()}
    if isinstance(value, list):
        return [redact_sensitive(v) for v in value]
    if isinstance(value, tuple):
        return [redact_sensitive(v) for v in value]
    return value


def redact_audit_details(raw) -> str:
    """Return safe JSON; malformed legacy details are hidden, not echoed."""
    try:
        parsed = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return json.dumps({"details": "[redacted]"})
    return json.dumps(redact_sensitive(parsed), default=str)

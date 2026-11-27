"""Who in a shop may use the assistant. The business is approved online; inside the shop
each rank hands access to the ranks below it: Owner, then Manager, then Cashier.

An Owner always has it. Someone else has it while the person who gave it still does, so
taking a Manager's access away also takes it from the Cashiers that Manager let in.
"""
import json

from .db import get_setting, set_setting
from .security import role_of

RANK = {"cashier": 1, "manager": 2, "owner": 3, "superadmin": 4}


def _setting(business_id: int) -> str:
    return f"tenant:{business_id}:agent_grants"


def grants(conn, business_id: int) -> dict:
    try:
        return {int(k): int(v) for k, v in json.loads(get_setting(conn, _setting(business_id), "") or "{}").items()}
    except (ValueError, AttributeError):
        return {}


def people(conn, business_id: int) -> dict:
    rows = conn.execute(
        "SELECT u.id, u.username, u.display_name, u.is_active, r.name AS role FROM users u "
        "JOIN roles r ON r.id=u.role_id WHERE u.business_id=?", (business_id,)).fetchall()
    return {r["id"]: dict(r) for r in rows}


def has(user_id: int, everyone: dict, given: dict) -> bool:
    person = everyone.get(user_id)
    if not person or not person["is_active"]:
        return False
    if RANK.get(person["role"], 0) >= RANK["owner"]:
        return True
    giver = everyone.get(given.get(user_id))
    # the giver must still outrank them: ranks only rise along this chain, so it ends
    return bool(giver) and RANK.get(giver["role"], 0) > RANK.get(person["role"], 0) and has(giver["id"], everyone, given)


def allowed(conn, user) -> bool:
    if role_of(user) in ("owner", "superadmin"):
        return True
    business = user["business_id"]
    return has(user["id"], people(conn, business), grants(conn, business))


def team(conn, user) -> list:
    """The people below this user, and whether each has the assistant."""
    business = user["business_id"]
    everyone, given = people(conn, business), grants(conn, business)
    mine = RANK.get(role_of(user), 0)
    return [{**person, "access": has(person["id"], everyone, given),
             "given_by": (everyone.get(given.get(person["id"])) or {}).get("username")}
            for person in everyone.values() if RANK.get(person["role"], 0) < mine and person["is_active"]]


def change(conn, user, target_id: int, allow: bool) -> str:
    """Give or take away; returns the target's name. Raises PermissionError."""
    business = user["business_id"]
    target = next((p for p in team(conn, user) if p["id"] == target_id), None)
    if not allowed(conn, user) or not target:
        raise PermissionError("You can only change the assistant for people below your rank, and only if you have it.")
    given = grants(conn, business)
    if allow:
        given[target_id] = user["id"]
    else:
        given.pop(target_id, None)
    set_setting(conn, _setting(business), json.dumps(given))
    return target["username"]

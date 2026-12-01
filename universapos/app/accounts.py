"""A Business Owner's sign-in identity, kept with the online service so the same account can sign in on a new computer.

Only the username, shop name and the password hash go online; never the password, and never shop records.
Everything here is best effort: with no internet the shop works as before.
"""
import threading

from . import cloud
from .db import connect, get_setting, set_setting


def _marker(business_id: int) -> str:
    return f"tenant:{business_id}:cloud_owner_hash"


def push(user_id: int) -> None:
    """Tell the online service this owner exists (or that the hash changed). Runs in the background."""
    def work():
        try:
            conn = connect()
            try:
                row = conn.execute(
                    "SELECT u.username, u.display_name, u.password_hash, u.business_id, b.name AS business, r.name AS rank "
                    "FROM users u JOIN businesses b ON b.id=u.business_id JOIN roles r ON r.id=u.role_id WHERE u.id=?",
                    (user_id,)).fetchone()
                if not row or row["rank"] != "business_owner":
                    return
                last = get_setting(conn, _marker(row["business_id"]), "") or ""
                if last == row["password_hash"]:
                    return
                cloud._call("/v1/accounts/register", body={
                    "username": row["username"], "hash": row["password_hash"], "previous_hash": last,
                    "business_name": row["business"], "display_name": row["display_name"]})
                set_setting(conn, _marker(row["business_id"]), row["password_hash"])
                conn.commit()
            finally:
                conn.close()
        except Exception:  # offline, or the name is taken online: the shop keeps working
            pass
    threading.Thread(target=work, daemon=True).start()


def pull(username: str, password: str):
    """Ask the online service whether this owner account exists. Returns its details, None when the name or password is
    wrong, and raises cloud.Offline when there is no connection."""
    try:
        return cloud._call("/v1/accounts/login", body={"username": username, "password": password}, timeout=10)
    except cloud.Refused:
        return None

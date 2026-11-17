"""Create a test customer (tenant), shop and Owner login in the local database, for trying the apps.

    python scripts/make_test_shop.py --username demo --password "a long password"

Run it from the repo root, with the same environment as `python -m munshi_cloud serve` (it reads .env).
Local development only: real customers are created in the staff console.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cloud"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "protocol"))

from munshi_cloud.app import Settings  # noqa: E402
from munshi_cloud.envfile import load_env_file  # noqa: E402
from munshi_cloud.security import MIN_PASSWORD_LENGTH, hash_password  # noqa: E402
from munshi_cloud.store import Store  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--username", default="demo")
    p.add_argument("--password", required=True)
    p.add_argument("--shop", default="Demo Shop")
    p.add_argument("--role", default="owner", choices=["owner", "accountant", "salesman", "viewer"])
    a = p.parse_args()
    if len(a.password) < MIN_PASSWORD_LENGTH:
        sys.exit(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
    load_env_file()
    store = Store(Settings.from_env().db_path)
    if store.user_by_username(a.username):
        sys.exit("That username already exists.")
    tenant = store.create_tenant(a.shop)
    store.create_shop(tenant["id"], a.shop)
    store.create_user(tenant["id"], a.username, hash_password(a.password), a.role)
    print(f"Created {a.role} '{a.username}' for '{a.shop}'. Sign in at /app/ or in either app.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

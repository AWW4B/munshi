"""Who may do what inside a shop. One table (written out in docs/PERMISSIONS.md), read by the routes, by the assistant and by
the screens (sent in /api/me as `can`). The screens only hide what a person may not do; the server is what refuses it.

The four shop roles: owner; accountant (the PRD's Admin / Manager); salesman (the PRD's Cashier); viewer (read-only)."""

from __future__ import annotations

OWNER, MANAGER, CASHIER, READ_ONLY = "owner", "accountant", "salesman", "viewer"

ALLOWED: dict[str, tuple[str, ...]] = {
    "entries.record": (OWNER, MANAGER, CASHIER),
    "entries.view_all": (OWNER, MANAGER, READ_ONLY),     # without it a person sees only what they recorded themselves
    "reports.view": (OWNER, MANAGER, READ_ONLY),         # totals, sales reports, money owed in all, purchases, expenses
    "stock.adjust": (OWNER, MANAGER),
    "records.design": (OWNER, MANAGER),
    "records.import": (OWNER, MANAGER),
    "records.export": (OWNER, MANAGER),
    "team.view": (OWNER,),
    "plan.view": (OWNER,),
    "connections.view": (OWNER, MANAGER),
    "pos.teach": (OWNER,),
}

# What the assistant may look up for someone without reports.view: what a cashier needs at the counter, no shop-wide money.
COUNTER_DATASETS = frozenset({"stock", "expiring_stock", "customer_balances"})


def roles_for(capability: str) -> tuple[str, ...]:
    return ALLOWED[capability]


def can(role: str | None, capability: str) -> bool:
    return role in ALLOWED[capability]


def capabilities(role: str | None) -> list[str]:
    return sorted(c for c, roles in ALLOWED.items() if role in roles)

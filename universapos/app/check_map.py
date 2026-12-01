"""Fail when the app map and the app no longer agree:  python -m app.check_map

Run by build-server.sh, so a release cannot be built with a stale map. Checks routes, menu
names, every control the map or the assistant names, new buttons the map does not know,
and that the map was reviewed for the version being built.
"""
import html
import re
import sys
from pathlib import Path

from . import agent_screens
from .app_map import APP_VERSION, GLOBAL, SCREENS, TASKS

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "universapos" / "frontend" / "src"
# Screens reached from inside another one, or not part of the shop app.
NOT_SCREENS = {"", "/", "setup", "login", "signup", "builder/:tableId", "lists/:tname", "lists/:tname/:recordId", "agents", "*", "/login", "/signup", "/admin"}
# Buttons that need no explanation, or belong to the platform console.
PLAIN = {"Save", "Cancel", "Close", "Edit", "Remove", "Back to list", "View", "Exit shop view"}
SKIP_FILES = {"HomePage.jsx", "AgentSignupPage.jsx", "AgentInstallPage.jsx", "SignupPage.jsx", "LoginPage.jsx",
              "PublicFormPage.jsx", "SuperAdminPage.jsx", "AdminAgentsPage.jsx", "AdminAiLogPage.jsx", "ImportDialog.jsx",
              "RecordDetailPage.jsx", "RecordListPage.jsx", "RecordFormDialog.jsx", "ErrorBoundary.jsx", "SiteParts.jsx"}


# What people say, and where it must lead without any model.
PHRASES = {
    "how do I make a sale": "sale", "how do I add a new staff member": "user_add", "how do I take a backup": "backup",
    "how do I give udhaar": "udhaar", "where do I click to add a product": "product_add", "pair my phone": "phone_pair",
    "give manager access to the assistant": "access", "reverse the tea expense": "expense_fix",
    "change the shop name": "settings", "delete the product Pen": "archive_product", "void the last sale": "void",
    "change my password": "own_password", "how do I take back damaged goods": "damaged_return", "how do I make a new recovery code": "recovery_new", "how do I give a customer a discount": "customer_discount", "how do I use read online": "read_online",
    "how do I see my top selling products": "rank_products", "how do I exchange goods": "exchange", "how do I change a staff password": "password", "how can I see my shop on the web": "web_dashboard",
    "reset the cashier password": "password", "restore a backup": "restore", "delete all data": "erase",
    "add a new cashier": "user_add", "backup kaise lein": "backup", "open past sales": "/sales", "open phones": "/phones",
    "pay the supplier": "supplier_pay", "return goods to the supplier": "purchase_return",
    "how do I make a purchase order": "order_add", "how do I receive an order": "order_receive", "cancel the order": "order_cancel",
    "how do I open my shift": "shift_open", "close my shift": "shift_close", "take cash from the drawer": "cash_move",
    "add other income": "income_add", "how do I hold this sale": "hold", "how do I split the payment": "split",
    "how do I show the cash flow": "cashflow", "enable jazzcash": "pay_methods", "set a credit limit": "credit_limit",
    "how do I export my sales": "export", "how do I see what to reorder": "restock", "how do I finish setup": "setup", "how do I import my old paper ledger": "paper_import", "set up whatsapp": "whatsapp_setup", "send a reminder on whatsapp": "whatsapp_send", "how do I describe my records": "describe_list", "how do I see the sales forecast": "forecast", "how do I find low margins": "margins", "how do I add a category": "category_add", "how do I record a purchase": "purchase", "how do I add an expense": "expense_add",
    "how do I receive payment from a customer": "payment", "return items from a sale": "return",
    "open assistant access": "/ai-access", "where are the settings": "/settings", "open staff": "/users",
}


def misrouted() -> list:
    from .agent_tools import route

    wrong = []
    for said, want in PHRASES.items():
        got = route(said, "owner") or {}
        if want not in (got.get("task"), got.get("path")):
            wrong.append(f"“{said}” leads to {got.get('task') or got.get('path')}, not {want}")
    return wrong


def sources() -> str:
    text = "".join(p.read_text(encoding="utf-8") for p in SRC.rglob("*.js*") if "pages/site" not in p.as_posix())
    return html.unescape(text.replace("&apos;", "'"))


def untranslated() -> list:
    from .app_map import ABOUT, CONCEPTS, MARKS, NOTES, TILES
    from .roman_text import TEXT

    said = [x for s in SCREENS for x in (s["what"], *s["controls"].values())]
    said += [x for t in TASKS for x in (t["title"], *(step[1] for step in t["steps"]))]
    said += [*GLOBAL.values(), *MARKS.values(), *TILES.values()]
    said += [*ABOUT.values(), *NOTES.values(), *(text for _, text in CONCEPTS.values())]
    return sorted({f"no Roman Urdu in roman_text.py for: {x}" for x in said if x not in TEXT})


def unexplained() -> list:
    """Every screen and job must be explained in everyday words."""
    from .app_map import ABOUT, NOTES

    return ([f"no everyday explanation (ABOUT) for the screen {s['path']}" for s in SCREENS if s["path"] not in ABOUT]
            + [f"no note (NOTES) for the job {t['key']}" for t in TASKS if t["key"] not in NOTES])


def problems() -> list:
    found, code = untranslated() + unexplained(), sources()
    version = re.search(r'"version": "([\d.]+)"', (ROOT / "desktop-app/src-tauri/tauri.conf.json").read_text(encoding="utf-8"))[1]
    if version != APP_VERSION:
        found.append(f"app_map.APP_VERSION is {APP_VERSION} but the app is {version}: review the map, then raise it.")

    router = (SRC / "app/router.desktop.jsx").read_text(encoding="utf-8")
    routes = {r for r in re.findall(r'path: "([^"]*)"', router)} - NOT_SCREENS
    known = {s["path"].lstrip("/") for s in SCREENS}
    found += [f"screen /{r} is not in the map" for r in sorted(routes - known)]
    found += [f"the map has /{r}, which the app no longer routes" for r in sorted(known - routes)]

    layout = (SRC / "components/layout/AppLayout.jsx").read_text(encoding="utf-8")
    areas = layout[layout.index("const AREAS"):layout.index("const within")]
    menu, area = {}, ""
    inside = {}  # screens reached from within an area, named by the map alone
    for line in areas.splitlines():
        heading = re.search(r'\{ label: "([^"]+)", icon', line)
        if heading:
            area = heading[1]
        for to, label in re.findall(r'to: "(/[^"]+)", label: "([^"]+)"', line) + re.findall(r'\["(/[^"]+)", "([^"]+)"\]', line):
            menu[to] = (area, label)
        for listed in re.findall(r"more: \[([^\]]*)\]", line):
            inside.update({path: area for path in re.findall(r'"(/[^"]+)"', listed)})
    for s in SCREENS:
        if s["path"] in inside:
            if inside[s["path"]] != s["area"]:
                found.append(f"{s['path']} is under {inside[s['path']]}; the map says {s['area']}")
        elif menu.get(s["path"]) != (s["area"], s["name"]):
            found.append(f"menu shows {menu.get(s['path'])} for {s['path']}; the map says {(s['area'], s['name'])}")
    found += [f"menu entry {path} is not in the map" for path in sorted(set(menu) - {s['path'] for s in SCREENS})]

    def present(label):
        return label in code

    named = {c for s in SCREENS for c in s["controls"]} | set(GLOBAL)
    named |= {c for t in TASKS for c, _ in t["steps"] if c and not c.startswith("css:")}
    for tool in ("add_expense", "adjust_stock", "add_customer", "add_supplier", "add_product", "set_price",
                 "record_payment", "create_sale", "record_purchase", "create_list"):
        sample = {"changes": [{"product_id": 1, "qty": 1, "reason": "x"}], "amount": 1, "category": "x", "name": "x",
                  "phone": "1", "sale_price": 1, "cost_price": 1, "stock_qty": 1, "qty": 1, "method": "cash",
                  "payments": [], "customer_id": 1, "supplier_id": 1, "items": [{"product_id": 1, "qty": 1, "cost_price": 1}],
                  "fields": [{"name": "a"}]}
        shown = {"changes": [""], "product": "x", "customer": "x", "lines": [{"name": "x", "qty": 1}]}
        named |= {step["click"] for step in agent_screens.steps(tool, sample, shown) if "click" in step}
    found += [f"no screen has the control “{label}” any more" for label in sorted(named) if not present(label)]

    mapped = {label.lower() for label in named} | {p.lower() for p in PLAIN}
    for file in SRC.rglob("*.jsx"):
        if file.name in SKIP_FILES or "pages/site" in file.as_posix():
            continue
        text = html.unescape(file.read_text(encoding="utf-8"))
        for label in re.findall(r"<(?:Button|button)\b(?:[^<>]|=>|\{[^{}]*\})*>\s*([+‹]?\s?[A-Z][^<>{}\n]{1,40}?)\s*</(?:Button|button)>", text):
            if label.lower() not in mapped:
                found.append(f"{file.name}: the button “{label}” is not in the map")
    return found


if __name__ == "__main__":
    wrong = problems() + misrouted()
    for line in wrong:
        print("app map:", line, file=sys.stderr)
    print("app map ok" if not wrong else f"app map is out of date ({len(wrong)})")
    sys.exit(1 if wrong else 0)

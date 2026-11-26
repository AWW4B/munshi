"""Explain the screen the person is looking at: fixed meanings plus the values they see.

No model is used, and only what the app rendered for this person is described.
"""
import re

# What each screen is for.
PAGES = {
    "/dashboard": ("Dashboard", "a summary of the shop: sales figures, a sales chart, recent sales and products that are running low."),
    "/pos": ("Sale", "where you sell. Tap products to add them to the cart, choose a customer if needed, then press Charge."),
    "/sales": ("Sales", "every receipt. Click a row to see it, take a payment, print, return items or void the sale."),
    "/purchases": ("Purchases", "stock bought from suppliers. Record purchase adds the goods to stock."),
    "/stock": ("Stock", "how many of each product you have, and the latest changes. Adjust stock corrects a count."),
    "/reports": ("Reports", "totals for a date range. Choose a tab: summary, sales, top products, outstanding, expenses or stock."),
    "/products": ("Products", "your catalogue with prices and stock."),
    "/customers": ("Customers", "your customers and what each owes. Ledger shows their udhaar and takes payments."),
    "/suppliers": ("Suppliers", "the people you buy from."),
    "/expenses": ("Expenses", "money the shop has spent, such as rent or electricity."),
    "/users": ("Users", "staff accounts and their roles."),
    "/backups": ("Backups", "saved copies of the shop's data, which can be restored."),
    "/settings": ("Settings", "the shop's name, currency, tax and receipt text."),
    "/builder": ("Business Builder", "your own lists with your own fields."),
    "/recycle": ("Recycle bin", "archived records that can be brought back."),
    "/audit": ("Audit log", "who changed what, and when."),
    "/ai": ("AI Assistant", "where you type or speak requests."),
}
# Coloured labels: the word on it, what it means and its colour group.
MARKS = {
    "completed": "paid in full", "partial": "only partly paid; the rest is owed (udhaar)",
    "voided": "cancelled: its stock was put back", "returned": "goods that came back, recorded as a negative sale",
    "ok": "stock is above the minimum", "low": "stock is at or below the minimum, so reorder it",
    "access needed": "the assistant has not been approved to answer data questions",
    "waiting for approval": "access to the assistant was requested and not yet decided",
    "offline": "the online service cannot be reached; selling still works",
    "owner": "the account owns the shop", "manager": "a manager account", "cashier": "a cashier account",
}
TILES = {
    "revenue today": "all sales made today, including tax, less returns",
    "this month": "all sales since the first of this month, less returns",
    "gross profit": "sales minus tax minus what the sold goods cost you, over the last 30 days",
    "net profit": "gross profit minus expenses, over the last 30 days",
}

_ASKS = re.compile(
    r"\b(?:what(?:'s| is| are| does)?|explain|meaning|mean|tell me about|samjha\w*|matlab)\b.*"
    r"\b(?:page|screen|chart|graph|colou?r\w*|bars?|boxes?|box|tiles?|labels?|tags?|badges?|thing|table|am i looking at)\b"
    r"|\b(?:page|screen|chart|graph|colou?r\w*|rang\w*|bars?|box|thing)\b.*\b(?:mean(?:ing|s)?|matlab|kya hai|explain|what)\b"
    r"|what am i looking at|^(?:what is this|what's this|yeh? kya hai|explain this)$"
    r"|(?:صفحے|صفحہ|اسکرین|سکرین|چارٹ|گراف|رنگ).*(?:کیا|مطلب)|(?:کیا|مطلب).*(?:صفحے|صفحہ|اسکرین|سکرین|چارٹ|گراف|رنگ)|^یہ کیا ہے$",
    re.IGNORECASE)


def asks_about_screen(text: str) -> bool:
    return bool(_ASKS.search(" ".join(re.sub(r"[?!.,۔؟]+", " ", text).split())))


def _s(value, limit=120) -> str:
    return str(value or "")[:limit]


def explain(text: str, page: dict) -> dict:
    """``page`` is what the app read from its own screen (untrusted: only displayed back)."""
    path = _s(page.get("path"), 80)
    base = "/" + path.strip("/").split("/")[0]
    if path.startswith("/lists/"):
        name, purpose = _s(page.get("title")) or "Your list", "one of your own lists. Add, edit, import or export its records."
    else:
        name, purpose = PAGES.get(base, (_s(page.get("title")) or "This screen", "part of the app."))
    only_graphic = re.search(r"chart|graph|colou?r|rang|bar|چارٹ|گراف|رنگ", text, re.IGNORECASE)
    lines = []
    if page.get("dialog"):
        lines.append(f"A window called \"{_s(page['dialog'])}\" is open on the {name} screen.")
    elif not only_graphic:
        lines.append(f"This is the {name} screen: {purpose}")

    chart = page.get("chart") if isinstance(page.get("chart"), dict) else None
    if chart:
        points = [_s(p) for p in (chart.get("points") or [])][:40]
        values = []
        for point in points:
            match = re.match(r"(?P<day>[^:]+): (?P<text>[^·]+?) · ", point)
            number = match and re.sub(r"[^\d.]", "", match["text"].split()[-1])
            if number:
                values.append((float(number), match["day"], match["text"].strip()))
        line = (f"The coloured bars are a chart ({_s(chart.get('title')) or 'sales'}): each bar is one day's sales, "
                "and a taller bar means more money.")
        if values:
            best, worst = max(values), min(values)
            line += f" {len(values)} days are shown. Highest: {best[1]} with {best[2]}. Lowest: {worst[1]} with {worst[2]}."
        lines.append(line)

    for tile in (page.get("tiles") or [])[:8]:
        label = _s(tile.get("label"))
        meaning = next((text_ for key, text_ in TILES.items() if label.lower().startswith(key)), None)
        lines.append(f"• {label}: {_s(tile.get('value'))}" + (f" – {meaning}." if meaning else "."))

    marks = page.get("marks") if isinstance(page.get("marks"), dict) else {}
    for label, count in list(marks.items())[:10]:
        key = _s(label).lower()
        meaning = MARKS.get(key) or ("a count of items in stock, coloured because it is at or below the minimum"
                                     if re.fullmatch(r"-?\d+(\.\d+)?", key) else None)
        if meaning:
            lines.append(f"• The coloured label \"{key.upper()}\" (shown {int(count) if str(count).isdigit() else 1}×) means {meaning}.")

    if not only_graphic:
        for table in (page.get("tables") or [])[:3]:
            columns = ", ".join(_s(c, 40) for c in (table.get("columns") or []))
            if columns:
                title = _s(table.get("title"))
                lines.append(f"• A table{f' ({title})' if title else ''} with {int(table.get('rows') or 0)} row(s): {columns}.")
        buttons = ", ".join(_s(b, 40) for b in (page.get("buttons") or [])[:12])
        if buttons:
            lines.append(f"Buttons here: {buttons}.")

    if only_graphic and not lines:
        lines.append(f"I find no chart or coloured label on the {name} screen. Buttons in a strong colour are "
                     "the main actions; red ones remove or cancel something.")
    return {"tool": "explain", "answer": "\n".join(lines)}

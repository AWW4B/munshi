"""The assistant: a closed tool registry over the app's own services.

The model (when used) only says which tool and which words from the request; this
module resolves names, validates, asks, and prepares the work. After confirmation the
desktop app does it on the real screens (agent_screens.py); without a screen the same
service functions run here. Each confirmed action runs once.

Common commands are recognised here, on the Shop PC, with no model call or internet.
"""
import datetime as dt
import json
import re
import secrets
import threading
import time

from fastapi import HTTPException

from . import agent_help, agent_page, agent_screens, agent_words
from .app_map import CONCEPTS, SCREENS, TASKS, where
from . import roman
from .agent_words import WORDS, language
from .db import get_setting
from .routers import builder, catalog, expenses, inventory, people, reports, sales, udhaar
from .routers.deps import biz_id
from .security import role_of

EVERYONE = ("cashier", "manager", "owner", "superadmin")
STAFF = ("manager", "owner", "superadmin")
OWNER = ("owner", "superadmin")

# tool -> who may use it, the screen that shows the result
ACTIONS = {
    "add_expense": (EVERYONE, "/expenses"),
    "adjust_stock": (STAFF, "/stock"),
    "add_customer": (EVERYONE, "/customers"),
    "add_supplier": (STAFF, "/suppliers"),
    "record_payment": (EVERYONE, "/customers"),
    "add_product": (STAFF, "/products"),
    "set_price": (STAFF, "/products"),
    "create_sale": (EVERYONE, "/sales"),
    "record_purchase": (STAFF, "/purchases"),
    "create_list": (OWNER, "/builder"),
}
TOOLS = ("help", "open_screen", "guide", "query", "balance", "explain", *ACTIONS)

_GREETING = re.compile(r"(hi|hello|hey|hallo|salam|salaam|assalam ?o ?alaikum|aoa|السلام علیکم|سلام|ہیلو|ہائے|ہلو|ست سری اکال)")
_HELP = re.compile(r"(help|what can you do|madad|kya kar sakte ho|مدد|آپ کیا کر سکتے ہیں|مرسته)")
_YES = re.compile(r"(yes|y|confirm|ok|okay|haan|han|ji haan|ji|جی|ہاں|جی ہاں|ہاں جی|هو|سمه ده|ਹਾਂ)")
_NO = re.compile(r"(no|n|cancel|stop|nahi|nahin|mat karo|نہیں|منسوخ|نہ|نه|لغوه|ਨਹੀਂ)")

_N = r"(?P<{0}>\d+(?:\.\d+)?)"
_RS = r"(?:(?:rs|pkr|rupees?|rupay|روپے|روپئے|روپۍ)\.? ?)?"


def _p(tool, pattern, **fixed):
    return tool, pattern, fixed


_UNIT = r"(?:kilo|kg|kgs|packets?|pieces?|pcs|dozen|dibbe|dibba|units?)"
_NEW_SALE = r"(?:(?:new|naya|nayi) sale (?:add |ek )?(?:kro|karo|kar do|likho|karein)[ ,،]*)?"


_COMMANDS = (
    _p("record_payment", rf"(?:record|add|enter)(?: a)?(?: payment of)? {_RS}{_N.format('amount')}(?: ?(?:rs|rupees))? (?:received |payment )?from (?:customer )?(?P<customer>.+)"),
    _p("record_payment", rf"(?:received|got) {_RS}{_N.format('amount')}(?: ?(?:rs|rupees))? from (?:customer )?(?P<customer>.+)"),
    _p("record_payment", r"(?:record|add|receive)(?: a)? payment from (?:customer )?(?P<customer>.+)"),
    _p("record_payment", rf"(?P<customer>.+?) (?:ne|nay) {_N.format('amount')} {_RS}(?:diye|diay|diya|jama karwaye|ada kiye)(?: hain| hai)?"),
    _p("record_payment", rf"(?P<customer>.+?) (?:se|say) {_N.format('amount')} {_RS}(?:wasool|wusool|vasool|mile|milay)(?: karo| kiye| hue| hain)?"),
    _p("record_payment", rf"(?P<customer>.+?) سے {_N.format('amount')} {_RS}(?:وصول|ملے)(?: کریں| کرو| ہوئے| ہیں)?"),
    _p("add_expense", rf"(?:add|record|enter)(?: an?)?(?: new)? expense(?: of)?(?: {_RS}{_N.format('amount')}(?: ?(?:rs|rupees))?)?(?: for (?P<category>.+))?"),
    _p("add_expense", rf"(?:add|record|enter) {_RS}{_N.format('amount')} (?P<category>.+?) expense"),
    _p("add_expense", rf"{_N.format('amount')} {_RS}(?:ka )?(?P<category>.+?) (?:ka )?(?:kharcha|expense) (?:add|likho|darj|karo)(?: karo| do| kar do)?"),
    _p("add_expense", rf"{_N.format('amount')} {_RS}(?P<category>.+?) (?:کا |دا )?(?:خرچہ|خرچا) (?:درج|شامل|لکھو|لکھیں|لکھ دیو)(?: کریں| کرو)?"),
    _p("add_expense", rf"{_N.format('amount')} {_RS}(?:د )?(?P<category>.+?) لګښت (?:ثبت کړه|ولیکه|اضافه کړه)"),
    _p("add_customer", r"(?:add|create)(?: a)?(?: new)? customer(?: named| called)?(?: (?P<name>.+?))??(?:(?: with)?(?: phone| number)? (?P<phone>\+?\d[\d -]{6,14}))?"),
    _p("add_customer", r"(?:naya|nayi) (?:customer|gahak) (?P<name>.+?)(?: (?P<phone>\+?\d[\d -]{6,14}))? (?:add|banao|likho)(?: karo| do)?"),
    _p("add_supplier", r"(?:add|create)(?: a)?(?: new)? supplier(?: named| called)?(?: (?P<name>.+?))??(?:(?: with)?(?: phone| number)? (?P<phone>\+?\d[\d -]{6,14}))?"),
    _p("add_product", rf"(?:add|create)(?: a)?(?: new)? product(?: named| called)?(?: (?P<name>.+?))??(?:(?: sale)? price {_RS}{_N.format('sale_price')})?(?: cost(?: price)? {_RS}{_N.format('cost_price')})?(?: (?:opening )?stock {_N.format('stock_qty')})?"),
    _p("add_product", rf"(?:naya|nayi) (?:product|item) (?P<name>.+?) (?:price|qeemat) {_N.format('sale_price')} (?:add|banao|shamil)(?: karo| do)?"),
    _p("set_price", rf"(?:set|change|update)(?: the)? (?:sale )?price of (?P<product>.+?) to {_RS}{_N.format('sale_price')}"),
    _p("set_price", rf"(?P<product>.+?) (?:ki|ka) (?:price|qeemat) {_N.format('sale_price')} (?:karo|kar do|rakho)"),
    _p("record_purchase", rf"(?:record (?:a )?purchase of|bought|purchased) {_N.format('qty')} (?:units? of )?(?P<product>.+?) (?:at|for) {_RS}{_N.format('cost_price')}(?: each)?(?: from (?P<supplier>.+))?"),
    _p("create_list", r"(?:create|make|add)(?: a)?(?: new)? list(?: called| named)? (?P<name>.+?)(?: with(?: the)?(?: fields)? (?P<fields>.+))?"),
    _p("create_sale", r"(?:sell|make a sale of|new sale of) (?P<lines>.+?)(?: to (?P<customer>.+?))?(?P<udhaar> on (?:udhaar|credit))?"),
    _p("create_sale", r"(?P<lines>\d.+?) (?:becho|bech do|sale karo)(?: (?P<customer>.+?) ko)?(?P<udhaar> udhaar(?: par| pe)?)?"),
    # "sella rice bechna h 10 kilo ali ko", "new sale add kro, ali ne cake rusk khareda"
    _p("create_sale", rf"{_NEW_SALE}(?P<lines>.+?) (?:bechna|bechni|bechny|bechein|bechain|bech do|bechdo|becho|bech)(?: hai| h| hain)?"
                      rf"(?: (?P<qty2>\d+(?:\.\d+)?)(?: {_UNIT})?)?(?: (?P<customer>.+?) (?:ko|k liye|ke liye))?(?P<udhaar> (?:udhaar|udhar)(?: par| pe| mein)?)?"),
    _p("create_sale", rf"{_NEW_SALE}(?P<customer>.+?) (?:ne|nay) (?P<lines>.+?) (?:khare+d\w*|kharida|kharidi|liya|lia|le liya)(?: li| lia| liya)?(?: hai| h)?(?P<udhaar> (?:udhaar|udhar)(?: par| pe)?)?"),
)
_LINE = re.compile(r"(?P<qty>\d+(?:\.\d+)?) (?:x |units? of )?(?P<product>.+)")


def _sale_line(part: str):
    """One sold line: "2 rice", "rice 2 kilo" or just "cake rusk" (one)."""
    return (_LINE.fullmatch(part)
            or re.fullmatch(rf"(?P<product>.+?) (?P<qty>\d+(?:\.\d+)?)(?: {_UNIT})?", part)
            or re.fullmatch(r"(?P<product>[^\d]+)", part))

# "what does Ali owe": read from the ledger on this computer, no model needed
_BALANCE = (
    r"(?:what is |show |tell me )?(?P<customer>.+?)(?:'s|s)? (?:balance|udhaar)",
    r"(?:what does|how much does) (?P<customer>.+?) owe(?: me| us)?",
    r"(?P<customer>.+?) (?:ka|ki|kay|ke) (?:balance|udhaar|baqaya|hisab)(?: kitna hai| batao| dikhao| kya hai)?",
    r"(?P<customer>.+?) (?:کا|کی|دا) (?:ادھار|بقایا|حساب)(?: کتنا ہے| بتائیں| بتاؤ| کنا اے| دسو)?",
    r"د (?P<customer>.+?) (?:پور|حساب)(?: څومره دی)?",
)
_PAYMENTS = (
    r"(?:and |what about |show (?:me )?)?(?P<customer>.+?)(?:'s)? (?:last|recent) (?:(?P<n>\d+) )?payments",
    r"(?P<customer>.+?) (?:ki|ke) (?:aakhri|akhri|pichli) (?:(?P<n>\d+) )?(?:payments|adaigiyan)(?: dikhao| batao)?",
)
_ABOUT_THEM = ("his", "her", "their", "him", "them", "uska", "uski", "us", "اس")

# Words that suggest a change in a phrasing the patterns above miss: worth asking the model.
ACTION_HINT = re.compile(
    r"\b(add|record|enter|create|new|remove|reduce|receive|received|bought|spent|paid|sell|sold|set|likho|karo|kar do|daal|darj|banao|becho)\b"
    r"|درج|شامل|لکھ|کرو|کریں|ویچ|ਜੋੜ|ਲਿਖ|ਵੇਚ|زیات|ولیکه|کړه|وپلوره")

# Numbers said in words: the model may copy these as digits (it may not invent a number the person did not say)
_SAID_NUMBERS = {
    "ek": 1, "aik": 1, "ایک": 1, "do": 2, "دو": 2, "teen": 3, "تین": 3, "char": 4, "chaar": 4, "چار": 4, "panch": 5, "paanch": 5, "پانچ": 5,
    "chay": 6, "chhe": 6, "che": 6, "چھ": 6, "saat": 7, "سات": 7, "aath": 8, "آٹھ": 8, "nau": 9, "نو": 9, "das": 10, "dus": 10, "دس": 10,
    "bees": 20, "بیس": 20, "tees": 30, "تیس": 30, "chalis": 40, "چالیس": 40, "pachas": 50, "پچاس": 50, "sau": 100, "سو": 100,
    "hazaar": 1000, "hazar": 1000, "ہزار": 1000, "lakh": 100000, "لاکھ": 100000, "adha": 0.5, "aadha": 0.5, "آدھا": 0.5, "dedh": 1.5, "derh": 1.5, "ڈیڑھ": 1.5,
}
_SCALES = {"sau": 100, "سو": 100, "hazaar": 1000, "hazar": 1000, "ہزار": 1000, "lakh": 100000, "لاکھ": 100000}


def spoken_values(text: str) -> set:
    """Every number a person could mean in these words: "panch sau" is 500, "پانچ سو پچاس" is 550."""
    values, total, current, seen = set(), 0.0, 0.0, False

    def close():
        nonlocal total, current, seen
        if seen:
            values.add(total + current)
        total, current, seen = 0.0, 0.0, False
    for word in re.findall(r"[\w\u0600-\u06ff]+", text.lower()):
        if word in _SCALES:
            if word in ("sau", "سو"):
                current = max(current, 1) * 100
            else:
                total, current = total + max(current, 1) * _SCALES[word], 0.0
            seen = True
        elif word in _SAID_NUMBERS:
            current += _SAID_NUMBERS[word]
            values.add(_SAID_NUMBERS[word])
            seen = True
        else:
            close()
    close()
    return values


_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
TTL = 300
_ASKING = re.compile(r"\b(how much|how many|which|top|best|kitn\w*|kon ?sa\w*|kaun\w*|sab se)\b|کتن|کون|سب سے", re.I)
_FIGURES = re.compile(r"\b(sales?|sold|sell\w*|expenses?|spen[dt]|kharch\w*|stock|products?|customers?|udhaa?r|profit|munafa|"
                      r"bik\w*|bech\w*|suppliers?|purchases?|invoices?|payments?)\b|فروخت|سیل|خرچ|اسٹاک|گاہک|ادھار|منافع|مال", re.I)
_HOW_TO = re.compile(r"\b(how (do|can|to|should)|where|kaise|kahan|button|screen|page|password|backup|settings?)\b|کیسے|کہاں", re.I)


def asks_for_figures(text: str) -> bool:
    """A plain question about the shop's numbers, which can go straight to the query step."""
    return bool(_ASKING.search(text) and _FIGURES.search(text) and not _HOW_TO.search(text))


def reply_style(conn, user) -> str:
    """What this person reads: Roman Urdu unless they chose English. Speech is always Urdu."""
    saved = get_setting(conn, f"tenant:{biz_id(user)}:reply:{user['id']}", "")
    return "en" if saved == "en" else "roman_ur"
_lock = threading.Lock()
_pending: dict = {}   # user id -> the one unfinished request
_recent: dict = {}    # (user id, "product" | "customer") -> {"name", "at"}


def currency(conn, business: int) -> str:
    return (get_setting(conn, f"tenant:{business}:currency", "") or get_setting(conn, "currency", "Rs.") or "").strip()


_ONES = {word: n for n, word in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen".split())}
_ONES.update({word: n * 10 for n, word in enumerate(
    "twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)})
_SCALE = {"hundred": 100, "thousand": 1000, "lakh": 100000}
_NUMBER_WORDS = re.compile(
    r"\b(?:{0})(?:(?:[ -]| and )(?:{0}))*\b".format("|".join([*_ONES, *_SCALE])), re.IGNORECASE)


def _digits(match) -> str:
    """Speech recognition often writes "five hundred"; amounts are read as digits."""
    words = [w for w in re.split(r"[ -]", match[0].lower()) if w != "and"]
    if words[0] in _SCALE or words == ["one"]:
        return match[0]  # "one" alone is usually not a quantity, nor is a bare "hundred"
    total = current = 0
    for word in words:
        if word in _ONES:
            current += _ONES[word]
        elif word == "hundred":
            current = max(current, 1) * 100
        else:
            total, current = total + max(current, 1) * _SCALE[word], 0
    return str(total + current)


def _clean(text: str) -> str:
    text = _NUMBER_WORDS.sub(_digits, text)
    text = re.sub(r"(?<!\d)\.|\.(?!\d)|[?!۔؟]+", " ", text.translate(_DIGITS))
    return " ".join(text.split())


def _command_text(text: str) -> str:
    return " ".join(_clean(text).split())


def _help(role: str) -> dict:
    names = ", ".join(where(s["path"]) for s in SCREENS if role in s["roles"])
    can = ["record an expense (\"add expense 500 for tea\")", "add a customer", "receive a payment (\"Ali ne 500 diye\")",
           "make a sale (\"sell 2 rice to Ali on udhaar\")", "tell you what a customer owes"]
    if role in STAFF:
        can += ["change stock (\"add 3 rice to stock\")", "add a product or change its price",
                "record a purchase", "explain figures (\"what is gross profit\")"]
    if role in OWNER:
        can.append("create a list (\"create list Vehicles with plate, model\")")
    return {"tool": "help", "answer":
            f"I can open a screen (say \"open stock\"): {names}. I can also {', '.join(can)}. "
            "I always ask you to confirm before changing anything, and you can watch and stop me. "
            "Ask \"how do I …\" and I show you which buttons to press. "
            "When the assistant is online I answer other questions about your data."}


def route(text: str, role: str):
    """Help, screens, instructions and sensitive requests: no data is touched."""
    said = _clean(text.replace(",", " ")).lower()
    if _GREETING.fullmatch(said):
        return {"tool": "help", "answer": "Hello. " + _help(role)["answer"]}
    if _HELP.fullmatch(said):
        return _help(role)
    return agent_help.route(said, role, parse(text) is not None)


_ADD = r"add|receive|increase|plus|jama|barha\w*|شامل|جمع|بڑھا\w*"
_REMOVE = r"remove|reduce|deduct|decrease|subtract|minus|nikalo?|kam|نکال\w*|کم"
_STOCK_WORD = re.compile(r"\b(?:stock|inventory)\b|اسٹاک|سٹاک", re.IGNORECASE)
_FILLER = re.compile(r"\b(?:please|the|to|in|into|from|of|units?|stock|inventory|mein|me|main|se|karo|kar|do|karein|karen|"
                     r"also|then|my|ka|ki|ke|kardo|kardein|kijiye|dijiye|dein)\b|اسٹاک|سٹاک|میں|سے|کریں|کرو", re.IGNORECASE)


def stock_changes(said: str):
    """Changes named in a stock request, e.g. "add 3 rice, 2 tea and remove 1 pen from stock"."""
    has_stock = bool(_STOCK_WORD.search(said))
    if re.search(r"\b(?:expense|kharcha|customer|supplier|price|udhaar|list|payment)\b|خرچہ", said, re.IGNORECASE):
        return None
    if not (has_stock or re.search(r"\b(?:increase|decrease)\b", said, re.IGNORECASE)):
        return None
    changes, sign = [], 0
    for clause in re.split(r"\s*(?:,|،| and | aur | then | اور | تے )\s*", said):
        add = re.search(rf"(?<!\w)(?:{_ADD})(?!\w)", clause, re.IGNORECASE)
        remove = re.search(rf"(?<!\w)(?:{_REMOVE})(?!\w)", clause, re.IGNORECASE)
        if bool(add) != bool(remove):
            sign = 1 if add else -1
        rest = re.sub(rf"(?<!\w)(?:{_ADD}|{_REMOVE})(?!\w)", " ", clause, flags=re.IGNORECASE)
        rest = " ".join(_FILLER.sub(" ", rest).split())
        if not rest:
            continue
        match = (re.fullmatch(r"(?P<product>.+?) (?:by )?(?P<qty>\d+(?:\.\d+)?)", rest)
                 if re.search(r"\bby \d", rest) else None) \
            or re.fullmatch(r"(?:by )?(?P<qty>\d+(?:\.\d+)?) (?:x )?(?P<product>.+)", rest) \
            or re.fullmatch(r"(?P<product>.+?) (?:by )?(?P<qty>\d+(?:\.\d+)?)", rest) \
            or (re.fullmatch(r"(?P<product>[^\d]+)", rest) if add or remove else None)
        if not match or not sign:
            return None
        found = match.groupdict()
        product = re.sub(r" by$", "", found["product"]).strip()
        changes.append({"product": product, "qty": found.get("qty"), "sign": sign})
    return changes or None


def parse(text: str):
    """(tool, args) for a command recognised without a model, else None."""
    said = _command_text(text)
    changes = stock_changes(said)
    if changes:
        return "adjust_stock", {"changes": changes}
    for tool, pattern, fixed in _COMMANDS:
        # commas separate list fields and sale lines; elsewhere they are noise
        subject = said if tool in ("create_list", "create_sale") else " ".join(said.replace(",", " ").split())
        match = re.fullmatch(pattern, subject, re.IGNORECASE)
        if not match:
            continue
        args = {**{k: v.strip(" ,،") for k, v in match.groupdict().items() if v}, **fixed}
        if tool == "create_sale":
            parts = [p for p in re.split(r"\s*(?:,|،| and | aur | اور | تے )\s*", args["lines"]) if p]
            lines = [_sale_line(p) for p in parts]
            if not all(lines):
                continue
            args["lines"] = [{"qty": "1", **{k: v for k, v in m.groupdict().items() if v}} for m in lines]
            if args.get("qty2") and len(lines) == 1 and not _LINE.fullmatch(parts[0]) and not re.search(r"\d", parts[0]):
                args["lines"][0]["qty"] = args["qty2"]
            args.pop("qty2", None)
            args["udhaar"] = bool(args.get("udhaar"))
        if tool == "create_list" and args.get("fields"):
            args["fields"] = [f for f in re.split(r"\s*(?:,|،| and )\s*", args["fields"]) if f]
        return tool, args
    return None


def _number(value):
    try:
        number = float(str(value).translate(_DIGITS))
    except (TypeError, ValueError):
        return None
    return number if 0 < number <= 1_000_000_000 else None


def _show(number: float) -> str:
    return f"{number:,.2f}".removesuffix(".00")


def _find(conn, business: int, table: str, words: str):
    columns = {"products": "id, name, stock_qty, sale_price, cost_price",
               "customers": "id, name, COALESCE(balance,0) AS balance", "suppliers": "id, name"}[table]
    exact_extra = {"products": "OR sku=? OR barcode=?", "customers": "OR phone=?", "suppliers": ""}[table]
    base = f"SELECT {columns} FROM {table} WHERE is_archived=0 AND business_id=? AND "
    rows = conn.execute(base + f"(LOWER(name)=LOWER(?) {exact_extra})",
                        (business, words, *([words] * exact_extra.count("?")))).fetchall()
    rows = rows or conn.execute(base + "LOWER(name) LIKE LOWER(?) ORDER BY name LIMIT 6",
                                (business, f"%{words}%")).fetchall()
    return [dict(r) for r in rows]


def _remembered(uid: int, kind: str) -> str:
    memory = _recent.get((uid, kind))
    return memory["name"] if memory and time.time() - memory["at"] < TTL else ""


def _remember(uid: int, kind: str, name: str) -> None:
    _recent[(uid, kind)] = {"name": name, "at": time.time()}


def ledger_answer(text: str, user, conn):
    """What a customer owes, or their latest payments, read fresh from the records."""
    said = _command_text(text)
    for pattern, wanted in [(p, "payments") for p in _PAYMENTS] + [(p, "balance") for p in _BALANCE]:
        match = re.fullmatch(pattern, said, re.IGNORECASE)
        if not match:
            continue
        uid, business, name = user["id"], biz_id(user), match["customer"].strip()
        if name.lower() in _ABOUT_THEM:
            name = _remembered(uid, "customer")
        found = _find(conn, business, "customers", name) if name else []
        if not found:
            continue  # another pattern may split the words correctly
        words, money = WORDS[reply_style(conn, user)], currency(conn, business)
        if wanted == "balance" and len(found) > 1:
            return {"tool": "balance", "answer": "\n".join(
                words["owes"].format(c["name"], f"{money} {_show(c['balance'])}") for c in found)}
        if len(found) > 1:
            return {"tool": "balance", "answer": words["which"].format(", ".join(c["name"] for c in found))}
        customer = found[0]
        _remember(uid, "customer", customer["name"])
        if wanted == "payments":
            count = min(int(match["n"] or 5), 20)
            rows = conn.execute(
                "SELECT amount, created_at FROM customer_ledger WHERE business_id=? AND customer_id=? "
                "AND entry_type='payment' ORDER BY id DESC LIMIT ?", (business, customer["id"], count)).fetchall()
            if not rows:
                return {"tool": "balance", "answer": words["no_payments"].format(customer["name"])}
            listed = "\n".join(f"• {r['created_at'][:10]}: {money} {_show(-r['amount'])}" for r in rows)
            return {"tool": "balance", "answer": words["payments"].format(customer["name"]) + "\n" + listed}
        key = "owes" if customer["balance"] > 0 else "owes_nothing"
        return {"tool": "balance", "answer": words[key].format(customer["name"], f"{money} {_show(customer['balance'])}")}
    return None


_METRICS = {  # spoken name -> key
    "revenue": "revenue", "sales total": "revenue", "gross profit": "gross", "net profit": "net",
    "cost of goods": "cogs", "cost of goods sold": "cogs", "outstanding": "outstanding", "total udhaar": "outstanding",
    "stock value": "stock", "low stock": "low",
}


def explain(text: str, user, conn):
    """Explain a report figure with the actual numbers and the rule the reports use."""
    said = _command_text(text).lower()
    match = re.fullmatch(r"(?:what is|what's|explain|what does)(?: the| my)? (?P<m>[a-z ]+?)(?: mean| figure)?", said) \
        or re.fullmatch(r"(?P<m>[a-z ]+?) (?:kya hai|kya hota hai|samjhao)", said)
    key = match and _METRICS.get(match["m"])
    if not key:
        return None
    if role_of(user) not in STAFF:
        return {"tool": "help", "answer": "Your role cannot see these figures."}
    money = currency(conn, biz_id(user))
    show = lambda value: f"{money} {_show(value)}"
    today = dt.date.today()
    start, end = today.replace(day=1).isoformat(), today.isoformat()
    if key == "outstanding":
        data = reports.outstanding(user=user, conn=conn)
        text = (f"Outstanding is what customers still owe on unpaid or part-paid sales: "
                f"{show(data['total_outstanding'])} on {data['count']} sale(s). See Reports, Who owes you.")
        return {"tool": "explain", "answer": text}
    if key in ("stock", "low"):
        data = reports.stock_report(user=user, conn=conn)
        value = data.get("stock_value", data.get("total_value", 0))
        low = data.get("low_stock_count", data.get("low_count", 0))
        text = (f"Stock value is each product's quantity times its cost price, added up: {show(value)}."
                if key == "stock" else
                f"A product is low on stock when its quantity is at or below its minimum level: {low} product(s) now.")
        return {"tool": "explain", "answer": text + " See Reports, Stock."}
    s = reports.summary(from_d=start, to_d=end, user=user, conn=conn)
    period = f"From {start} to {end}: "
    texts = {
        "revenue": f"Revenue is the total of all sales, including tax, less returns. {period}{show(s['revenue'])} from {s.get('orders', s.get('count', 0))} receipt(s).",
        "cogs": f"Cost of goods sold is the cost price of the items sold. {period}{show(s['cost_of_goods'])}.",
        "gross": f"Gross profit is revenue minus tax minus cost of goods sold. {period}{show(s['revenue'])} − {show(s['tax'])} − {show(s['cost_of_goods'])} = {show(s['gross_profit'])}.",
        "net": f"Net profit is gross profit minus expenses. {period}{show(s['gross_profit'])} − {show(s.get('expenses', s['gross_profit'] - s['net_profit']))} = {show(s['net_profit'])}.",
    }
    return {"tool": "explain", "answer": texts[key] + " See Reports, Summary."}


def prepare(tool: str, args: dict, user, conn, lang: str) -> dict:
    """Validate a requested action: refuse, ask for what is missing, or ask to confirm."""
    roles, path = ACTIONS[tool]
    if role_of(user) not in roles:
        return {"tool": "help", "answer": "Your role does not allow that."}
    words, uid, business = WORDS[lang], user["id"], biz_id(user)
    args = json.loads(json.dumps(args))  # a private copy
    money = currency(conn, business)
    show: dict = {}

    class Reply(Exception):
        pass

    def ask(need, question, options=None, target=None):
        _pending[uid] = {"tool": tool, "args": args, "need": need, "options": options, "target": target,
                         "lang": lang, "business": business, "expires": time.time() + TTL}
        raise Reply({"tool": "ask", "answer": question})

    def text_of(need, question, limit=120):
        value = str(args.get(need) or "").strip()[:limit]
        return value or ask(need, question)

    def number_of(need, question):
        value = _number(args.get(need))
        return value if value is not None else ask(need, question)

    def record(kind, holder, key):
        """Resolve a spoken name to one record, asking when it is unknown or ambiguous."""
        table = kind + "s"
        if not holder.get(f"{kind}_id"):
            name = str(holder.get(key) or "").strip()
            if name.lower() in (*_ABOUT_THEM, "it", "that", "isko", "usko", "اسے"):
                name = _remembered(uid, kind)
            path_to = next(([group, args[group].index(holder)] for group in ("lines", "changes")
                            if holder is not args and holder in args.get(group, [])), [])
            if not name:
                ask(key, words[f"ask_{kind}"], target=path_to)
            found = _find(conn, business, table, name)
            if not found:
                ask(key, words[f"no_{kind}"].format(name), target=path_to)
            if len(found) > 1:
                listed = "\n".join(f"{i}. {r['name']}" for i, r in enumerate(found, 1))
                ask("choice", words["which"].format(listed), found, [*path_to, f"{kind}_id"])
            holder[f"{kind}_id"] = found[0]["id"]
        row = conn.execute(f"SELECT * FROM {table} WHERE id=? AND business_id=? AND is_archived=0",
                           (holder[f"{kind}_id"], business)).fetchone()
        if not row:
            raise Reply({"tool": "help", "answer": words["expired"]})
        if kind in ("product", "customer"):
            _remember(uid, kind, row["name"])
        return dict(row)

    try:
        if tool == "add_expense":
            amount = number_of("amount", words["ask_amount"])
            category = str(args.get("category") or "General").strip()[:60]
            payload = {"amount": amount, "category": category[:1].upper() + category[1:], "note": ""}
            summary = f"add expense {money} {_show(amount)}, category {payload['category']}"
        elif tool == "adjust_stock":
            if "changes" not in args:
                args["changes"] = [{k: args.pop(k) for k in ("product", "product_id", "qty", "sign") if k in args}]
            if not isinstance(args["changes"], list) or not args["changes"]:
                return {"tool": "help", "answer": words["ask_product"]}
            payload, listed, changed = {"changes": []}, [], set()
            for index, line in enumerate(args["changes"][:20]):
                row = record("product", line, "product")
                qty = _number(line.get("qty"))
                if qty is None:
                    ask("qty", f"{row['name']}: {words['ask_qty']}", target=["changes", index])
                change = qty * (-1 if line.get("sign") == -1 else 1)
                have = row["stock_qty"] or 0
                if row["id"] in changed:
                    return {"tool": "help", "answer": f"{row['name']} is named twice."}
                changed.add(row["id"])
                if have + change < 0:
                    return {"tool": "help", "answer": f"Only {_show(have)} of {row['name']} are in stock. Nothing was changed."}
                payload["changes"].append({"product_id": row["id"], "qty": change,
                                           "reason": str(args.get("reason") or "assistant")[:120]})
                listed.append(f"{'add' if change > 0 else 'remove'} {_show(qty)} {row['name']} "
                              f"(stock {_show(have)} → {_show(have + change)})")
            show["changes"] = listed
            summary = listed[0] if len(listed) == 1 else "\n" + "\n".join(f"{i}. {t}" for i, t in enumerate(listed, 1))
        elif tool == "record_payment":
            row = record("customer", args, "customer")
            owed = row["balance"] or 0
            if owed <= 0:
                return {"tool": "help", "answer": words["owes_nothing"].format(row["name"])}
            amount = number_of("amount", words["ask_received"])
            if amount > owed:
                return {"tool": "help", "answer": words["owes"].format(row["name"], f"{money} {_show(owed)}")}
            payload = {"customer_id": row["id"], "amount": amount, "method": "cash", "note": "assistant"}
            show["customer"] = row["name"]
            summary = (f"receive {money} {_show(amount)} cash from {row['name']} "
                       f"(owes {_show(owed)} → {_show(round(owed - amount, 2))})")
        elif tool == "add_product":
            name = text_of("name", words["ask_name"])
            price = number_of("sale_price", words["ask_price"])
            payload = {"name": name, "sale_price": price}
            for extra in ("cost_price", "stock_qty"):
                if _number(args.get(extra)) is not None:
                    payload[extra] = _number(args[extra])
            if any(p["name"].lower() == name.lower() for p in _find(conn, business, "products", name)):
                return {"tool": "help", "answer": f"A product called {name} already exists."}
            summary = f"add product {name}, price {money} {_show(price)}" + "".join(
                f", {label} {_show(payload[key])}" for key, label in (("cost_price", "cost"), ("stock_qty", "stock")) if key in payload)
        elif tool == "set_price":
            row = record("product", args, "product")
            price = number_of("sale_price", words["ask_price"])
            payload = {"product_id": row["id"], "sale_price": price}
            show["product"] = row["name"]
            summary = f"change the price of {row['name']} from {money} {_show(row['sale_price'] or 0)} to {money} {_show(price)}"
        elif tool == "record_purchase":
            row = record("product", args, "product")
            qty = number_of("qty", words["ask_qty"])
            cost = number_of("cost_price", words["ask_cost"])
            supplier = record("supplier", args, "supplier") if args.get("supplier") or args.get("supplier_id") else None
            payload = {"items": [{"product_id": row["id"], "qty": qty, "cost_price": cost}],
                       "supplier_id": supplier and supplier["id"]}
            summary = (f"record a purchase of {_show(qty)} {row['name']} at {money} {_show(cost)} each"
                       + (f" from {supplier['name']}" if supplier else "") + f", total {money} {_show(qty * cost)}")
        elif tool == "create_sale":
            lines = args.get("lines")
            if not isinstance(lines, list) or not lines:
                return {"tool": "help", "answer": 'Say what to sell, for example "sell 2 rice to Ali".'}
            items, show["lines"] = [], []
            for line in lines[:20]:
                row = record("product", line, "product")
                qty = _number(line.get("qty")) or 1
                if qty > (row["stock_qty"] or 0):
                    return {"tool": "help", "answer": f"Only {_show(row['stock_qty'] or 0)} of {row['name']} are in stock."}
                if any(i["product_id"] == row["id"] for i in items):
                    return {"tool": "help", "answer": f"{row['name']} is named twice."}
                items.append({"product_id": row["id"], "qty": qty})
                show["lines"].append({"name": row["name"], "qty": qty})
            udhaar_sale = bool(args.get("udhaar"))
            customer = None
            if udhaar_sale or args.get("customer") or args.get("customer_id"):
                customer = record("customer", args, "customer")
            # the checkout's own arithmetic decides the total
            total = float(sales._sale_totals(conn, {"items": items}, business)[4])
            payload = {"items": items, "customer_id": customer and customer["id"], "allow_partial": udhaar_sale,
                       "payments": [] if udhaar_sale else [{"method": "cash", "amount": total}]}
            listed = ", ".join(f"{_show(l['qty'])} × {l['name']}" for l in show["lines"])
            summary = (f"sell {listed}, total {money} {_show(total)}, "
                       + (f"on {customer['name']}'s udhaar" if udhaar_sale else
                          "paid in cash" + (f" by {customer['name']}" if customer else "")))
        elif tool == "create_list":
            name = text_of("name", words["ask_name"], 60)
            fields = args.get("fields")
            if isinstance(fields, str):
                fields = [f.strip() for f in re.split(r",|،| and ", fields) if f.strip()]
            if not fields:
                ask("fields", words["ask_fields"])
            fields = [str(f)[:60] for f in fields[:20]]
            payload = {"name": name, "fields": [{"name": f, "ftype": "text", "settings": {}} for f in fields]}
            summary = f"create the list {name} with text fields: {', '.join(fields)}"
        else:
            kind = "customer" if tool == "add_customer" else "supplier"
            name = text_of("name", words["ask_name"])
            payload = {"name": name}
            if args.get("phone"):
                payload["phone"] = str(args["phone"]).strip()[:20]
            same = any(r["name"].lower() == name.lower() for r in _find(conn, business, kind + "s", name))
            summary = f"add {kind} {name}" + (f", phone {payload['phone']}" if "phone" in payload else "") \
                      + (f" (a {kind} with this name already exists)" if same else "")
    except Reply as reply:
        return reply.args[0]
    if lang != "en":
        summary = roman.tr(summary)
    action = secrets.token_hex(8)
    _pending[uid] = {"tool": tool, "id": action, "payload": payload, "show": show, "summary": summary, "path": path,
                     "lang": lang, "business": business, "expires": time.time() + TTL}
    return {"tool": "confirm", "action_id": action, "answer": words["confirm"].format(summary)}


def _endpoint(router, name):
    return next(r.endpoint for r in router.routes if r.endpoint.__name__ == name)


def _run(tool: str, payload: dict, action: str, user, conn):
    """Without a screen: the same service functions the screens call, with the same checks."""
    if tool == "add_expense":
        return expenses.create_expense(payload=payload, user=user, conn=conn)
    if tool == "adjust_stock":
        return [inventory.adjust(payload=change, user=user, conn=conn) for change in payload["changes"]]
    if tool == "record_payment":
        body = {k: v for k, v in payload.items() if k != "customer_id"}
        return udhaar.receive_payment(customer_id=payload["customer_id"], payload=body, user=user,
                                      conn=conn, idempotency_key=action)
    if tool == "create_sale":
        return sales.create_sale(payload=payload, user=user, conn=conn, idempotency_key=action)
    if tool == "record_purchase":
        return inventory.create_purchase(payload=payload, user=user, conn=conn, idempotency_key=action)
    if tool == "create_list":
        return builder.create_table(payload=payload, user=user, conn=conn)
    if tool == "set_price":
        return _endpoint(catalog.products_router, "update")(
            record_id=payload["product_id"], payload={"sale_price": payload["sale_price"]}, user=user, conn=conn)
    router = {"add_product": catalog.products_router, "add_customer": people.customers_router,
              "add_supplier": people.suppliers_router}[tool]
    return _endpoint(router, "create")(payload=payload, user=user, conn=conn)


def decide(action_id, accept: bool, user, conn, on_screen: bool = False) -> dict:
    """Confirm or cancel. Taking the request out first means it can never run twice."""
    with _lock:
        waiting = _pending.get(user["id"])
        if (not waiting or "id" not in waiting or (action_id and waiting["id"] != action_id)
                or waiting["expires"] < time.time() or waiting["business"] != biz_id(user)):
            return {"tool": "help", "answer": WORDS["en"]["expired"]}
        del _pending[user["id"]]
    words = WORDS[waiting["lang"]]
    if not accept:
        return {"tool": "cancelled", "answer": words["cancel"]}
    if on_screen:
        return {"tool": "operate", "answer": words["working"].format(waiting["summary"]),
                "steps": agent_screens.steps(waiting["tool"], waiting["payload"], waiting["show"]),
                "done_text": words["done"].format(waiting["summary"]), "failed_text": words["failed"]}
    try:
        _run(waiting["tool"], waiting["payload"], waiting["id"], user, conn)
    except HTTPException as exc:
        return {"tool": "help", "answer": f"{exc.detail} {words['cancel']}"}
    return {"tool": "done", "path": waiting["path"], "answer": words["done"].format(waiting["summary"])}


def handle(text: str, user, conn, on_screen: bool = False, page: dict | None = None):
    """A finished reply for anything handled on this computer, otherwise None."""
    role, uid = role_of(user), user["id"]
    said = _clean(text.replace(",", " ")).lower()
    waiting = _pending.get(uid)
    if waiting and (waiting["expires"] < time.time() or waiting["business"] != biz_id(user)):
        _pending.pop(uid, None)
        waiting = None
    if waiting and "id" in waiting:
        if _YES.fullmatch(said):
            return decide(waiting["id"], True, user, conn, on_screen)
        if _NO.fullmatch(said):
            return decide(waiting["id"], False, user, conn)
    if waiting and "need" in waiting and _NO.fullmatch(said):
        _pending.pop(uid, None)
        return {"tool": "cancelled", "answer": WORDS[waiting["lang"]]["cancel"]}
    known = route(text, role)
    command = None if known else parse(text)
    if not known and not command:
        asked = agent_help.control(said, page)
        if asked:
            return asked
    if not known and not command and page and agent_page.asks_about_screen(text):
        return agent_page.explain(text, page)
    answering = bool(waiting and "need" in waiting)
    if not known and not command and not answering:
        known = explain(text, user, conn) or ledger_answer(text, user, conn) or agent_help.short_task(said, role)
    if known or command:
        _pending.pop(uid, None)  # a new request replaces the unfinished one
        return known or prepare(command[0], command[1], user, conn, reply_style(conn, user))
    if not answering:
        return None
    args, need, answer = json.loads(json.dumps(waiting["args"])), waiting["need"], _command_text(text)
    holder = args
    for step in (waiting.get("target") or [])[:2]:
        holder = holder[step]
    if need == "choice":
        options = waiting["options"]
        chosen = (options[int(answer) - 1] if answer.isdigit() and 0 < int(answer) <= len(options)
                  else next((o for o in options if o["name"].lower() == answer.lower()), None))
        if not chosen:
            return {"tool": "ask", "answer": WORDS[waiting["lang"]]["which"].format(
                "\n".join(f"{i}. {p['name']}" for i, p in enumerate(options, 1)))}
        holder[waiting["target"][-1]] = chosen["id"]
    else:
        number = re.search(r"\d+(?:\.\d+)?", answer)
        holder[need] = ((number[0] if number else None)
                        if need in ("amount", "qty", "sale_price", "cost_price") else answer)
    return prepare(waiting["tool"], args, user, conn, waiting["lang"])


def _model_guide(chosen: dict, text: str, role: str):
    """The model only picks which entry of the app map answers; the words come from the map."""
    tool, args = chosen.get("tool"), chosen.get("args") or {}
    if tool == "guide":
        task = next((t for t in TASKS if t["key"] == args.get("task")), None)
        return agent_help.guide(task, role) if task else agent_help.fallback(text, role)
    if tool == "screen":
        target = next((s for s in SCREENS if s["path"] == args.get("path")), None)
        return agent_help.locate(target, role) if target else agent_help.fallback(text, role)
    if tool == "meaning":
        entry = CONCEPTS.get(args.get("word"))
        return {"tool": "explain", "answer": entry[1]} if entry else agent_help.fallback(text, role)
    if tool == "unknown":
        return agent_help.fallback(text, role)
    return None


def _product_names(conn, business: int, limit: int = 120) -> list:
    return [r["name"] for r in conn.execute(
        "SELECT name FROM products WHERE is_archived=0 AND business_id=? ORDER BY name LIMIT ?", (business, limit)).fetchall()]


def model_command(text: str, llm, user, conn, context: str = ""):
    """Let the model name a tool for other phrasings or languages. It decides nothing else:
    numbers must appear in the request, and the same checks and confirmation follow."""
    names = _product_names(conn, biz_id(user))
    prompt = (
        "A shopkeeper typed or said a request in English, Urdu, Roman Urdu, Punjabi or Pashto. Reply with JSON only: "
        '{"tool": one of ' + ", ".join(f'"{t}"' for t in ACTIONS) + ', "query", '
        '"language": one of "en", "ur", "roman_ur", "pa", "ps", "args": {...}}. '
        "add_expense: amount, category. adjust_stock: changes (list of {product, qty, sign: 1 add or -1 remove}). "
        "add_customer, add_supplier: name, phone. record_payment (money received from a customer who owes it): customer, amount. "
        "add_product: name, sale_price, cost_price, stock_qty. set_price: product, sale_price. "
        "record_purchase (goods bought for the shop): product, qty, cost_price, supplier. "
        "create_sale (goods sold to a buyer): lines (list of {product, qty}), customer, udhaar (true if unpaid). "
        "create_list: name, fields (list). "
        "Product and customer values are the words used in the request; when the request is in Urdu script, write the name in English "
        "letters as it would be spelled in a shop"
        + (", choosing the closest of the shop's products: " + "; ".join(names) if names else "") + ". "
        "A quantity with a unit such as 10 kilo is the number 10. A request to sell or to make a sale is create_sale even when the product "
        "or customer is missing: put what is said. Making a staff, cashier or manager account, or changing a role or a password, is "
        'never "query" and never create_*: it is "guide" with the matching task. "Hello" or thanks is "help". '
        'Copy numbers from the request; never invent or calculate one. Use "query" only for questions about the figures '
        'in the shop\'s records. Questions about using the app (how, where, which button, or a change to users, passwords, '
        'phones, backups, settings or access): "guide" with args {"task": one of '
        + ", ".join(f"{t['key']} = {t['title']}" for t in TASKS)
        + '} or "screen" with args {"path": one of ' + ", ".join(f"{s['path']} = {s['name']}" for s in SCREENS)
        + '}. Asking what a word means or how something works: "meaning" with args {"word": one of ' + ", ".join(CONCEPTS)
        + '}. Only if the request is clearly not about this shop or app: "unknown".')
    try:
        asked = text if not context or len(text.split()) > 8 else f"{text}\n\n(The conversation so far, for words such as \"that\":\n{context})"
        chosen = json.loads(llm([{"role": "system", "content": prompt}, {"role": "user", "content": asked}]))
        answered = _model_guide(chosen, text, role_of(user))
        if answered:
            return answered
        tool, args = chosen.get("tool"), chosen.get("args") or {}
    except (ValueError, AttributeError, TypeError):
        return None
    if tool not in ACTIONS or not isinstance(args, dict):
        return None
    typed = {float(t) for t in re.findall(r"\d+(?:\.\d+)?", _clean(text.replace(",", " ")))}
    typed |= spoken_values(text)

    def checked(values: dict, keys) -> dict:
        kept = {k: v for k, v in values.items() if k in keys}
        for key in ("amount", "qty", "sale_price", "cost_price", "stock_qty"):
            number = _number(kept.get(key))
            if number is not None and number not in typed:
                kept.pop(key)
        return kept

    said = _clean(text.replace(",", " ")).lower()

    arabic = bool(re.search("[\u0600-\u06ff]", text))
    kinds = {"product": "products", "customer": "customers", "supplier": "suppliers"}
    business = biz_id(user)

    def copied(values: dict) -> dict:
        """A name must be the request's own words, a record this shop really has, or (for Urdu script) an English
        spelling of those words. The model may not invent one: records are looked up again, and the person confirms."""
        kept = {}
        for key, value in values.items():
            if key not in ("category", "product", "customer", "supplier", "name"):
                kept[key] = value
                continue
            word = value.strip() if isinstance(value, str) else ""
            if not word:
                continue
            if word.lower() in said or arabic \
                    or (key in kinds and _find(conn, business, kinds[key], word)):
                kept[key] = word
        return kept

    args = checked(args, ("amount", "category", "product", "qty", "sign", "name", "phone", "customer",
                          "sale_price", "cost_price", "stock_qty", "supplier", "lines", "udhaar", "fields", "changes"))
    if isinstance(args.get("changes"), list):
        args["changes"] = [copied(checked(c, ("product", "qty", "sign"))) for c in args["changes"] if isinstance(c, dict)]
    if "lines" in args:
        args["lines"] = [copied(checked(line, ("product", "qty"))) for line in args["lines"] if isinstance(line, dict)] \
            if isinstance(args["lines"], list) else []
    args = copied(args)
    # Punjabi and Pashto are recognised here from their own letters and words.
    return prepare(tool, args, user, conn, reply_style(conn, user))


if __name__ == "__main__":  # self-check: python -m app.agent_tools
    assert route("Open stock", "cashier")["path"] == "/stock"
    assert route("sales dikhao", "owner")["path"] == "/sales"
    assert route("delete user bilal", "owner")["tool"] == "guide"
    assert route("void sale INV-3", "owner")["path"] == "/sales"
    assert route("change my password", "cashier")["task"] == "own_password"
    assert "path" not in route("reset ali password", "cashier")
    assert route("remove 2 rice from stock", "owner") is None
    assert route("show me sales for yesterday", "owner") is None
    assert parse("Add expense 500.50 for tea.") == ("add_expense", {"amount": "500.50", "category": "tea"})
    got = lambda t: [(c["product"], c["qty"], c["sign"]) for c in parse(t)[1]["changes"]]
    assert got("add 3 units of Basmati Rice to stock") == [("Basmati Rice", "3", 1)]
    assert got("stock mein ۵ chawal add karo") == [("chawal", "5", 1)]
    assert got("increase rice stock by five") == [("rice", "5", 1)]
    assert got("add 3 rice, 2 green tea and 4 notebook to stock") == [("rice", "3", 1), ("green tea", "2", 1), ("notebook", "4", 1)]
    assert got("add 3 rice and remove 2 tea from stock") == [("rice", "3", 1), ("tea", "2", -1)]
    assert got("اسٹاک میں 5 Green Tea شامل کریں") == [("Green Tea", "5", 1)]
    assert parse("add 2 sugar to Ali") is None
    assert agent_page.asks_about_screen("there is this colourful thing on my screen, what is the meaning of this?")
    assert agent_page.asks_about_screen("what is on this page") and not agent_page.asks_about_screen("what is this month's sales")
    assert parse("add customer Ali Khan 03001234567")[1] == {"name": "Ali Khan", "phone": "03001234567"}
    assert parse("add customer") == ("add_customer", {})
    assert parse("how much did I spend on expenses") is None
    meant = lambda t: (agent_help.meaning(t, "cashier") or {}).get("answer", "")
    assert meant("udhaar kya hai").startswith("Udhaar means") and meant("what is a recovery code") and meant("shift kya hota hai")
    assert "bill" in meant("what is the past sales screen for") and meant("analytics screen kis liye hai") == ""  # owner only
    assert route("main password bhool gaya", "cashier")["answer"].startswith("The recovery code")
    assert not any(map(meant, ("ali ka udhaar kya hai", "aaj ki sale kya hai", "what is my total sale today")))
    assert asks_for_figures("how much did I sell this week") and asks_for_figures("aaj kitni sale hui")
    assert not any(map(asks_for_figures, ("add 5 rice to stock", "how do I see sales", "which button adds a customer",
                                          "create a list of customers", "sales kahan hain")))
    assert parse("Add expense five hundred for tea.")[1] == {"amount": "500", "category": "tea"}
    assert parse("add two thousand three hundred and five expense for rent") is None
    assert _clean("add twenty five rice to stock") == "add 25 rice to stock"
    assert parse("Record Rs 2000 received from customer Ali") == ("record_payment", {"amount": "2000", "customer": "Ali"})
    assert parse("Ali ne 500 diye")[1] == {"customer": "Ali", "amount": "500"}
    sale = parse("sell 2 rice, 1 green tea to Ali on udhaar")[1]
    assert [l["product"] for l in sale["lines"]] == ["rice", "green tea"] and sale["udhaar"] and sale["customer"] == "Ali"
    assert parse("add product Sugar 1kg price 180 cost 150 stock 20")[1] == {
        "name": "Sugar 1kg", "sale_price": "180", "cost_price": "150", "stock_qty": "20"}
    assert parse("create list Vehicles with plate, model")[1] == {"name": "Vehicles", "fields": ["plate", "model"]}
    assert parse("bought 5 rice at 1400 from Metro")[1]["supplier"] == "Metro"
    assert re.fullmatch(_BALANCE[2], "Ali ka balance")["customer"] == "Ali"
    assert language("د بجلۍ لګښت ثبت کړه") == "ps" and language("اج دی فروخت کنی اے") == "pa"
    print("agent tools ok")

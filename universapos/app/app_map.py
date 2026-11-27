"""The app as the assistant knows it: every screen, what each control does, how each job is
done, and which jobs are sensitive. The only source of screen names and instructions.

Keep it in step with the screens: ``python -m app.check_map`` fails the build when a menu
entry, button or version here no longer matches the app.
"""

APP_VERSION = "0.5.0"  # raise only after reviewing this file for the new version

ALL = ("cashier", "manager", "owner", "superadmin")
STAFF = ALL[1:]
OWNER = ALL[2:]


def S(path, area, name, roles, what, controls, say=""):
    """``say``: extra words people use for the screen (old names included), separated by |."""
    return {"path": path, "area": area, "name": name, "roles": roles, "what": what, "controls": controls,
            "say": [w for w in (name.lower() + "|" + say).split("|") if w]}


SCREENS = (
    S("/dashboard", "Home", "Today", ALL, "today's sales, chart (7, 14 or 30 days), recent sales, low stock",
      {"New sale": "start selling", "Add product": "open Products", "View all": "open Past sales",
       "Manage products": "open Products"},
      "dashboard|home|ڈیش بورڈ|ډشبورډ"),
    S("/ai", "Home", "Assistant", ALL, "type or speak requests",
      {"Listen": "hear the reply", "Ask": "send", "Confirm": "do the proposed change", "Cancel": "drop it",
       "Request access": "ask for approval", "Check again": "refresh access", "Save key": "online server only",
       "Voice": "choose how it listens and speaks", "Download": "get free listening, once"}, "ai assistant|assistant|اسسٹنٹ"),
    S("/ai-access", "Home", "Assistant access", STAFF, "business approval, shops and bill, who may use the assistant",
      {"Request access": "ask the platform to approve the business", "Give": "let this person use the assistant",
       "Remove": "take the assistant away", "Add another shop": "make a joining code",
       "Join business": "join with a code", "Switch off": "stop a shop's assistant", "Switch on": "allow a shop"},
      "access|assistant permission|permissions|اجازت"),
    S("/pos", "Sell", "New sale", ALL, "tap products, then charge",
      {"Charge": "open payment", "Complete sale": "save the sale", "All on udhaar": "nothing paid now",
       "Remove": "drop a cart line", "Print again": "reprint receipt", "Close": "close"},
      "sale|new sale|checkout|pos|counter|nayi sale|نئی فروخت|bill banana"),
    S("/sales", "Sell", "Past sales", ALL, "every receipt; click one to open it",
      {"Add payment": "receive money against a balance", "Print receipt": "print it", "Return items": "goods back",
       "Record return": "save the return", "Cancel return": "stop", "Void sale": "cancel the sale, stock returns",
       "Newer": "later page", "Older": "earlier page"},
      "sales|receipts|bills|past sales|sales history|فروخت|پلور"),
    S("/products", "Stock", "Products", ALL, "catalogue, prices, stock",
      {"+ Add": "new product", "Edit": "change a product", "Archive": "move to recycle bin", "Save": "save",
       "‹ Prev": "previous page", "Next ›": "next page"}, "products|items|saman|سامان|توکي"),
    S("/stock", "Stock", "Stock changes", ALL, "stock counts and recent changes",
      {"+ Adjust stock": "correct a count", "Apply": "save the change"}, "stock|inventory|maal|اسٹاک|سٹاک|stock changes"),
    S("/purchases", "Stock", "Purchases", ALL, "goods bought from suppliers",
      {"+ Record purchase": "add bought goods to stock", "Save": "save"}, "purchases|khareedari|خریداری|پیرودنه"),
    S("/suppliers", "Stock", "Suppliers", ALL, "who you buy from",
      {"+ Add": "new supplier", "Edit": "change", "Archive": "move to recycle bin", "Save": "save",
       "‹ Prev": "previous page", "Next ›": "next page"}, "suppliers|سپلائرز"),
    S("/customers", "Customers", "Customers", ALL, "customers and what they owe",
      {"+ Add": "new customer", "Edit": "change", "Ledger": "udhaar history and payments",
       "Receive payment": "save money received", "Archive": "move to recycle bin", "Save": "save",
       "‹ Prev": "previous page", "Next ›": "next page"}, "customers|gahak|گاہک|پیرودونکي|khata|udhaar|کھاتہ"),
    S("/expenses", "Money", "Expenses", ALL, "money spent",
      {"+ Add expense": "record spending", "Correct": "replace a wrong entry", "Reverse": "cancel with an opposite entry",
       "Save": "save", "Newer": "later page", "Older": "earlier page"},
      "expenses|kharcha|kharche|اخراجات|خرچہ|خرچے|لګښتونه"),
    S("/reports", "Money", "Reports", STAFF, "totals for a date range",
      {"Summary": "revenue, cost, profit", "Sales": "per day", "Top products": "best sellers",
       "Outstanding": "who owes", "Expenses": "spending", "Stock": "stock value", "Custom lists": "your lists"},
      "reports|report|profit|munafa|رپورٹ|رپورٹس|راپور|راپورونه"),
    S("/settings", "Manage", "Settings", OWNER, "shop name, currency, tax, receipt text",
      {"Save settings": "save"}, "settings|setting|ترتیبات"),
    S("/users", "Manage", "Staff", OWNER, "staff sign-ins and roles",
      {"+ Add user": "new sign-in", "Edit": "role, password, switch off", "Create": "save new user", "Save": "save"},
      "staff|users|user accounts|staff accounts|employees|mulazim|ملازم|صارفین"),
    S("/phones", "Manage", "Phones", OWNER, "pair or remove phones",
      {"Show pairing code": "QR code for a phone", "Remove": "phone loses access", "Check again": "refresh",
       "Close": "end the code"}, "phones|mobile|phone|موبائل|فون"),
    S("/business", "Manage", "Business", OWNER, "shop name; businesses",
      {"Save name": "rename the shop", "+ Add business": "online server only"}, "business"),
    S("/backups", "Manage", "Backup & data", OWNER, "backups, restore, move to another computer",
      {"Create backup now": "save a copy now", "Restore": "replace data with this copy",
       "Download package (.zip)": "whole shop in one file", "Restore package…": "load such a file",
       "Load demo data": "sample data, empty shop only"}, "backups|backup|backup and data|data|بیک اپ"),
    S("/builder", "Manage", "Lists", OWNER, "your own lists and fields",
      {"+ Create a list": "new list", "+ Add field": "another field", "Create list": "save", "Remove field": "drop it",
       "Add field": "add to the list", "+ New field": "add to the list", "Rename": "rename", "Archive": "archive field",
       "Archive list": "archive the list", "Open records": "see records", "Save staff access": "save",
       "Save field access": "save", "Save public form": "save"}, "lists|list builder|business builder"),
    S("/recycle", "Manage", "Recycle bin", OWNER, "archived records",
      {"Restore": "bring back"}, "recycle bin|recycle|trash|deleted"),
    S("/audit", "Manage", "Audit log", OWNER, "who changed what", {}, "audit|audit log|history of changes"),
    S("/external", "Manage", "External POS", OWNER, "other POS databases (not usable in the desktop app yet)",
      {"+ Connect database": "add", "Add connection": "save", "Test": "check", "Tables": "its tables", "Discover tables": "list tables",
       "Browse": "view", "Approve": "allow a table", "Revoke": "disallow"}, "external|external pos"),
)

# Controls present on every screen.
GLOBAL = {"Speak": "talk to the assistant", "Ask assistant": "open or close the assistant", "Retry": "load again"}

# Words on coloured labels and figure boxes.
MARKS = {
    "completed": "paid in full", "partial": "partly paid; the rest is udhaar", "voided": "cancelled; stock went back",
    "returned": "goods that came back", "ok": "stock above minimum", "low": "at or below minimum: reorder",
    "reversed": "cancelled by an opposite entry", "removed": "no longer has access",
    "access needed": "assistant not approved or not given to you", "waiting for approval": "asked, not decided",
    "offline": "online service unreachable; selling works", "owner": "owns the shop", "manager": "manager account",
    "cashier": "cashier account",
}
TILES = {
    "revenue today": "today's sales incl. tax, less returns", "this month": "sales since the 1st, less returns",
    "gross profit": "sales − tax − cost of goods, 30 days", "net profit": "gross profit − expenses, 30 days",
}


def T(key, title, path, match, steps, sensitive=False, roles=ALL):
    """One job. ``steps``: (control, instruction) in order on that screen. A control is a
    button's words, "css:…" for a field, "row:…" for a table row button, or "" for plain advice."""
    return {"key": key, "title": title, "path": path, "match": match, "steps": steps,
            "sensitive": sensitive, "roles": roles}


# Most specific first: the first match wins.
TASKS = (
    # ---- sensitive: the assistant shows the way, the person does it
    T("access", "Give or remove the assistant", "/ai-access",
      r"(give|allow|grant|remove|revoke|take away|stop).*(assistant|ai\b|agent)|(assistant|ai|agent) (access|permission)|اسسٹنٹ.*(اجازت|رسائی)",
      [("Give", "In People in this shop, press Give (or Remove) beside the person.")], True, STAFF),
    T("shop_join", "Add a shop to the business", "/ai-access",
      r"(add|join|connect|link).*(another shop|second shop|branch|business)|new branch|(switch|turn) (on|off).*(shop|branch)",
      [("Add another shop", "Main shop: press Add another shop to get a code."),
       ("", "On the other shop's computer open Home, Assistant access, type the code, press Join business."),
       ("", "To stop a shop, press its On · switch off button.")], True, OWNER),
    T("request_access", "Ask for assistant approval", "/ai-access", r"(request|get|apply).*(access|approval)",
      [("Request access", "Press Request access, then wait for approval.")], True, OWNER),
    T("password", "Change a password", "/users", r"password|پاس ورڈ",
      [("Edit", "Press Edit beside the person."), ("css:#user-password", "Type the new password."), ("Save", "Press Save.")],
      True, OWNER),
    T("user_off", "Switch off or change a staff sign-in", "/users",
      r"(delete|remove|deactivate|block|disable|switch off|change|edit|promote).*\b(user|account|staff|cashier|manager|employee|role)\b|\brole\b",
      [("Edit", "Press Edit beside the person."), ("css:#user-role", "Choose the role, or untick Can sign in to switch them off."),
       ("Save", "Press Save.")], True, OWNER),
    T("user_add", "Add a staff sign-in", "/users",
      r"(add|create|new|make|register).*\b(user|account|staff|cashier|manager|employee)\b|(naya|nayi) (cashier|manager|user)|نیا (کیشئر|مینیجر|صارف)",
      [("+ Add user", "Press + Add user."), ("css:#user-name", "Type a username."), ("css:#user-role", "Choose the role."),
       ("css:#user-password", "Type a password of 8 or more characters."), ("Create", "Press Create.")], True, OWNER),
    T("phone_pair", "Pair a phone", "/phones", r"(pair|connect|link|add|setup|set up).*(phone|mobile)|(phone|mobile).*(pair|connect|jor)|qr|فون.*(جوڑ|کنیکٹ)",
      [("css:select", "Choose who the phone acts as."), ("Show pairing code", "Press Show pairing code."),
       ("", "In the phone app press Scan the code on the computer. The code works once, for 3 minutes.")], True, OWNER),
    T("phone_remove", "Remove a phone", "/phones", r"(remove|delete|revoke|disconnect|unpair|lost).*(phone|mobile)|(phone|mobile).*(lost|chori|gum)",
      [("Remove", "Press Remove beside the phone, then confirm.")], True, OWNER),
    T("restore", "Restore a backup", "/backups", r"restore.*(backup|data|package)|backup.*(restore|wapas)|بیک اپ.*(بحال|واپس)",
      [("Restore", "Press Restore beside the copy you want and confirm. Today's data is saved first. Then restart the app.")], True, OWNER),
    T("erase", "Erase data", "/backups", r"(delete|erase|wipe|clear|reset) (all|everything|the (database|shop|data)|my data|data)|سارا ڈیٹا",
      [("Create backup now", "The app has no erase button. Make a backup before any big change.")], True, OWNER),
    T("backup", "Take a backup", "/backups", r"back ?up|بیک اپ",
      [("Create backup now", "Press Create backup now. Use download beside it to keep a copy elsewhere.")], False, OWNER),
    T("move_pc", "Move the shop to another computer", "/backups", r"(move|transfer|shift).*(computer|pc|laptop)|another computer",
      [("Download package (.zip)", "Press Download package, copy the file to the new computer."),
       ("Restore package…", "On the new computer press Restore package and choose the file.")], True, OWNER),
    T("demo", "Load demo data", "/backups", r"demo|sample data|practice",
      [("Load demo data", "Press Load demo data (shown only in an empty shop).")], False, OWNER),
    T("void", "Cancel (void) a sale", "/sales", r"(void|cancel|delete|remove).*(sale|receipt|bill)|(sale|bill|receipt).*(cancel|khatam)|بل.*(منسوخ|ختم)",
      [("css:input[type=search]", "Find the receipt."), ("css:tbody tr", "Click the sale."),
       ("Void sale", "Press Void sale and confirm. Stock goes back.")], True, STAFF),
    T("return", "Return goods or refund", "/sales", r"\b(return|refund|exchange)\b|wapsi|واپسی",
      [("css:tbody tr", "Click the sale."), ("Return items", "Press Return items."), ("css:input[type=number]", "Type how many came back."),
       ("Record return", "Press Record return and confirm.")], True, STAFF),
    T("expense_fix", "Correct or reverse an expense", "/expenses",
      r"(reverse|correct|delete|remove|cancel|edit|change|fix|undo).*(expense|kharcha)|(expense|kharcha).*(wrong|ghalat|reverse|delete)|خرچ.*(غلط|حذف|واپس)",
      [("Correct", "Press Correct to replace it, or Reverse to cancel it."), ("Save", "Press Save (or confirm).")], True, STAFF),
    T("archive_product", "Remove a product", "/products", r"(delete|archive|remove) (the |a |this )?(product|item)\b",
      [("Edit", "Press Edit beside the product."), ("Archive", "Press Archive and confirm. It can be restored from Recycle bin.")], True, STAFF),
    T("archive_person", "Remove a customer or supplier", "/customers", r"(delete|archive|remove) (the |a |this )?(customer|supplier)\b",
      [("Edit", "Press Edit beside the person (suppliers are under Stock, Suppliers)."), ("Archive", "Press Archive and confirm.")], True, STAFF),
    T("recycle", "Bring back an archived record", "/recycle", r"(restore|recover|bring back|undelete|wapas).*(product|customer|supplier|record|item)|recycle",
      [("Restore", "Press Restore beside the record.")], True, OWNER),
    T("list_remove", "Archive a list or field", "/builder", r"(delete|drop|archive|remove).*\b(list|table|field|column)\b",
      [("css:main a", "Open the list in Lists."), ("Archive list", "Use Archive beside a field, or Archive list.")], True, OWNER),
    T("settings", "Change shop name, currency, tax or receipt text", "/settings",
      r"(change|set|edit|update|rename).*(shop name|business name|currency|tax|receipt (text|header|footer)|language)|dukan ka naam|دکان کا نام",
      [("css:main input", "Edit the field (shop name, currency, tax, receipt text)."), ("Save settings", "Press Save settings.")], True, OWNER),
    # ---- everyday jobs
    T("udhaar", "Give udhaar (credit sale)", "/pos", r"udh?aar|credit sale|on credit|ادھار",
      [("css:.product-tile", "Tap the products."), ("css:select[aria-label=Customer]", "Choose the customer (needed for udhaar)."),
       ("Charge", "Press Charge."), ("All on udhaar", "Press All on udhaar, or type the part paid and tick add the balance to udhaar."),
       ("Complete sale", "Press Complete sale.")]),
    T("discount", "Give a discount", "/pos", r"discount|riayat|رعایت",
      [("css:[aria-label=Discount]", "Type the discount on the sale (manager or owner)."), ("Charge", "Press Charge.")], False, STAFF),
    T("payment", "Receive udhaar money", "/customers", r"(receive|collect|take|record).*(payment|money)|wasool|وصول|payment (from|le)",
      [("css:input[aria-label^=Search]", "Search the customer."), ("Ledger", "Press Ledger."),
       ("css:input[aria-label='Amount received']", "Type the amount."), ("Receive payment", "Press Receive payment.")]),
    T("owes", "See who owes money", "/reports", r"who owes|outstanding|receivable|baqaya|باقی",
      [("Outstanding", "Press Outstanding.")], False, STAFF),
    T("print", "Print or reprint a receipt", "/sales", r"print|receipt again|رسید",
      [("css:tbody tr", "Click the sale."), ("Print receipt", "Press Print receipt.")]),
    T("sale", "Make a sale", "/pos", r"(make|do|new|create|start|ring up).*(sale|bill)|\bsell\b|bech|sale kaise|فروخت|بیچ",
      [("css:input[aria-label='Search or scan product']", "Search or scan the product."), ("css:.product-tile", "Tap it; change the quantity in the cart."),
       ("Charge", "Press Charge."), ("Complete sale", "Check the amount paid and press Complete sale.")]),
    T("product_add", "Add a product", "/products", r"(add|create|new|enter|register).*(product|item)|(naya|nayi) (product|item)|نئی (چیز|پروڈکٹ)",
      [("+ Add", "Press + Add."), ("css:[role=dialog] input", "Fill name, cost price, sale price and opening stock."), ("Save", "Press Save.")], False, STAFF),
    T("price", "Change a price", "/products", r"(change|set|update|edit).*(price|rate|qeemat)|(price|rate|qeemat).*(change|badal)|قیمت",
      [("css:input[aria-label^=Search]", "Search the product."), ("Edit", "Press Edit."), ("css:[role=dialog] input", "Change Sale price."),
       ("Save", "Press Save.")], False, STAFF),
    T("stock", "Correct stock", "/stock", r"(adjust|change|add|correct|update|increase|reduce).*stock|stock.*(add|kam|barha|theek)|اسٹاک",
      [("+ Adjust stock", "Press + Adjust stock."), ("css:[role=dialog] select", "Choose the product."),
       ("css:[role=dialog] input[type=number]", "Type + to add or - to remove, and a reason."), ("Apply", "Press Apply.")], False, STAFF),
    T("purchase", "Record a purchase", "/purchases", r"purchase|bought|khareed|خرید",
      [("+ Record purchase", "Press + Record purchase."), ("css:[role=dialog] select", "Choose product and supplier, enter quantity and unit cost."),
       ("Save", "Press Save.")], False, STAFF),
    T("expense_add", "Add an expense", "/expenses", r"(add|record|enter|write).*(expense|kharcha)|kharcha|expense|خرچ",
      [("+ Add expense", "Press + Add expense."), ("css:#expense-category", "Type the category."), ("css:#expense-amount", "Type the amount."),
       ("Save", "Press Save.")]),
    T("customer_add", "Add a customer", "/customers", r"(add|create|new|register).*(customer|gahak)|(naya|nayi) (customer|gahak)|نیا گاہک",
      [("+ Add", "Press + Add."), ("css:[role=dialog] input", "Type name and phone."), ("Save", "Press Save.")]),
    T("supplier_add", "Add a supplier", "/suppliers", r"(add|create|new|register).*supplier",
      [("+ Add", "Press + Add."), ("css:[role=dialog] input", "Type name and phone."), ("Save", "Press Save.")], False, STAFF),
    T("profit", "See profit and sales totals", "/reports", r"profit|munafa|report|منافع|رپورٹ",
      [("css:input[type=date]", "Choose the dates."), ("Summary", "Press Summary.")], False, STAFF),
    T("list_add", "Create your own list", "/builder", r"(create|make|new|add).*(list|table)",
      [("+ Create a list", "Press + Create a list."), ("css:[role=dialog] input", "Name it and add fields."), ("Create list", "Press Create list.")], False, OWNER),
    T("voice", "Choose how the assistant listens and speaks", "/ai", r"(voice|listen|speak|awaz|آواز).*(setting|change|choose|badal)|offline voice|change voice",
      [("Voice", "Press Voice and choose for listening and for speaking.")]),
)


def screen(path: str):
    base = "/" + str(path or "").strip("/").split("/")[0]
    return next((s for s in SCREENS if s["path"] == base), None)


def where(path: str) -> str:
    """"Manage → Staff" """
    s = screen(path)
    return s["name"] if s["area"] == s["name"] else f"{s['area']} → {s['name']}"

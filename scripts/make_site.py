"""Generates the public Munshi website (English and Urdu) into cloud/munshi_cloud/static/site/.

    python scripts/make_site.py

Five pages per language: index, download, help, privacy, terms. Every string is an (English, Urdu) pair. Pages are plain HTML with no
inline script or style (the service's Content-Security-Policy forbids both) and work with JavaScript off, except the support form and
the release facts, which site.js fills in. Old page addresses are redirected by cloud/munshi_cloud/site.py.
The Urdu text has not been reviewed by a native speaker.
"""

from __future__ import annotations

import html
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "cloud" / "munshi_cloud" / "static" / "site"
e = html.escape
URLANG, CUR = ' lang="ur"', ' aria-current="page"'
PAGES = ("index", "download", "help", "privacy", "terms")

# ------------------------------------------------------------------ shared pieces
NAV = [("download", ("Download", "ڈاؤن لوڈ")), ("help", ("Help", "مدد"))]
LOGIN = ("Login", "لاگ اِن")
SKIP = ("Skip to content", "مواد پر جائیں")
TAGLINE = ("Ask your shop's books in your own language.", "اپنی دکان کے کھاتے اپنی زبان میں پوچھیں۔")
DESC = {
    "index": ("Munshi answers questions about your shop's books by voice or text, in Urdu, Roman Urdu, Punjabi, Pashto or English. Your records stay on the shop computer.",
              "منشی آپ کی دکان کے کھاتوں کے سوالوں کا جواب آواز یا تحریر میں دیتا ہے: اردو، رومن اردو، پنجابی، پشتو یا انگریزی میں۔ ریکارڈ دکان کے کمپیوٹر پر رہتا ہے۔"),
    "download": ("Download Munshi Desktop for the shop computer and Munshi Mobile for your phone, then pair them.",
                 "دکان کے کمپیوٹر کے لیے منشی ڈیسک ٹاپ اور فون کے لیے منشی موبائل ڈاؤن لوڈ کریں، پھر انہیں جوڑیں۔"),
    "help": ("Connect your POS, keep your own tables, set up your team, fix common problems, or write to us.",
             "اپنا POS جوڑیں، اپنے ٹیبل رکھیں، ٹیم بنائیں، عام مسئلے حل کریں، یا ہمیں لکھیں۔"),
    "privacy": ("What Munshi keeps, what it does not, and who can see it.", "منشی کیا رکھتا ہے، کیا نہیں رکھتا، اور کون دیکھ سکتا ہے۔"),
    "terms": ("The short terms for using Munshi.", "منشی کے استعمال کی مختصر شرائط۔"),
}
TITLE = {
    "index": ("Munshi: ask your shop's books in your own language", "منشی: اپنی دکان کے کھاتے اپنی زبان میں پوچھیں"),
    "download": ("Download Munshi", "منشی ڈاؤن لوڈ کریں"),
    "help": ("Help", "مدد"),
    "privacy": ("Privacy", "پرائیویسی"),
    "terms": ("Terms of use", "استعمال کی شرائط"),
}


def page_shell(lang: int, name: str, body: str, script: bool) -> str:
    ur = lang == 1
    prefix = "/ur" if ur else ""
    here = ("/" if name == "index" else f"/{name}")
    mine = (prefix + here) if not (ur and name == "index") else "/ur/"
    other = ("/" if name == "index" else here) if ur else ("/ur/" if name == "index" else f"/ur{here}")
    nav = "".join(f'<a href="{prefix}/{n}"{CUR if n == name else ""}>{e(t[lang])}</a>' for n, t in NAV)
    switch = f'<a class="lang" href="{other}" hreflang="{"en" if ur else "ur"}" lang="{"en" if ur else "ur"}">{"English" if ur else "اردو"}</a>'
    fonts = '<link rel="preload" href="/common/fonts/sourcesans3.woff2" as="font" type="font/woff2" crossorigin>'
    title = TITLE[name][lang] + ("" if name == "index" else (": منشی" if ur else ": Munshi"))
    return f"""<!doctype html>
<html lang="{"ur" if ur else "en"}" dir="{"rtl" if ur else "ltr"}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<meta name="theme-color" content="#f8f8f6" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#0f1012" media="(prefers-color-scheme: dark)">
<title>{e(title)}</title>
<meta name="description" content="{e(DESC[name][lang])}">
<link rel="icon" href="/app/icon.svg" type="image/svg+xml">
<link rel="alternate" hreflang="{"en" if ur else "ur"}" href="{other}">
{fonts}
<link rel="stylesheet" href="/common/tokens.css">
<link rel="stylesheet" href="/common/base.css">
<link rel="stylesheet" href="/site/assets/site.css">
</head>
<body class="pg-{name}">
<a class="skip" href="#main">{e(SKIP[lang])}</a>
<header class="top"><div class="wrap bar">
  <a class="brand" href="{prefix or "/"}{"" if not ur else "/"}"><img src="/app/icon.svg" alt="" width="28" height="28"><b>{"منشی" if ur else "Munshi"}</b></a>
  <nav aria-label="{"مین مینو" if ur else "Main"}">{nav}</nav>
  <div class="actions">{switch}<a class="btn" href="/admin/">{e(LOGIN[lang])}</a></div>
</div></header>
<main id="main">
{body}
</main>
<footer class="foot"><div class="wrap foot-row">
  <span>© Munshi</span>
  <nav aria-label="{"قانونی" if ur else "Legal"}"><a href="{prefix}/help#contact">{e(("Contact", "رابطہ")[lang])}</a><a href="{prefix}/privacy">{e(TITLE["privacy"][lang])}</a><a href="{prefix}/terms">{e(("Terms", "شرائط")[lang])}</a></nav>
</div></footer>
{'<script src="/site/assets/site.js" defer></script>' if script else ""}
</body>
</html>
"""


def steps(items, lang):
    return '<ol class="steps">' + "".join(f"<li><h3>{e(h[lang])}</h3><p>{e(p[lang])}</p></li>" for h, p in items) + "</ol>"


def head(h, lead, lang):
    return f'<header class="page-head wrap"><h1>{e(h[lang])}</h1><p class="lead">{e(lead[lang])}</p></header>'


# ------------------------------------------------------------------ index
def index(lang: int) -> str:
    p = "/ur" if lang else ""
    L = lambda en, ur: (en, ur)[lang]  # noqa: E731
    ask = [("Ali ka hisab?", "ltr"), ("آج کی بکری کتنی ہوئی؟", "rtl"), ("Which medicines expire this month?", "ltr"), ("کون سا مال ختم ہو رہا ہے؟", "rtl")]
    chips = "".join(f'<li dir="{d}"{URLANG if d == "rtl" else ""}>{e(t)}</li>' for t, d in ask)
    return f"""
<section class="hero wrap">
  <div class="hero-text" data-enter>
    <h1>{e(L("Ask your shop's books in your own language.", "اپنی دکان کے کھاتے اپنی زبان میں پوچھیں۔"))}</h1>
    <div>
      <p class="lead">{e(L("Ask who owes you, what sold today, what is running low. Munshi answers in Urdu, Roman Urdu, Punjabi, Pashto or English.",
                           "پوچھیں کس کے ذمے کتنا ہے، آج کیا بکا، کیا ختم ہو رہا ہے۔ منشی اردو، رومن اردو، پنجابی، پشتو یا انگریزی میں جواب دیتا ہے۔"))}</p>
      <p class="fact">{e(L("Your shop's records stay on the shop computer.", "آپ کا ریکارڈ دکان کے کمپیوٹر پر رہتا ہے۔"))}</p>
      <p class="cta"><a class="btn primary" href="{p}/download">{e(L("Download for Windows", "ونڈوز کے لیے ڈاؤن لوڈ کریں"))}</a><a class="link" href="{p}/help">{e(L("Read the help", "مدد پڑھیں"))}</a></p>
    </div>
  </div>
  <div class="shots" data-enter>
    <picture><source srcset="/site/assets/shots/console-dark.png" media="(prefers-color-scheme: dark)"><img class="shot-console" src="/site/assets/shots/console.png" width="1440" height="900" fetchpriority="high" alt="{e(L("The Munshi console on the shop computer, showing today's shop.", "دکان کے کمپیوٹر پر منشی کنسول، جس میں آج کی دکان نظر آ رہی ہے۔"))}"></picture>
    <picture><source srcset="/site/assets/shots/phone-dark.png" media="(prefers-color-scheme: dark)"><img class="shot-phone" src="/site/assets/shots/phone.png" width="390" height="844" alt="{e(L("The Munshi talk screen on a phone.", "فون پر منشی کی بات چیت کی اسکرین۔"))}"></picture>
  </div>
  <p class="shots-note wrap">{e(L("Screens show demo data.", "اسکرینوں پر نمونے کا ڈیٹا ہے۔"))}</p>
</section>

<section class="idea wrap" id="voice">
  <h2>{e(L("Speak the way you speak.", "جیسے بولتے ہیں، ویسے بولیں۔"))}</h2>
  <div>
    <p>{e(L("Mix Urdu and English in one sentence if you like. Munshi answers in the language and script you used, and asks when it is not sure.",
            "ایک ہی جملے میں اردو اور انگریزی ملا لیں۔ منشی اسی زبان اور رسم الخط میں جواب دیتا ہے جو آپ نے استعمال کیا، اور پکا نہ ہو تو پوچھ لیتا ہے۔"))}</p>
    <ul class="asks">{chips}</ul>
  </div>
</section>

<section class="idea wrap" id="data">
  <h2>{e(L("The books stay on your shop computer.", "کھاتے آپ کی دکان کے کمپیوٹر پر رہتے ہیں۔"))}</h2>
  <div>
    <p>{e(L("Munshi Desktop keeps your records in an encrypted database on the shop computer, and Munshi's online service keeps no copy. Phones reach the shop through that computer, so when it is off your phone says so.",
            "منشی ڈیسک ٹاپ آپ کا ریکارڈ دکان کے کمپیوٹر پر ایک خفیہ ڈیٹا بیس میں رکھتا ہے، اور منشی کی آن لائن سروس اس کی کوئی کاپی نہیں رکھتی۔ فون اسی کمپیوٹر کے ذریعے دکان تک پہنچتے ہیں، اس لیے کمپیوٹر بند ہو تو فون صاف بتا دیتا ہے۔"))}</p>
    <ul class="flow" aria-label="{e(L("How the pieces connect", "کون کس سے جڑتا ہے"))}">
      <li>{e(L("Your phone", "آپ کا فون"))}</li>
      <li class="hub"><b>{e(L("Shop computer", "دکان کا کمپیوٹر"))}</b><span>{e(L("Records live here", "ریکارڈ یہاں رہتا ہے"))}</span></li>
      <li>{e(L("Your POS", "آپ کا POS"))}</li>
    </ul>
  </div>
</section>

<section class="idea wrap" id="numbers">
  <h2>{e(L("Numbers are never invented.", "اعداد کبھی گھڑے نہیں جاتے۔"))}</h2>
  <div>
    <p>{e(L("The AI works out what you asked. Code reads your records and writes every figure into the answer, and the rows behind it are one tap away.",
            "AI صرف یہ سمجھتا ہے کہ آپ نے کیا پوچھا۔ آپ کے ریکارڈ سے ہر عدد کوڈ پڑھ کر جواب میں لکھتا ہے، اور جن قطاروں سے عدد بنا وہ ایک ٹیپ پر کھل جاتی ہیں۔"))}</p>
  </div>
</section>

<section class="idea wrap" id="pos">
  <h2>{e(L("Works with the POS you already have.", "جو POS آپ کے پاس ہے، اسی کے ساتھ چلتا ہے۔"))}</h2>
  <div>
    <p>{e(L("Munshi reads NexoPOS today, read-only, and only after you allow each step. Other POS systems go through discovery. No POS? Start with Munshi's own Records, tables you build yourself.",
            "منشی آج NexoPOS صرف پڑھ سکتا ہے، اور ہر قدم پر آپ کی اجازت کے بعد۔ دوسرے POS ڈھونڈنے کے عمل سے جڑتے ہیں۔ POS نہیں ہے؟ منشی کے اپنے ریکارڈ سے شروع کریں، جو ٹیبل آپ خود بناتے ہیں۔"))}</p>
    <p><a class="link" href="{p}/help#pos">{e(L("How to connect a POS", "POS کیسے جوڑیں"))}</a></p>
  </div>
</section>

<section class="idea close wrap">
  <h2>{e(L("Try it on your shop computer.", "اپنی دکان کے کمپیوٹر پر آزما کر دیکھیں۔"))}</h2>
  <div>
    <p>{e(L("Munshi is in testing. Pilot shops get a build from the Munshi team and help shape it.", "منشی ابھی آزمائش میں ہے۔ پائلٹ دکانوں کو منشی ٹیم سے بلڈ ملتی ہے، اور وہ اسے بہتر بنانے میں مدد کرتی ہیں۔"))}</p>
    <p class="cta"><a class="btn primary" href="{p}/download">{e(L("Go to downloads", "ڈاؤن لوڈ کے صفحے پر جائیں"))}</a><a class="link" href="{p}/help#contact">{e(L("Ask us a question", "ہم سے پوچھیں"))}</a></p>
  </div>
</section>"""


# ------------------------------------------------------------------ download
CARDS = [
    ("windows", ("Munshi Desktop", "منشی ڈیسک ٹاپ"), ("Windows. The shop computer. It runs the shop server and keeps the records there.", "ونڈوز۔ دکان کا کمپیوٹر۔ یہ دکان کا سرور چلاتا ہے اور ریکارڈ وہیں رکھتا ہے۔")),
    ("android", ("Munshi Mobile", "منشی موبائل"), ("Android. Your phone. It pairs with the shop computer over the shop's Wi-Fi.", "اینڈرائیڈ۔ آپ کا فون۔ یہ دکان کے وائی فائی پر دکان کے کمپیوٹر سے جڑتا ہے۔")),
]
INSTALL = [
    (("Install Munshi Desktop and create the shop", "منشی ڈیسک ٹاپ لگائیں اور دکان بنائیں"),
     ("Open it. It starts the shop server. Enter the business name, the owner's username and a password. This happens once.", "اسے کھولیں۔ یہ دکان کا سرور شروع کرتا ہے۔ کاروبار کا نام، مالک کا یوزر نیم اور پاس ورڈ لکھیں۔ یہ ایک ہی بار ہوتا ہے۔")),
    (("Write down the recovery key", "ریکوری کی لکھ لیں"),
     ("It is shown once on the home page. Backups open only with it, and Munshi never stores it.", "یہ پہلے صفحے پر ایک ہی بار دکھائی جاتی ہے۔ بیک اپ صرف اسی سے کھلتا ہے، اور منشی اسے کبھی نہیں رکھتا۔")),
    (("Allow Munshi on private networks", "منشی کو پرائیویٹ نیٹ ورک کی اجازت دیں"),
     ("When Windows asks, choose Private networks. Phones cannot connect otherwise.", "جب ونڈوز پوچھے تو پرائیویٹ نیٹ ورک چنیں۔ ورنہ فون نہیں جڑ سکتے۔")),
]
PAIR = [
    (("Add a phone on the desktop", "ڈیسک ٹاپ پر فون شامل کریں"), ("Open Phones, then Add a phone. A QR code appears, with a code you can type by hand.", "فون کھولیں، پھر فون شامل کریں۔ ایک QR کوڈ آتا ہے، اور ہاتھ سے لکھنے کے لیے ایک کوڈ بھی۔")),
    (("Scan it on the phone", "فون پر اسکین کریں"), ("Choose Connect to shop computer, then Scan. Use the same Wi-Fi as the shop computer.", "دکان کے کمپیوٹر سے جوڑیں چنیں، پھر اسکین کریں۔ وہی وائی فائی استعمال کریں جو دکان کے کمپیوٹر کا ہے۔")),
    (("Compare three words", "تین الفاظ ملائیں"), ("The phone and the desktop show the same three words. If they match, press Allow on the desktop.", "فون اور ڈیسک ٹاپ پر ایک جیسے تین الفاظ آتے ہیں۔ اگر ملتے ہوں تو ڈیسک ٹاپ پر اجازت دیں دبائیں۔")),
    (("Sign in on the phone", "فون پر لاگ اِن کریں"), ("Use your usual username. The phone now opens the shop app.", "اپنا معمول کا یوزر نیم استعمال کریں۔ اب فون دکان ایپ کھولتا ہے۔")),
]


def download(lang: int) -> str:
    L = lambda en, ur: (en, ur)[lang]  # noqa: E731
    cards = ""
    for pid, name, role in CARDS:
        cards += f"""
  <article class="card" id="{"android" if pid == "android" else "windows"}">
    <p class="status">{e(L("In testing", "آزمائش میں"))}</p>
    <h2>{e(name[lang])}</h2>
    <p>{e(role[lang])}</p>
    <div class="get" data-file="{pid}"><p class="muted">{e(L("Not published yet. Pilot shops get a build from the Munshi team.", "ابھی جاری نہیں ہوا۔ پائلٹ دکانوں کو منشی ٹیم سے بلڈ ملتی ہے۔"))}</p>
      <p><a class="link" href="{"/ur" if lang else ""}/help#contact">{e(L("Ask for a build", "بلڈ مانگیں"))}</a></p></div>
    <dl class="facts" data-facts="{pid}" hidden>
      <div><dt>{e(L("Version", "ورژن"))}</dt><dd class="num" data-batch="{pid}"></dd></div>
      <div><dt>{e(L("Released", "تاریخ"))}</dt><dd class="num" data-released="{pid}"></dd></div>
      <div><dt>SHA-256</dt><dd class="seal" data-seal="{pid}"></dd></div>
    </dl>
    <div data-notes="{pid}"></div>
  </article>"""
    return f"""
{head(("Download Munshi", "منشی ڈاؤن لوڈ کریں"), ("Install Munshi Desktop on the shop computer first, then add your phone.", "پہلے دکان کے کمپیوٹر پر منشی ڈیسک ٹاپ لگائیں، پھر اپنا فون جوڑیں۔"), lang)}
<section class="wrap" id="releases"><div class="cards" id="downloads" data-file-label="{e(L("Download", "ڈاؤن لوڈ"))}">{cards}
</div></section>
<section class="wrap guide" id="install"><h2>{e(L("Install in three steps", "تین قدم میں لگائیں"))}</h2>{steps(INSTALL, lang)}</section>
<section class="wrap guide" id="pair"><h2>{e(L("Pair a phone", "فون جوڑیں"))}</h2>{steps(PAIR, lang)}
  <p class="note">{e(L("Phones work on the shop's Wi-Fi only for now. Pause or remove a phone any time from the Phones page; a removed phone is locked out at once.",
                       "فی الحال فون صرف دکان کے وائی فائی پر چلتے ہیں۔ فون کے صفحے سے کسی بھی وقت فون روکیں یا ہٹائیں؛ ہٹایا گیا فون فوراً بند ہو جاتا ہے۔"))}</p>
</section>"""


# ------------------------------------------------------------------ help
def help_page(lang: int) -> str:
    L = lambda en, ur: (en, ur)[lang]  # noqa: E731

    def sec(id_, h, ps, extra=""):
        return f'<section class="wrap guide" id="{id_}"><h2>{e(h[lang])}</h2>{extra or steps(ps, lang)}</section>'

    pos = [
        (("Start the connector", "کنیکٹر شروع کریں"), ("A technician starts the POS connector on the computer that holds the POS. It opens a setup screen on that computer only.", "ٹیکنیشن POS والے کمپیوٹر پر POS کنیکٹر شروع کرتا ہے۔ یہ صرف اسی کمپیوٹر پر ترتیب کا صفحہ کھولتا ہے۔")),
        (("Allow the search", "تلاش کی اجازت دیں"), ("The connector looks for the POS database only after you press Allow once.", "کنیکٹر POS کا ڈیٹا بیس صرف تب ڈھونڈتا ہے جب آپ ایک بار اجازت دیں۔")),
        (("Allow each read", "ہر پڑھنے کی اجازت دیں"), ("Every step shows what it will read. Nothing is read without your Allow once, and an approval expires after 60 seconds.", "ہر قدم بتاتا ہے کہ وہ کیا پڑھے گا۔ آپ کی اجازت کے بغیر کچھ نہیں پڑھا جاتا، اور اجازت 60 سیکنڈ میں ختم ہو جاتی ہے۔")),
        (("Ask", "پوچھیں"), ("Balances, sales, stock and expiry now come from your POS, read-only. NexoPOS is read today; other POS systems go through discovery.", "بقایا، فروخت، اسٹاک اور ایکسپائری اب آپ کے POS سے، صرف پڑھ کر، آتے ہیں۔ آج NexoPOS پڑھا جاتا ہے؛ دوسرے POS ڈھونڈنے کے عمل سے۔")),
    ]
    records = [
        (("Make a table", "ٹیبل بنائیں"), ("Open Records, then New table. Build it with Munshi (a few questions), start from a CSV file, or set it up yourself.", "ریکارڈ کھولیں، پھر نیا ٹیبل۔ منشی کے ساتھ بنائیں (چند سوال)، CSV فائل سے شروع کریں، یا خود ترتیب دیں۔")),
        (("Check the proposal", "تجویز دیکھیں"), ("Change names, kinds and options before anything is created.", "کچھ بننے سے پہلے نام، قسمیں اور اختیارات بدلیں۔")),
        (("Add rows", "قطاریں لکھیں"), ("Each kind is checked as you type: text, whole number, number, amount (Rs), date, yes/no, options.", "ہر قسم لکھتے وقت جانچی جاتی ہے: تحریر، پورا عدد، عدد، رقم (روپے)، تاریخ، ہاں/نہیں، اختیارات۔")),
        (("Back it up", "بیک اپ لیں"), ("The owner can download a backup. It opens only with the recovery key. Tables live on the shop computer; Munshi's online service never holds them.", "مالک بیک اپ ڈاؤن لوڈ کر سکتا ہے۔ یہ صرف ریکوری کی سے کھلتا ہے۔ ٹیبل دکان کے کمپیوٹر پر رہتے ہیں؛ منشی کی آن لائن سروس انہیں کبھی نہیں رکھتی۔")),
    ]
    team = [
        (("Invite someone", "کسی کو دعوت دیں"), ("Settings, Team, Invite someone. Give them the one-time code; it works for 7 days.", "ترتیبات، ٹیم، کسی کو دعوت دیں۔ انہیں ایک بار چلنے والا کوڈ دیں؛ یہ 7 دن چلتا ہے۔")),
        (("Pick a role", "کردار چنیں"), ("Owner: everything. Accountant: records and checks entries, designs Records tables. Salesman: records sales and payments. Viewer: looks and asks.", "مالک: سب کچھ۔ اکاؤنٹنٹ: اندراج کرتا اور جانچتا ہے، ریکارڈ کے ٹیبل بناتا ہے۔ سیلز مین: فروخت اور ادائیگیاں لکھتا ہے۔ صرف دیکھنے والا: دیکھتا اور پوچھتا ہے۔")),
        (("Set the approval limit", "منظوری کی حد رکھیں"), ("Entries above it, recorded by anyone but the owner, wait for the owner to approve.", "مالک کے سوا کوئی اس سے زیادہ کا اندراج کرے تو وہ مالک کی منظوری کا انتظار کرتا ہے۔")),
        (("Set an owner PIN", "مالک کا PIN رکھیں"), ("It is asked before changing a credit limit or deleting data. The server checks every permission; hiding a button is never the only protection.", "ادھار کی حد بدلنے یا ڈیٹا مٹانے سے پہلے پوچھا جاتا ہے۔ ہر اجازت سرور جانچتا ہے؛ صرف بٹن چھپانا کبھی واحد حفاظت نہیں ہوتی۔")),
    ]
    fixes = [
        (("The phone says it cannot reach the shop computer", "فون کہتا ہے دکان کا کمپیوٹر نہیں مل رہا"), ("Check that both are on the same Wi-Fi, that the shop computer is on, and that Munshi is allowed on private networks.", "دیکھیں کہ دونوں ایک ہی وائی فائی پر ہوں، دکان کا کمپیوٹر چالو ہو، اور منشی کو پرائیویٹ نیٹ ورک کی اجازت ہو۔")),
        (("POS figures say the shop computer is offline", "POS کے اعداد کہتے ہیں دکان کا کمپیوٹر آف لائن ہے"), ("In the Desktop setup the POS connector is not linked yet. Entries, payments and Records still work.", "ڈیسک ٹاپ والی ترتیب میں POS کنیکٹر ابھی جڑا نہیں۔ اندراج، ادائیگیاں اور ریکارڈ پھر بھی چلتے ہیں۔")),
        (("The microphone does not work", "مائیکروفون کام نہیں کرتا"), ("Allow the microphone when asked, or type instead. Every screen works without voice.", "پوچھے جانے پر مائیکروفون کی اجازت دیں، یا لکھ دیں۔ ہر صفحہ آواز کے بغیر بھی چلتا ہے۔")),
    ]
    form = f"""<form id="support" class="form" data-lang="{"ur" if lang else "en"}" data-sending="{e(L("Sending…", "بھیج رہے ہیں…"))}" data-thanks="{e(L("Thank you. We have your message. Your reference is {ref}.", "شکریہ۔ ہمیں آپ کا پیغام مل گیا۔ آپ کا حوالہ نمبر {ref} ہے۔"))}" data-error="{e(L("That did not send. Please check the form and try again.", "پیغام نہیں جا سکا۔ براہِ کرم فارم دیکھ کر دوبارہ کوشش کریں۔"))}">
  <label for="s-name">{e(L("Your name", "آپ کا نام"))}</label><input id="s-name" name="name" required maxlength="80" autocomplete="name">
  <label for="s-contact">{e(L("Email or phone number", "ای میل یا فون نمبر"))}</label><input id="s-contact" name="contact" required maxlength="120" autocomplete="email" dir="ltr">
  <label for="s-topic">{e(L("What is it about?", "کس بارے میں؟"))}</label><select id="s-topic" name="topic"><option value="question">{e(L("A question", "ایک سوال"))}</option><option value="problem">{e(L("Something is not working", "کچھ کام نہیں کر رہا"))}</option><option value="billing">{e(L("Billing", "بلنگ"))}</option><option value="other">{e(L("Joining the pilot, or something else", "پائلٹ میں شامل ہونا، یا کچھ اور"))}</option></select>
  <label for="s-message">{e(L("How can we help?", "ہم کیا مدد کر سکتے ہیں؟"))}</label><textarea id="s-message" name="message" required minlength="10" maxlength="2000" rows="6"></textarea>
  <div class="hp" aria-hidden="true"><label for="s-website">Website</label><input id="s-website" name="website" tabindex="-1" autocomplete="off"></div>
  <button class="btn primary" type="submit">{e(L("Send", "بھیجیں"))}</button>
  <p class="hint">{e(L("We use what you send only to answer you.", "آپ جو لکھتے ہیں وہ صرف آپ کو جواب دینے کے لیے استعمال ہوتا ہے۔"))}</p><p id="result" role="status"></p>
</form>"""
    p = "/ur" if lang else ""
    toc = "".join(f'<a href="#{i}">{e(t[lang])}</a>' for i, t in (("pos", ("Connect your POS", "POS جوڑیں")), ("records", ("Your own tables", "اپنے ٹیبل")), ("team", ("Team and approvals", "ٹیم اور منظوری")), ("trouble", ("Problems", "مسائل")), ("contact", ("Write to us", "ہمیں لکھیں"))))
    return f"""
{head(("Help", "مدد"), ("Installing and pairing a phone are on the download page. The rest is here.", "انسٹال کرنا اور فون جوڑنا ڈاؤن لوڈ کے صفحے پر ہے۔ باقی سب یہاں ہے۔"), lang)}
<div class="wrap"><nav class="toc" aria-label="{e(L("On this page", "اس صفحے پر"))}">{toc}<a href="{p}/download#install">{e(L("Install", "انسٹال"))}</a><a href="{p}/download#pair">{e(L("Pair a phone", "فون جوڑیں"))}</a></nav></div>
{sec("pos", ("Connect your POS", "اپنا POS جوڑیں"), pos)}
{sec("records", ("Keep your own tables", "اپنے ٹیبل رکھیں"), records)}
{sec("team", ("Team, roles and approvals", "ٹیم، کردار اور منظوری"), team)}
{sec("trouble", ("When something does not work", "جب کچھ کام نہ کرے"), fixes)}
<section class="wrap guide" id="contact"><h2>{e(L("Write to us", "ہمیں لکھیں"))}</h2><p class="lead">{e(L("A question, a problem, or you want to join the pilot. We reply on the contact you give.", "کوئی سوال، کوئی مسئلہ، یا پائلٹ میں شامل ہونا چاہتے ہیں: ہم آپ کے دیے ہوئے رابطے پر جواب دیں گے۔"))}</p>{form}</section>"""


# ------------------------------------------------------------------ legal
PRIVACY = [
    (("What we keep", "ہم کیا رکھتے ہیں"), ("Your account (name, username, a hashed password), the shops and team you set up, and a record of each question you ask Munshi: the text with phone numbers and ID numbers masked, the answer, timing and cost. Raw text is kept only if the service is set to keep it, and then only encrypted.",
                                          "آپ کا اکاؤنٹ (نام، یوزر نیم، محفوظ طریقے سے بدلا ہوا پاس ورڈ)، آپ کی بنائی ہوئی دکانیں اور ٹیم، اور منشی سے پوچھے ہر سوال کا ریکارڈ: فون اور شناختی کارڈ نمبر چھپا کر متن، جواب، وقت اور لاگت۔ اصل متن صرف تب رکھا جاتا ہے جب سروس اسے رکھنے کے لیے ترتیب دی گئی ہو، اور تب بھی صرف خفیہ کر کے۔")),
    (("What we do not keep", "ہم کیا نہیں رکھتے"), ("Your shop's own records (sales, customers, stock, ledgers). Those live on your shop computer. Voice recordings are not stored.",
                                                  "آپ کی دکان کے اپنے ریکارڈ (بکری، گاہک، اسٹاک، کھاتے)۔ وہ آپ کی دکان کے کمپیوٹر پر رہتے ہیں۔ آواز کی ریکارڈنگ محفوظ نہیں کی جاتی۔")),
    (("Who can see it", "کون دیکھ سکتا ہے"), ("Munshi staff and developers sign in separately. Developers see numbers by default. Reading the original text needs an administrator, a written reason, and leaves a record that cannot be changed.",
                                              "منشی کا عملہ اور ڈیولپرز الگ الگ لاگ اِن کرتے ہیں۔ ڈیولپرز عام طور پر صرف اعداد دیکھتے ہیں۔ اصل متن پڑھنے کے لیے ایڈمنسٹریٹر اور تحریری وجہ ضروری ہے، اور اس کا ایسا ریکارڈ بنتا ہے جو بدلا نہیں جا سکتا۔")),
    (("Your choices", "آپ کے اختیارات"), ("You can export or delete your shop's records on your computer, ask us to delete your account, and turn Munshi's access to your database on or off at any time.",
                                         "آپ اپنے کمپیوٹر پر دکان کا ریکارڈ ایکسپورٹ یا حذف کر سکتے ہیں، ہم سے اپنا اکاؤنٹ حذف کروا سکتے ہیں، اور منشی کی ڈیٹا بیس تک رسائی جب چاہیں آن یا آف کر سکتے ہیں۔")),
]
TERMS = [
    (("Using Munshi", "منشی کا استعمال"), ("Munshi helps you read and record your shop's business. You are responsible for the records you keep and for who you give access to.", "منشی آپ کو اپنے کاروبار کا ریکارڈ پڑھنے اور لکھنے میں مدد دیتا ہے۔ آپ اپنے ریکارڈ اور اس تک رسائی کے ذمہ دار ہیں۔")),
    (("Accuracy", "درستی"), ("Munshi uses artificial intelligence to understand speech and questions. Figures come from your database, and it asks you to confirm before it records anything, but check important amounts.", "منشی تقریر اور سوال سمجھنے کے لیے مصنوعی ذہانت استعمال کرتا ہے۔ اعداد آپ کے ڈیٹا بیس سے آتے ہیں، اور کچھ لکھنے سے پہلے یہ تصدیق مانگتا ہے، لیکن اہم رقوم آپ خود بھی دیکھ لیں۔")),
    (("Availability", "دستیابی"), ("Phones need the shop computer to be on and on the same Wi-Fi.", "فون کے لیے دکان کا کمپیوٹر چالو اور اسی وائی فائی پر ہونا ضروری ہے۔")),
]


def legal(name: str, items, draft, lang: int) -> str:
    p = "/ur" if lang else ""
    rows = "".join(f"<section><h2>{e(h[lang])}</h2><p>{e(t[lang])}</p></section>" for h, t in items)
    link = f'<a href="{p}/help#contact">{e(("support form", "مدد کا فارم")[lang])}</a>'
    contact = f'<section><h2>{e(("Contact", "رابطہ")[lang])}</h2><p>' + (f"Use the {link} on this site." if not lang else f"{link} اس سائٹ پر استعمال کریں۔") + "</p></section>"
    return f'{head(TITLE[name], draft, lang)}<div class="wrap prose">{rows}{contact}</div>'


def build(lang: int, name: str) -> str:
    if name == "index":
        body, script = index(lang), False
    elif name == "download":
        body, script = download(lang), True
    elif name == "help":
        body, script = help_page(lang), True
    elif name == "privacy":
        body, script = legal("privacy", PRIVACY, ("Draft. Plain language, not legal advice. The final policy will replace it.", "مسودہ۔ سادہ زبان میں، قانونی مشورہ نہیں۔ حتمی پالیسی اس کی جگہ لے گی۔"), lang), False
    else:
        body, script = legal("terms", TERMS, ("Draft. Short, not legal advice. The final terms will replace it.", "مسودہ۔ مختصر، قانونی مشورہ نہیں۔ حتمی شرائط اس کی جگہ لیں گی۔"), lang), False
    return page_shell(lang, name, body, script)


def main() -> None:
    for lang, folder in ((0, "en"), (1, "ur")):
        (OUT / folder).mkdir(parents=True, exist_ok=True)
        for stale in (OUT / folder).glob("*.html"):
            stale.unlink()
        for name in PAGES:
            (OUT / folder / f"{name}.html").write_text(build(lang, name), encoding="utf-8")
    print(f"Wrote {len(PAGES) * 2} pages to {OUT}")


if __name__ == "__main__":
    main()

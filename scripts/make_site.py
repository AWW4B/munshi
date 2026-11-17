"""Generates the public website's pages (English and Urdu) into cloud/munshi_cloud/static/site/.

    python scripts/make_site.py

The pages are plain HTML with no inline script or style (the service's Content-Security-Policy forbids both), so they work with
JavaScript off, except the support form and the download list, which need it. Edit the TEXT table below, run this, commit the output.
The Urdu text is a first draft that a native speaker has not reviewed.
"""

from __future__ import annotations

import html
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "cloud" / "munshi_cloud" / "static" / "site"

TEXT = {
    "en": {
        "dir": "ltr", "lang": "en", "prefix": "", "other": "/ur", "other_label": "اردو",
        "nav": [("features", "Features"), ("downloads", "Downloads"), ("support", "Support")],
        "signin": "Sign in", "tagline": "Your shop's munshi, in your pocket.",
        "home_title": "Munshi: ask your shop's books, in your language",
        "hero_h": "Ask your shop's books. In Urdu, English, Punjabi or Pashto.",
        "hero_p": "Munshi reads your shop's own records and answers by voice or text: who owes you, what sold today, what is running low. It records sales and payments you dictate, and it can remind customers on WhatsApp.",
        "cta_download": "Download", "cta_support": "Talk to us",
        "home_cards": [
            ("Speak the way you speak", "Say it in Urdu, Roman Urdu, Punjabi, Pashto or English, even mixed. Munshi answers in the language you used and asks when it is not sure."),
            ("Your data stays yours", "Your shop's records live on your shop computer, encrypted, in a database you own. Munshi does not keep a copy and you can export or delete everything."),
            ("Works with what you have", "Connect the POS you already use, or start fresh with Munshi's own records and make your own tables for anything you want to track."),
        ],
        "how_h": "How it works", "how": [("Install on the shop computer", "It keeps your records and stays connected, so the phones and WhatsApp can ask it."), ("Pair your phone", "Scan a code on the computer and approve the phone. Only phones you approve can ask."), ("Ask", "Hold the button and talk. Munshi shows the answer and says it back.")],
        "features_title": "Features: Munshi",
        "features_h": "What Munshi does",
        "features": [
            ("Answers from your own records", "Balances, sales, stock, expiring items, supplier dues. Figures come from your database, never from a guess."),
            ("Voice first", "Talk to it like a person. It understands mixed languages and shop words, and confirms before it acts when it is unsure."),
            ("Record by speaking", "Dictate a sale or payment. Munshi reads it back and saves it only after you confirm. Undo for a few minutes."),
            ("WhatsApp", "Customers can be reminded about dues on WhatsApp, and you can ask Munshi questions there by voice note."),
            ("Phones paired to your computer", "Each phone is tied to your shop computer with a key that never leaves the phone. Lose a phone, remove just that phone."),
            ("Your own tables", "Create tables for deliveries, rent, temperatures, anything, with the right kinds of columns. Export or back up whenever you like."),
            ("You decide what Munshi can read", "Munshi asks before reading your database. Approve each question, or allow a time-limited, read-only permission and cancel it with one tap."),
            ("Private by design", "Phone numbers and ID numbers are masked in our logs. Staff see numbers, not your customers, unless you ask for help."),
        ],
        "downloads_title": "Downloads: Munshi", "downloads_h": "Download Munshi",
        "downloads_p": "Install Munshi on the shop computer first, then pair your phone.",
        "dl_name": "App", "dl_version": "Version", "dl_file": "Download", "dl_check": "Checksum (SHA-256)",
        "dl_soon": "Coming soon", "dl_none": "The first release has not been published yet.", "dl_windows": "Munshi for Windows (shop computer)", "dl_android": "Munshi for Android (phone)",
        "dl_note": "Check the checksum before you install: it proves the file is the one we published.",
        "support_title": "Support: Munshi", "support_h": "Talk to us",
        "support_p": "Questions, a problem, or a billing question: write to us and we will reply on the contact you give.",
        "f_name": "Your name", "f_contact": "Email or phone number", "f_topic": "What is it about?", "f_message": "How can we help?",
        "topics": [("question", "A question"), ("problem", "Something is not working"), ("billing", "Billing"), ("other", "Something else")],
        "f_send": "Send", "f_sending": "Sending…", "f_thanks": "Thank you. We have your message. Your reference is {ref}.", "f_error": "That did not go through. Please check the form and try again.",
        "f_privacy": "We use what you send only to answer you.",
        "privacy_title": "Privacy: Munshi", "privacy_h": "Privacy",
        "privacy_draft": "This is a plain-language draft, not legal advice. Replace it with your final policy before you publish.",
        "privacy": [
            ("What we keep", "Your account (name, username, a hashed password), the shops and team you set up, and a record of each question you ask Munshi: the text with phone numbers and ID numbers masked, the answer, timing and cost. Raw text is kept only if the service is set to keep it, and then only encrypted."),
            ("What we do not keep", "Your shop's own records (sales, customers, stock, ledgers). Those live on your shop computer. Voice recordings are not stored."),
            ("Who can see it", "Munshi staff and developers sign in separately. Developers see numbers by default. Reading the original text needs an administrator, a written reason, and leaves a record that cannot be changed."),
            ("Your choices", "You can export or delete your shop's records on your computer, ask us to delete your account, and turn Munshi's access to your database on or off at any time."),
            ("Contact", "Use the support form on this site."),
        ],
        "terms_title": "Terms: Munshi", "terms_h": "Terms of use",
        "terms_draft": "A short draft, not legal advice. Replace it with your final terms before you publish.",
        "terms": [("Using Munshi", "Munshi helps you read and record your shop's business. You are responsible for the records you keep and for who you give access to."), ("Accuracy", "Munshi uses artificial intelligence to understand speech and write answers. It shows figures from your database and asks you to confirm before it records anything, but you should check important amounts."), ("Availability", "Remote questions need your shop computer to be on and connected to the internet."), ("Contact", "Use the support form on this site.")],
        "team_title": "Sign in: Munshi", "team_h": "Sign in",
        "team": [("Shop owners and staff", "Open the Munshi app to ask questions and manage your shop.", "/app/", "Open the app"), ("Munshi staff", "Customers, shop computers, usage and support requests.", "/admin/", "Staff console"), ("Developers", "Monitoring and diagnostics. Developer accounts only.", "/dev/", "Developer portal")],
        "footer": "Munshi", "privacy_link": "Privacy", "terms_link": "Terms", "team_link": "Team sign-in",
    },
    "ur": {
        "dir": "rtl", "lang": "ur", "prefix": "/ur", "other": "", "other_label": "English",
        "nav": [("features", "خصوصیات"), ("downloads", "ڈاؤن لوڈ"), ("support", "مدد")],
        "signin": "لاگ اِن", "tagline": "آپ کی دکان کا منشی، آپ کی جیب میں۔",
        "home_title": "منشی: اپنی زبان میں دکان کا حساب پوچھیں",
        "hero_h": "اپنی دکان کا حساب پوچھیں۔ اردو، انگریزی، پنجابی یا پشتو میں۔",
        "hero_p": "منشی آپ کی دکان کے اپنے ریکارڈ پڑھ کر آواز یا تحریر میں جواب دیتا ہے: کس کے ذمے کتنا ہے، آج کیا بکا، کیا ختم ہو رہا ہے۔ آپ جو بکری اور ادائیگی بولیں وہ لکھ لیتا ہے، اور گاہکوں کو واٹس ایپ پر یاد دہانی بھی بھیج سکتا ہے۔",
        "cta_download": "ڈاؤن لوڈ", "cta_support": "ہم سے بات کریں",
        "home_cards": [
            ("جیسے بولتے ہیں ویسے بولیں", "اردو، رومن اردو، پنجابی، پشتو یا انگریزی میں، چاہے ملا کر بولیں۔ منشی اسی زبان میں جواب دیتا ہے اور یقین نہ ہو تو پوچھ لیتا ہے۔"),
            ("آپ کا ڈیٹا آپ کا ہے", "دکان کا ریکارڈ آپ کے اپنے کمپیوٹر پر، خفیہ کیا ہوا، آپ کی ملکیت والے ڈیٹا بیس میں رہتا ہے۔ منشی اس کی کاپی نہیں رکھتا، اور آپ سب کچھ نکال یا مٹا سکتے ہیں۔"),
            ("جو آپ کے پاس ہے اسی کے ساتھ", "اپنا موجودہ پی او ایس جوڑیں، یا منشی کے اپنے ریکارڈ سے شروع کریں اور جو چیز بھی لکھنی ہو اس کے لیے اپنے ٹیبل بنائیں۔"),
        ],
        "how_h": "کیسے کام کرتا ہے", "how": [("دکان کے کمپیوٹر پر لگائیں", "یہ آپ کا ریکارڈ رکھتا ہے اور جڑا رہتا ہے تاکہ فون اور واٹس ایپ اس سے پوچھ سکیں۔"), ("اپنا فون جوڑیں", "کمپیوٹر پر دکھائے گئے کوڈ کو اسکین کریں اور فون کی منظوری دیں۔ صرف منظور شدہ فون پوچھ سکتے ہیں۔"), ("پوچھیں", "بٹن دبا کر بولیں۔ منشی جواب دکھاتا اور بول کر سناتا ہے۔")],
        "features_title": "خصوصیات: منشی", "features_h": "منشی کیا کرتا ہے",
        "features": [
            ("آپ کے اپنے ریکارڈ سے جواب", "بقایا، بکری، اسٹاک، میعاد ختم ہونے والی چیزیں، سپلائر کے واجبات۔ اعداد آپ کے ڈیٹا بیس سے آتے ہیں، اندازے سے نہیں۔"),
            ("آواز سب سے پہلے", "اس سے انسان کی طرح بات کریں۔ یہ ملی جلی زبانیں اور دکان کے الفاظ سمجھتا ہے، اور یقین نہ ہو تو عمل سے پہلے تصدیق کرتا ہے۔"),
            ("بول کر لکھوائیں", "بکری یا ادائیگی بولیں۔ منشی دہرا کر سناتا ہے اور آپ کی تصدیق کے بعد ہی محفوظ کرتا ہے۔ چند منٹ تک واپس بھی لے سکتے ہیں۔"),
            ("واٹس ایپ", "گاہکوں کو واجبات کی یاد دہانی واٹس ایپ پر جا سکتی ہے، اور آپ وہاں وائس نوٹ سے منشی سے سوال بھی کر سکتے ہیں۔"),
            ("فون آپ کے کمپیوٹر سے جڑے", "ہر فون ایک چابی سے آپ کے کمپیوٹر سے بندھا ہے جو فون سے باہر نہیں جاتی۔ فون کھو جائے تو صرف وہی فون ہٹائیں۔"),
            ("اپنے ٹیبل", "ڈیلیوری، کرایہ، درجۂ حرارت، کچھ بھی لکھنے کے لیے مناسب قسم کے کالموں کے ساتھ ٹیبل بنائیں۔ جب چاہیں ایکسپورٹ یا بیک اپ لیں۔"),
            ("منشی کیا پڑھے، آپ طے کریں", "منشی آپ کا ڈیٹا بیس پڑھنے سے پہلے اجازت مانگتا ہے۔ ہر سوال منظور کریں، یا وقت کی حد والی صرف پڑھنے کی اجازت دیں اور ایک کلک سے ختم کر دیں۔"),
            ("پرائیویسی پہلے", "ہمارے لاگ میں فون نمبر اور شناختی کارڈ نمبر چھپا دیے جاتے ہیں۔ عملہ اعداد دیکھتا ہے، آپ کے گاہک نہیں، جب تک آپ مدد نہ مانگیں۔"),
        ],
        "downloads_title": "ڈاؤن لوڈ: منشی", "downloads_h": "منشی ڈاؤن لوڈ کریں",
        "downloads_p": "پہلے دکان کے کمپیوٹر پر منشی لگائیں، پھر اپنا فون جوڑیں۔",
        "dl_name": "ایپ", "dl_version": "ورژن", "dl_file": "ڈاؤن لوڈ", "dl_check": "چیک سم (SHA-256)",
        "dl_soon": "جلد آ رہا ہے", "dl_none": "پہلا ورژن ابھی جاری نہیں ہوا۔", "dl_windows": "ونڈوز کے لیے منشی (دکان کا کمپیوٹر)", "dl_android": "اینڈرائیڈ کے لیے منشی (فون)",
        "dl_note": "لگانے سے پہلے چیک سم دیکھ لیں: اس سے ثابت ہوتا ہے کہ فائل وہی ہے جو ہم نے جاری کی۔",
        "support_title": "مدد: منشی", "support_h": "ہم سے بات کریں",
        "support_p": "سوال، کوئی مسئلہ، یا بلنگ کا سوال: ہمیں لکھیں، ہم آپ کے دیے ہوئے رابطے پر جواب دیں گے۔",
        "f_name": "آپ کا نام", "f_contact": "ای میل یا فون نمبر", "f_topic": "کس بارے میں؟", "f_message": "ہم کیا مدد کر سکتے ہیں؟",
        "topics": [("question", "ایک سوال"), ("problem", "کچھ کام نہیں کر رہا"), ("billing", "بلنگ"), ("other", "کچھ اور")],
        "f_send": "بھیجیں", "f_sending": "بھیج رہے ہیں…", "f_thanks": "شکریہ۔ ہمیں آپ کا پیغام مل گیا۔ آپ کا حوالہ نمبر {ref} ہے۔", "f_error": "پیغام نہیں جا سکا۔ براہِ کرم فارم دیکھ کر دوبارہ کوشش کریں۔",
        "f_privacy": "آپ جو لکھتے ہیں وہ صرف آپ کو جواب دینے کے لیے استعمال ہوتا ہے۔",
        "privacy_title": "پرائیویسی: منشی", "privacy_h": "پرائیویسی",
        "privacy_draft": "یہ سادہ زبان میں ایک ابتدائی مسودہ ہے، قانونی مشورہ نہیں۔ شائع کرنے سے پہلے اسے اپنی حتمی پالیسی سے بدل دیں۔",
        "privacy": [
            ("ہم کیا رکھتے ہیں", "آپ کا اکاؤنٹ (نام، یوزر نیم، محفوظ کیا ہوا پاس ورڈ)، آپ کی بنائی ہوئی دکانیں اور ٹیم، اور منشی سے پوچھے ہر سوال کا ریکارڈ: فون اور شناختی کارڈ نمبر چھپا کر متن، جواب، وقت اور لاگت۔ اصل متن صرف تب رکھا جاتا ہے جب سروس اسے رکھنے کے لیے ترتیب دی گئی ہو، اور تب بھی صرف خفیہ کر کے۔"),
            ("ہم کیا نہیں رکھتے", "آپ کی دکان کے اپنے ریکارڈ (بکری، گاہک، اسٹاک، کھاتے)۔ وہ آپ کے دکان کے کمپیوٹر پر رہتے ہیں۔ آواز کی ریکارڈنگ محفوظ نہیں کی جاتی۔"),
            ("کون دیکھ سکتا ہے", "منشی کا عملہ اور ڈیولپرز الگ الگ لاگ اِن کرتے ہیں۔ ڈیولپرز عام طور پر صرف اعداد دیکھتے ہیں۔ اصل متن پڑھنے کے لیے ایڈمنسٹریٹر، تحریری وجہ ضروری ہے اور اس کا ایسا ریکارڈ بنتا ہے جو بدلا نہیں جا سکتا۔"),
            ("آپ کے اختیارات", "آپ اپنے کمپیوٹر پر دکان کا ریکارڈ ایکسپورٹ یا حذف کر سکتے ہیں، ہم سے اپنا اکاؤنٹ حذف کروا سکتے ہیں، اور منشی کی ڈیٹا بیس تک رسائی جب چاہیں آن یا آف کر سکتے ہیں۔"),
            ("رابطہ", "اس سائٹ پر مدد کا فارم استعمال کریں۔"),
        ],
        "terms_title": "شرائط: منشی", "terms_h": "استعمال کی شرائط",
        "terms_draft": "ایک مختصر مسودہ، قانونی مشورہ نہیں۔ شائع کرنے سے پہلے اسے اپنی حتمی شرائط سے بدل دیں۔",
        "terms": [("منشی کا استعمال", "منشی آپ کو اپنے کاروبار کا ریکارڈ پڑھنے اور لکھنے میں مدد دیتا ہے۔ آپ اپنے ریکارڈ اور اس تک رسائی کے ذمہ دار ہیں۔"), ("درستی", "منشی تقریر سمجھنے اور جواب لکھنے کے لیے مصنوعی ذہانت استعمال کرتا ہے۔ یہ آپ کے ڈیٹا بیس کے اعداد دکھاتا ہے اور کچھ لکھنے سے پہلے تصدیق مانگتا ہے، لیکن اہم رقوم آپ خود بھی دیکھ لیں۔"), ("دستیابی", "دور سے سوال کے لیے آپ کے دکان کے کمپیوٹر کا چالو اور انٹرنیٹ سے جڑا ہونا ضروری ہے۔"), ("رابطہ", "اس سائٹ پر مدد کا فارم استعمال کریں۔")],
        "team_title": "لاگ اِن: منشی", "team_h": "لاگ اِن",
        "team": [("دکان کے مالک اور عملہ", "منشی ایپ کھولیں، سوال پوچھیں اور اپنی دکان سنبھالیں۔", "/app/", "ایپ کھولیں"), ("منشی کا عملہ", "گاہک، دکان کے کمپیوٹر، استعمال اور مدد کی درخواستیں۔", "/admin/", "اسٹاف کنسول"), ("ڈیولپرز", "نگرانی اور تشخیص۔ صرف ڈیولپر اکاؤنٹس۔", "/dev/", "ڈیولپر پورٹل")],
        "footer": "منشی", "privacy_link": "پرائیویسی", "terms_link": "شرائط", "team_link": "ٹیم لاگ اِن",
    },
}
PAGES = ["index", "features", "downloads", "support", "privacy", "terms", "team"]
e = html.escape


def url(t: dict, page: str) -> str:
    base = t["prefix"]
    if page == "index":
        return (base + "/") if base else "/"
    return f"{base}/{page}"


def shell(t: dict, page: str, title: str, body: str, extra_script: bool = False) -> str:
    other = t["other"] + ("/" if page == "index" else f"/{page}")
    current = ' aria-current="page"'
    nav = "".join(f'<a href="{url(t, p)}"{current if p == page else ""}>{e(label)}</a>' for p, label in t["nav"])
    return f"""<!doctype html>
<html lang="{t['lang']}" dir="{t['dir']}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#fbfaf6" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#141412" media="(prefers-color-scheme: dark)">
<title>{e(title)}</title>
<meta name="description" content="{e(t['tagline'])}">
<link rel="icon" href="/app/icon.svg" type="image/svg+xml">
<link rel="stylesheet" href="/common/tokens.css">
<link rel="stylesheet" href="/common/base.css">
<link rel="stylesheet" href="/site/assets/site.css">
</head>
<body>
<a class="skip" href="#main">{'Skip to content' if t['lang'] == 'en' else 'مواد پر جائیں'}</a>
<header class="top"><div class="wrap bar">
  <a class="brand" href="{url(t, 'index')}"><img src="/app/icon.svg" alt="" width="28" height="28"><span>{e(t['footer'])}</span></a>
  <nav aria-label="Main">{nav}</nav>
  <div class="actions"><a class="lang" href="{other}" hreflang="{'ur' if t['lang'] == 'en' else 'en'}">{e(t['other_label'])}</a><a class="btn" href="{url(t, 'team')}">{e(t['signin'])}</a></div>
</div></header>
<main id="main">
{body}
</main>
<footer class="foot"><div class="wrap">
  <span>© {e(t['footer'])}</span>
  <nav aria-label="Footer"><a href="{url(t, 'privacy')}">{e(t['privacy_link'])}</a><a href="{url(t, 'terms')}">{e(t['terms_link'])}</a><a href="{url(t, 'support')}">{e(t['nav'][2][1])}</a><a href="{url(t, 'team')}">{e(t['team_link'])}</a></nav>
</div></footer>
{'<script src="/site/assets/site.js"></script>' if extra_script else ''}
</body>
</html>
"""


def build(lang: str) -> dict[str, str]:
    t = TEXT[lang]
    pages: dict[str, str] = {}
    cards = "".join(f'<article class="card"><h3>{e(h)}</h3><p>{e(p)}</p></article>' for h, p in t["home_cards"])
    steps = "".join(f'<li><h3>{e(h)}</h3><p>{e(p)}</p></li>' for h, p in t["how"])
    pages["index"] = shell(t, "index", t["home_title"], f"""<section class="hero"><div class="wrap">
  <h1>{e(t['hero_h'])}</h1><p class="lead">{e(t['hero_p'])}</p>
  <p class="cta"><a class="btn primary" href="{url(t, 'downloads')}">{e(t['cta_download'])}</a><a class="btn" href="{url(t, 'support')}">{e(t['cta_support'])}</a></p>
</div></section>
<section><div class="wrap cards">{cards}</div></section>
<section class="alt"><div class="wrap"><h2>{e(t['how_h'])}</h2><ol class="steps">{steps}</ol></div></section>""")
    feats = "".join(f'<article class="card"><h3>{e(h)}</h3><p>{e(p)}</p></article>' for h, p in t["features"])
    pages["features"] = shell(t, "features", t["features_title"], f'<section><div class="wrap"><h1>{e(t["features_h"])}</h1><div class="cards">{feats}</div></div></section>')
    pages["downloads"] = shell(t, "downloads", t["downloads_title"], f"""<section><div class="wrap"><h1>{e(t['downloads_h'])}</h1><p class="lead">{e(t['downloads_p'])}</p>
<div id="downloads" data-soon="{e(t['dl_soon'])}" data-none="{e(t['dl_none'])}" data-name="{e(t['dl_name'])}" data-version="{e(t['dl_version'])}" data-file="{e(t['dl_file'])}" data-check="{e(t['dl_check'])}"
     data-windows="{e(t['dl_windows'])}" data-android="{e(t['dl_android'])}"><p>{e(t['dl_none'])}</p></div>
<p class="hint">{e(t['dl_note'])}</p></div></section>""", extra_script=True)
    topics = "".join(f'<option value="{v}">{e(l)}</option>' for v, l in t["topics"])
    pages["support"] = shell(t, "support", t["support_title"], f"""<section><div class="wrap narrow"><h1>{e(t['support_h'])}</h1><p class="lead">{e(t['support_p'])}</p>
<form id="support" novalidate data-lang="{t['lang']}" data-thanks="{e(t['f_thanks'])}" data-error="{e(t['f_error'])}" data-sending="{e(t['f_sending'])}">
  <label for="name">{e(t['f_name'])}</label><input id="name" name="name" type="text" maxlength="80" autocomplete="name" required>
  <label for="contact">{e(t['f_contact'])}</label><input id="contact" name="contact" type="text" maxlength="120" autocomplete="email" required>
  <label for="topic">{e(t['f_topic'])}</label><select id="topic" name="topic">{topics}</select>
  <label for="message">{e(t['f_message'])}</label><textarea id="message" name="message" rows="6" maxlength="2000" required></textarea>
  <div class="hp" aria-hidden="true"><label for="website">Website</label><input id="website" name="website" type="text" tabindex="-1" autocomplete="off"></div>
  <p class="hint">{e(t['f_privacy'])}</p>
  <button class="btn primary" type="submit">{e(t['f_send'])}</button>
  <p id="result" role="status" aria-live="polite"></p>
</form></div></section>""", extra_script=True)
    for key in ("privacy", "terms"):
        secs = "".join(f"<h2>{e(h)}</h2><p>{e(p)}</p>" for h, p in t[key])
        pages[key] = shell(t, key, t[f"{key}_title"], f'<section><div class="wrap narrow"><h1>{e(t[f"{key}_h"])}</h1><p class="note">{e(t[f"{key}_draft"])}</p>{secs}</div></section>')
    people = "".join(f'<article class="card"><h3>{e(h)}</h3><p>{e(p)}</p><p><a class="btn" href="{href}">{e(label)}</a></p></article>' for h, p, href, label in t["team"])
    pages["team"] = shell(t, "team", t["team_title"], f'<section><div class="wrap"><h1>{e(t["team_h"])}</h1><div class="cards">{people}</div></div></section>')
    return pages


def main() -> None:
    for lang in TEXT:
        folder = OUT / lang
        folder.mkdir(parents=True, exist_ok=True)
        for name, content in build(lang).items():
            (folder / f"{name}.html").write_text(content, encoding="utf-8")
    print("pages written to", OUT)


if __name__ == "__main__":
    main()

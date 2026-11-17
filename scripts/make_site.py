"""Generates the public Munshi platform (English and Urdu) into cloud/munshi_cloud/static/site/.

    python scripts/make_site.py

The platform is the hub of the Munshi ecosystem: the apps, downloads with their checksums, guides, integrations, updates and support.
Every app is presented like a bilingual medicine carton: a colour band, its name in Urdu and English at equal weight, and printed facts
(code, batch = version, release date, seal = SHA-256) that come from releases.json at runtime. Anything not published says so.

Pages are plain HTML with no inline script or style (the service's Content-Security-Policy forbids both). They work with JavaScript off,
except the forms and the release facts, which site.js fills in. Each page is one flat file (docs-install.html is served at /docs-install),
which is what scripts/export_static_site.py and static hosts expect. The Urdu text is a first draft that a native speaker has not reviewed.
"""

from __future__ import annotations

import html
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "cloud" / "munshi_cloud" / "static" / "site"
e = html.escape

# ------------------------------------------------------------------ the apps (facts only; versions come from releases.json)

APPS = [
    {"id": "desktop", "code": "MUN-DSK", "band": "desktop", "platform": "windows", "status": "testing",
     "name": {"en": "Munshi Desktop", "ur": "منشی ڈیسک ٹاپ"}, "runs": {"en": "Windows", "ur": "ونڈوز"},
     "role": {"en": "The shop computer. It runs the shop's server and keeps the records there.", "ur": "دکان کا کمپیوٹر۔ یہ دکان کا سرور چلاتا ہے اور ریکارڈ وہیں رکھتا ہے۔"}},
    {"id": "mobile", "code": "MUN-MOB", "band": "mobile", "platform": "android", "status": "testing",
     "name": {"en": "Munshi Mobile", "ur": "منشی موبائل"}, "runs": {"en": "Android", "ur": "اینڈرائیڈ"},
     "role": {"en": "The owner's phone. It pairs with the shop computer over the shop's Wi-Fi.", "ur": "مالک کا فون۔ یہ دکان کے وائی فائی پر دکان کے کمپیوٹر سے جڑتا ہے۔"}},
    {"id": "connector", "code": "MUN-POS", "band": "connector", "platform": "connector", "status": "preview",
     "name": {"en": "POS connector", "ur": "POS کنیکٹر"}, "runs": {"en": "The computer with the POS", "ur": "POS والا کمپیوٹر"},
     "role": {"en": "Reads the shop's existing POS, read-only, only after the owner allows each step.", "ur": "دکان کا موجودہ POS صرف پڑھتا ہے، اور ہر قدم پر مالک کی اجازت کے بعد۔"}},
    {"id": "shopapp", "code": "MUN-APP", "band": "shopapp", "platform": None, "status": "included",
     "name": {"en": "Shop app", "ur": "دکان ایپ"}, "runs": {"en": "Inside Desktop and Mobile", "ur": "ڈیسک ٹاپ اور موبائل کے اندر"},
     "role": {"en": "Where the owner asks, records sales and payments, and reads the khata.", "ur": "جہاں مالک سوال پوچھتا ہے، بکری اور ادائیگی لکھتا ہے، اور کھاتہ دیکھتا ہے۔"}},
]

GUIDES = ["docs-install", "docs-pair", "docs-pos", "docs-records", "docs-access", "docs-help"]

TEXT = {
    "en": {
        "dir": "ltr", "lang": "en", "prefix": "", "other": "/ur", "other_label": "اردو", "other_lang": "ur",
        "brand": "Munshi", "brand_other": "منشی", "skip": "Skip to content",
        "nav": [("apps", "Apps"), ("downloads", "Downloads"), ("docs", "Docs"), ("integrations", "Integrations"), ("updates", "Updates"), ("support", "Support")],
        "signin": "Sign in", "tagline": "The Munshi apps: ask your shop's books in your own language. Downloads, guides and updates.",
        "status": {"testing": "In testing", "preview": "Technician preview", "included": "Comes with Desktop", "released": "Released", "unpublished": "Not yet published"},
        "f_code": "Code", "f_batch": "Batch", "f_released": "Released", "f_runs": "Runs on", "f_seal": "Seal (SHA-256)", "not_yet": "Not yet published",
        "demo": "Demo shop figures", "read_more": "Read more",
        # home
        "home_title": "Munshi: ask your shop's books in your own language",
        "home_h": "Ask your shop's books in your own language.",
        "home_lead": "Munshi is a family of apps that work together. Every figure it gives comes from the shop's own records.",
        "home_points": [
            ("Desktop keeps the books", "It runs on the shop computer, and the shop's records stay there."),
            ("Phones pair to it", "Over the shop's Wi-Fi, after the owner compares three words and allows the phone."),
            ("Ask in your language", "Urdu, Roman Urdu, Punjabi, Pashto or English. The AI understands the question; code writes every figure."),
        ],
        "pilot_h": "Join the pilot", "pilot_p": "No installer is published yet. Pilot shops get Munshi first and help shape it.",
        "f_name": "Your name", "f_contact": "Email or phone number", "f_shop": "Your shop, and the POS you use (if any)",
        "f_pilot_send": "Ask to join", "f_send": "Send", "f_sending": "Sending…",
        "f_thanks": "Thank you. We have your message. Your reference is {ref}.", "f_error": "That did not send. Please check the form and try again.",
        "f_privacy": "We use what you send only to answer you.",
        "shelf_h": "The Munshi apps", "shelf_label": "The Munshi apps, each with its printed facts",
        "flap_q": "Aaj kitna aaya, kitna gaya?",
        "flap_say": "Today Rs 33,500 came in and Rs 94,000 went out.",
        "flap_rows": [("Sales", 8500, 0), ("Payments received", 25000, 0), ("Purchases", 0, 40000), ("Expenses", 0, 4000), ("Payments made", 0, 50000)],
        "flap_in": "Money in", "flap_out": "Money out", "flap_caption": "The Day Book in the shop app",
        "promise_h": "What Munshi promises", "promise_sub": "Ranked by what matters most when money is involved.",
        "promises": [
            ("Numbers are never invented.", "The AI only works out what you asked. Code reads your records and writes every figure into the answer, and the rows behind it are one tap away. When Munshi is unsure, it asks."),
            ("The shop's data stays on the shop computer.", "Records live in an encrypted database on the shop computer, which the owner holds. Munshi's online service keeps no copy."),
            ("Speak the way you speak.", "Urdu, Roman Urdu, Punjabi, Pashto and English, mixed freely. Munshi answers in the language and script you used."),
            ("Works with what the shop already has.", "The POS connector reads NexoPOS today, read-only. A shop with no POS starts with Munshi's own records."),
        ],
        "map_h": "How the pieces fit", "map_sub": "One shop computer, any number of phones, and the POS the shop already has.",
        "map_shop": "Shop computer", "map_shop_p": "Munshi Desktop runs the shop server and holds the encrypted records.",
        "map_phone": "Phones", "map_phone_p": "Munshi Mobile pairs over the shop's Wi-Fi. Each phone has its own key.",
        "map_pos": "POS", "map_pos_p": "The POS connector reads it, read-only, with the owner's permission.",
        "map_away": "Away from the shop", "map_away_p": "Reaching the shop from outside its Wi-Fi needs the online relay. Not built yet.",
        "latest_h": "Latest updates", "all_updates": "All updates",
        # apps
        "apps_title": "Apps: Munshi", "apps_h": "The Munshi apps", "apps_lead": "Each app does one job. Install Desktop on the shop computer first; everything else connects to it.",
        "app_does": "What it does", "app_needs": "What it needs", "app_status": "Where it stands", "app_guides": "Guides", "app_release": "Release notes",
        "app_get": "Get it", "release_none": "No release has been published yet.",
        "apps_detail": {
            "desktop": {"does": ["Runs the shop's server on the shop computer.", "Keeps the shop's records in an encrypted database.", "Shows the full shop console: Day Book, customers, money, stock, reports and Records.", "Adds and removes phones."],
                        "needs": ["A Windows computer that stays on during shop hours.", "The shop's Wi-Fi, for phones."],
                        "status": "In testing with pilot shops. The installer does not yet include everything it needs, so it is not published. Pilot shops get a build from the Munshi team.",
                        "guides": ["docs-install", "docs-pair", "docs-records", "docs-access"]},
            "mobile": {"does": ["Asks Munshi by voice or text.", "Records sales and payments you dictate.", "Opens the shop app from the shop computer, so phones keep no records of their own."],
                       "needs": ["An Android phone.", "The shop's Wi-Fi. Reaching the shop from outside its Wi-Fi is not built yet."],
                       "status": "In testing. Pairing has been checked on Android; the app is not published.",
                       "guides": ["docs-pair", "docs-help"]},
            "connector": {"does": ["Finds the shop's POS database, only after the owner allows the search.", "Reads it read-only: balances, sales, stock and expiry.", "Asks the owner to Allow once for every step. Nothing runs on its own."],
                          "needs": ["The computer that holds the POS database.", "NexoPOS is read today. Other POS systems go through discovery (SQLite databases)."],
                          "status": "Technician preview. It is set up by a technician, not yet a signed installer. In the Desktop setup, linking it to the shop computer is the next step, so POS figures show as offline for now.",
                          "guides": ["docs-pos"]},
            "shopapp": {"does": ["Ask: questions in your language, with the records behind every answer.", "Day Book: what came in and went out today.", "Customers, money, stock, reports and your own Records tables."],
                        "needs": ["Comes with Munshi Desktop and Munshi Mobile. Nothing to install on its own."],
                        "status": "Built into Desktop and Mobile, in testing with them.",
                        "guides": ["docs-records", "docs-access"]},
        },
        # downloads
        "downloads_title": "Downloads: Munshi", "downloads_h": "Downloads",
        "downloads_lead": "Install Munshi Desktop on the shop computer first, then pair phones to it.",
        "dl_app": "App", "dl_platform": "Platform", "dl_version": "Version", "dl_file": "Download", "dl_seal": "Seal (SHA-256)",
        "dl_none_h": "Nothing is published yet", "dl_none_p": "The apps are in testing with pilot shops. Ask to join the pilot and we will send you a build.",
        "dl_seal_h": "Why every file carries a seal", "dl_seal_p": "The seal is the file's SHA-256 checksum. If the file you downloaded has a different seal, it is not the one we published: do not install it.",
        # docs
        "docs_title": "Docs: Munshi", "docs_h": "Guides", "docs_lead": "Short guides for setting up and using Munshi. Each one says plainly what is not built yet.",
        "docs_groups": [("Set up", ["docs-install", "docs-pair"]), ("Use", ["docs-records", "docs-access"]), ("Connect", ["docs-pos"]), ("Help", ["docs-help"])],
        "guides": {
            "docs-install": {"title": "Set up the shop computer", "sum": "Install Munshi Desktop and create the shop.",
                             "steps": [("Install and open Munshi Desktop.", "It starts the shop server. The home page shows Starting, then Running."),
                                       ("Create the shop.", "Enter the business name, the owner's username and a password. This happens once."),
                                       ("Write down the recovery key.", "It is shown once on the home page. Backups open only with it, and Munshi never stores it."),
                                       ("Allow Munshi on private networks.", "When Windows asks, choose Private networks. Phones cannot connect otherwise.")],
                             "note": "The installer is not published yet. Pilot shops get a build from the Munshi team."},
            "docs-pair": {"title": "Pair a phone", "sum": "Connect Munshi Mobile to the shop computer over Wi-Fi.",
                          "steps": [("On the desktop, open Phones, then Add a phone.", "A QR code appears, with a code for typing by hand."),
                                    ("On the phone, choose Connect to shop computer, then Scan.", "Use the same Wi-Fi as the shop computer."),
                                    ("Compare the three words.", "The phone and the desktop show the same three words. If they match, press Allow on the desktop."),
                                    ("Sign in on the phone.", "Use your usual username. The phone now opens the shop app.")],
                          "note": "Phones work on the shop's Wi-Fi only for now. Pause or remove a phone at any time from the Phones page; a removed phone is locked out at once."},
            "docs-pos": {"title": "Connect your POS", "sum": "Let Munshi read the POS the shop already uses.",
                         "steps": [("A technician starts the POS connector on the computer that holds the POS.", "It opens a setup screen on that computer only."),
                                   ("Allow the search.", "The connector looks for the POS database only after you press Allow once."),
                                   ("Allow each read.", "Every step shows what it will read. Nothing is read without your Allow once, and an approval expires after 60 seconds."),
                                   ("Ask.", "Balances, sales, stock and expiry now come from your POS, read-only.")],
                         "note": "NexoPOS is read today; other POS systems go through discovery. In the Desktop setup the connector cannot reach the shop computer yet, so POS figures show as offline while entries, payments and Records keep working."},
            "docs-records": {"title": "Keep your own tables", "sum": "Records: tables for anything the shop keeps track of.",
                             "steps": [("Open Records, then New table.", "Build it with Munshi (a few questions), start from a CSV file, or set it up yourself."),
                                       ("Check the proposal.", "Change names, kinds and options before anything is created."),
                                       ("Add rows.", "Kinds are checked on entry: text, whole number, number, amount (Rs), date, yes/no, options."),
                                       ("Back it up.", "The owner can download a backup. It opens only with the recovery key.")],
                             "note": "Tables live in the shop's encrypted database on the shop computer. Munshi's online service never holds them."},
            "docs-access": {"title": "Team, roles and approvals", "sum": "Who can do what, and what needs the owner.",
                            "steps": [("Invite someone.", "Settings, Team, Invite someone. Give them the one-time code; it works for 7 days."),
                                      ("Pick a role.", "Owner: everything. Accountant: records and checks entries, designs Records tables. Salesman: records sales and payments. Read-only: looks and asks."),
                                      ("Set the approval limit.", "Entries above it, recorded by anyone but the owner, wait for the owner to approve."),
                                      ("Set an owner PIN.", "It is asked before changing a credit limit or deleting data.")],
                            "note": "The server checks every permission. Hiding a button is never the only protection."},
            "docs-help": {"title": "When something does not work", "sum": "The common problems and what to do.",
                          "steps": [("The phone says it cannot reach the shop computer.", "Check that both are on the same Wi-Fi, that the shop computer is on, and that Munshi is allowed on private networks."),
                                    ("POS figures say the shop computer is offline.", "In the Desktop setup the POS connector is not linked yet. Entries, payments and Records still work."),
                                    ("The microphone does not work.", "Allow the microphone when asked, or type instead. Every screen works without voice."),
                                    ("Still stuck.", "Write to us from the Support page with what you see on screen.")],
                          "note": ""},
        },
        "guide_steps": "Steps", "guide_note": "Good to know", "guide_back": "All guides", "guide_for": "For",
        # integrations
        "int_title": "Integrations: Munshi", "int_h": "Integrations and services", "int_lead": "What Munshi connects to today, and what is still to come.",
        "integrations": [
            ("NexoPOS", "Read through the POS connector, read-only: customers and balances, sales, stock, expiry.", "preview"),
            ("Other POS systems", "Discovery finds and reads SQLite POS databases, with the owner allowing every step.", "preview"),
            ("WhatsApp", "Payment reminders to customers, sent as approved templates, with STOP honoured. Built; it works once the shop's WhatsApp Business number is connected.", "testing"),
            ("Voice", "Speak in Urdu, Roman Urdu, Punjabi, Pashto or English. Answers come back as text and speech.", "testing"),
            ("Your own server", "Technical partners can run the Munshi service on their own infrastructure, with PostgreSQL.", "preview"),
        ],
        # updates
        "upd_title": "Updates: Munshi", "upd_h": "Updates", "upd_lead": "What changed, in the order it happened.",
        "updates": [
            ("2026-11-17", "The shop console, rebuilt", "Figures are now drawn to scale, Urdu reads in Nastaliq, and the console says plainly when the shop computer is offline."),
            ("2026-11-17", "The shop computer becomes the server", "Munshi Desktop now runs the shop's server. Phones pair over the shop's Wi-Fi, and Records tables are built inside the app."),
            ("2026-11-17", "Run Munshi on your own server", "PostgreSQL support, device trust and monitoring for teams that host Munshi themselves."),
            ("2026-11-16", "The POS connector asks first", "Discovery reads nothing until the owner allows each step, once."),
        ],
        # support, team, legal
        "support_title": "Support: Munshi", "support_h": "Talk to us",
        "support_lead": "A question, a problem, or you want to join the pilot: write to us and we will reply on the contact you give.",
        "f_topic": "What is it about?", "f_message": "How can we help?",
        "topics": [("question", "A question"), ("problem", "Something is not working"), ("billing", "Billing"), ("other", "Joining the pilot, or something else")],
        "team_title": "Sign in: Munshi", "team_h": "Sign in",
        "team": [("Shop owners and staff", "Open the shop app to ask questions and run your shop.", "/app/", "Open the shop app"),
                 ("Munshi team", "Shops, shop computers, usage and support requests.", "/admin/", "Staff console"),
                 ("Developers", "Monitoring and diagnostics. Developer accounts only.", "/dev/", "Developer portal")],
        "privacy_title": "Privacy: Munshi", "privacy_h": "Privacy", "draft": "Draft",
        "privacy_draft": "A plain-language draft, not legal advice. The final policy will replace it.",
        "privacy": [
            ("What we keep", "Your account (name, username, a hashed password), the shops and team you set up, and a record of each question you ask Munshi: the text with phone numbers and ID numbers masked, the answer, timing and cost. Raw text is kept only if the service is set to keep it, and then only encrypted."),
            ("What we do not keep", "Your shop's own records (sales, customers, stock, ledgers). Those live on your shop computer. Voice recordings are not stored."),
            ("Who can see it", "Munshi staff and developers sign in separately. Developers see numbers by default. Reading the original text needs an administrator, a written reason, and leaves a record that cannot be changed."),
            ("Your choices", "You can export or delete your shop's records on your computer, ask us to delete your account, and turn Munshi's access to your database on or off at any time."),
            ("Contact", "Use the support form on this site."),
        ],
        "terms_title": "Terms: Munshi", "terms_h": "Terms of use",
        "terms_draft": "A short draft, not legal advice. The final terms will replace it.",
        "terms": [("Using Munshi", "Munshi helps you read and record your shop's business. You are responsible for the records you keep and for who you give access to."),
                  ("Accuracy", "Munshi uses artificial intelligence to understand speech and questions. Figures come from your database, and it asks you to confirm before it records anything, but check important amounts."),
                  ("Availability", "Phones need the shop computer to be on and on the same Wi-Fi."), ("Contact", "Use the support form on this site.")],
        "footer_tag": "Ask your shop's books in your own language.",
        "foot_groups": [("Platform", ["apps", "downloads", "docs", "integrations", "updates"]), ("Help", ["support", "team", "privacy", "terms"])],
        "page_names": {"index": "Home", "apps": "Apps", "downloads": "Downloads", "docs": "Docs", "integrations": "Integrations", "updates": "Updates", "support": "Support", "team": "Sign in", "privacy": "Privacy", "terms": "Terms"},
    },
    "ur": {
        "dir": "rtl", "lang": "ur", "prefix": "/ur", "other": "", "other_label": "English", "other_lang": "en",
        "brand": "منشی", "brand_other": "Munshi", "skip": "مواد پر جائیں",
        "nav": [("apps", "ایپس"), ("downloads", "ڈاؤن لوڈ"), ("docs", "رہنمائی"), ("integrations", "رابطے"), ("updates", "نئی باتیں"), ("support", "مدد")],
        "signin": "لاگ اِن", "tagline": "منشی ایپس: اپنی زبان میں دکان کا حساب پوچھیں۔ ڈاؤن لوڈ، رہنمائی اور نئی باتیں۔",
        "status": {"testing": "آزمائش میں", "preview": "تکنیکی ابتدائی نسخہ", "included": "ڈیسک ٹاپ کے ساتھ", "released": "جاری", "unpublished": "ابھی جاری نہیں ہوا"},
        "f_code": "کوڈ", "f_batch": "بیچ", "f_released": "جاری ہوا", "f_runs": "کہاں چلتا ہے", "f_seal": "مہر (SHA-256)", "not_yet": "ابھی جاری نہیں ہوا",
        "demo": "نمونہ دکان کے اعداد", "read_more": "مزید پڑھیں",
        "home_title": "منشی: اپنی زبان میں دکان کا حساب پوچھیں",
        "home_h": "اپنی زبان میں دکان کا حساب پوچھیں۔",
        "home_lead": "منشی چند ایپس کا مجموعہ ہے جو مل کر کام کرتی ہیں۔ یہ جو بھی عدد بتاتا ہے، دکان کے اپنے ریکارڈ سے آتا ہے۔",
        "home_points": [
            ("ڈیسک ٹاپ حساب رکھتا ہے", "یہ دکان کے کمپیوٹر پر چلتا ہے، اور دکان کا ریکارڈ وہیں رہتا ہے۔"),
            ("فون اس سے جڑتے ہیں", "دکان کے وائی فائی پر، جب مالک تین الفاظ ملا کر فون کو اجازت دے۔"),
            ("اپنی زبان میں پوچھیں", "اردو، رومن اردو، پنجابی، پشتو یا انگریزی۔ مصنوعی ذہانت سوال سمجھتی ہے؛ ہر عدد کوڈ لکھتا ہے۔"),
        ],
        "pilot_h": "پائلٹ میں شامل ہوں", "pilot_p": "ابھی کوئی انسٹالر جاری نہیں ہوا۔ پائلٹ دکانوں کو منشی سب سے پہلے ملتا ہے، اور وہ اسے بہتر بنانے میں حصہ لیتی ہیں۔",
        "f_name": "آپ کا نام", "f_contact": "ای میل یا فون نمبر", "f_shop": "آپ کی دکان، اور آپ کا POS (اگر ہے)",
        "f_pilot_send": "شامل ہونے کی درخواست", "f_send": "بھیجیں", "f_sending": "بھیج رہے ہیں…",
        "f_thanks": "شکریہ۔ ہمیں آپ کا پیغام مل گیا۔ آپ کا حوالہ نمبر {ref} ہے۔", "f_error": "پیغام نہیں جا سکا۔ براہِ کرم فارم دیکھ کر دوبارہ کوشش کریں۔",
        "f_privacy": "آپ جو لکھتے ہیں وہ صرف آپ کو جواب دینے کے لیے استعمال ہوتا ہے۔",
        "shelf_h": "منشی ایپس", "shelf_label": "منشی ایپس، ہر ایک اپنی چھپی ہوئی تفصیل کے ساتھ",
        "flap_q": "آج کتنا آیا، کتنا گیا؟",
        "flap_say": "آج 33,500 روپے آئے اور 94,000 روپے گئے۔",
        "flap_rows": [("فروخت", 8500, 0), ("وصول شدہ رقم", 25000, 0), ("خریداریاں", 0, 40000), ("اخراجات", 0, 4000), ("ادا کی گئی رقم", 0, 50000)],
        "flap_in": "آئی رقم", "flap_out": "گئی رقم", "flap_caption": "دکان ایپ کا روزنامچہ",
        "promise_h": "منشی کا وعدہ", "promise_sub": "اہمیت کے لحاظ سے، کیونکہ بات پیسوں کی ہے۔",
        "promises": [
            ("عدد کبھی گھڑے نہیں جاتے۔", "مصنوعی ذہانت صرف یہ سمجھتی ہے کہ آپ نے کیا پوچھا۔ آپ کا ریکارڈ کوڈ پڑھتا ہے اور جواب میں ہر عدد وہی لکھتا ہے، اور اس کے پیچھے کی قطاریں ایک کلک دور ہیں۔ یقین نہ ہو تو منشی پوچھ لیتا ہے۔"),
            ("دکان کا ڈیٹا دکان کے کمپیوٹر پر رہتا ہے۔", "ریکارڈ دکان کے کمپیوٹر پر ایک خفیہ ڈیٹا بیس میں رہتا ہے جس کی چابی مالک کے پاس ہے۔ منشی کی آن لائن سروس اس کی کوئی نقل نہیں رکھتی۔"),
            ("جیسے بولتے ہیں ویسے بولیں۔", "اردو، رومن اردو، پنجابی، پشتو اور انگریزی، ملا جلا کر بھی۔ منشی اسی زبان اور رسم الخط میں جواب دیتا ہے۔"),
            ("دکان کے پاس جو ہے، اسی کے ساتھ کام کرتا ہے۔", "POS کنیکٹر آج NexoPOS پڑھتا ہے، صرف پڑھنے کے لیے۔ جس دکان کے پاس POS نہیں، وہ منشی کے اپنے ریکارڈ سے شروع کرتی ہے۔"),
        ],
        "map_h": "سب کیسے جڑتا ہے", "map_sub": "ایک دکان کا کمپیوٹر، جتنے چاہیں فون، اور دکان کا موجودہ POS۔",
        "map_shop": "دکان کا کمپیوٹر", "map_shop_p": "منشی ڈیسک ٹاپ دکان کا سرور چلاتا ہے اور خفیہ ریکارڈ رکھتا ہے۔",
        "map_phone": "فون", "map_phone_p": "منشی موبائل دکان کے وائی فائی پر جڑتا ہے۔ ہر فون کی اپنی چابی ہے۔",
        "map_pos": "POS", "map_pos_p": "POS کنیکٹر اسے مالک کی اجازت سے صرف پڑھتا ہے۔",
        "map_away": "دکان سے باہر", "map_away_p": "دکان کے وائی فائی سے باہر رسائی کے لیے آن لائن ریلے چاہیے۔ ابھی بنا نہیں۔",
        "latest_h": "تازہ ترین", "all_updates": "تمام نئی باتیں",
        "apps_title": "ایپس: منشی", "apps_h": "منشی ایپس", "apps_lead": "ہر ایپ کا ایک کام ہے۔ پہلے دکان کے کمپیوٹر پر ڈیسک ٹاپ لگائیں؛ باقی سب اسی سے جڑتا ہے۔",
        "app_does": "یہ کیا کرتا ہے", "app_needs": "اسے کیا چاہیے", "app_status": "یہ کہاں تک پہنچا", "app_guides": "رہنمائی", "app_release": "ریلیز نوٹس",
        "app_get": "حاصل کریں", "release_none": "ابھی کوئی ریلیز جاری نہیں ہوئی۔",
        "apps_detail": {
            "desktop": {"does": ["دکان کے کمپیوٹر پر دکان کا سرور چلاتا ہے۔", "دکان کا ریکارڈ ایک خفیہ ڈیٹا بیس میں رکھتا ہے۔", "پورا دکان کنسول دکھاتا ہے: روزنامچہ، گاہک، حساب، اسٹاک، رپورٹس اور ریکارڈ۔", "فون جوڑتا اور ہٹاتا ہے۔"],
                        "needs": ["ونڈوز کمپیوٹر جو دکان کے اوقات میں چالو رہے۔", "فونز کے لیے دکان کا وائی فائی۔"],
                        "status": "پائلٹ دکانوں کے ساتھ آزمائش میں۔ انسٹالر میں ابھی ہر ضروری چیز شامل نہیں، اس لیے یہ جاری نہیں ہوا۔ پائلٹ دکانوں کو منشی ٹیم نسخہ دیتی ہے۔",
                        "guides": ["docs-install", "docs-pair", "docs-records", "docs-access"]},
            "mobile": {"does": ["آواز یا تحریر سے منشی سے پوچھتا ہے۔", "آپ کی بولی ہوئی فروخت اور ادائیگی لکھتا ہے۔", "دکان ایپ دکان کے کمپیوٹر سے کھولتا ہے، اس لیے فون میں اپنا کوئی ریکارڈ نہیں رہتا۔"],
                       "needs": ["اینڈرائیڈ فون۔", "دکان کا وائی فائی۔ دکان کے وائی فائی سے باہر رسائی ابھی بنی نہیں۔"],
                       "status": "آزمائش میں۔ اینڈرائیڈ پر جوڑنا جانچا جا چکا ہے؛ ایپ جاری نہیں ہوئی۔",
                       "guides": ["docs-pair", "docs-help"]},
            "connector": {"does": ["مالک کی اجازت کے بعد ہی دکان کا POS ڈیٹا بیس ڈھونڈتا ہے۔", "اسے صرف پڑھتا ہے: بقایا، فروخت، اسٹاک اور ایکسپائری۔", "ہر قدم پر مالک سے ایک بار اجازت مانگتا ہے۔ کچھ بھی خود سے نہیں چلتا۔"],
                          "needs": ["وہ کمپیوٹر جس میں POS کا ڈیٹا بیس ہے۔", "آج NexoPOS پڑھا جاتا ہے۔ دوسرے POS ڈھونڈنے کے عمل سے (SQLite ڈیٹا بیس)۔"],
                          "status": "تکنیکی ابتدائی نسخہ۔ اسے ٹیکنیشن لگاتا ہے، ابھی دستخط شدہ انسٹالر نہیں۔ ڈیسک ٹاپ والی ترتیب میں اسے دکان کے کمپیوٹر سے جوڑنا اگلا قدم ہے، اس لیے فی الحال POS کے اعداد آف لائن دکھتے ہیں۔",
                          "guides": ["docs-pos"]},
            "shopapp": {"does": ["پوچھیں: اپنی زبان میں سوال، ہر جواب کے پیچھے کے ریکارڈ کے ساتھ۔", "روزنامچہ: آج کیا آیا اور کیا گیا۔", "گاہک، حساب، اسٹاک، رپورٹس اور آپ کے اپنے ریکارڈ کے ٹیبل۔"],
                        "needs": ["منشی ڈیسک ٹاپ اور منشی موبائل کے ساتھ آتا ہے۔ الگ سے کچھ لگانا نہیں۔"],
                        "status": "ڈیسک ٹاپ اور موبائل میں شامل، انہی کے ساتھ آزمائش میں۔",
                        "guides": ["docs-records", "docs-access"]},
        },
        "downloads_title": "ڈاؤن لوڈ: منشی", "downloads_h": "ڈاؤن لوڈ",
        "downloads_lead": "پہلے دکان کے کمپیوٹر پر منشی ڈیسک ٹاپ لگائیں، پھر فون اس سے جوڑیں۔",
        "dl_app": "ایپ", "dl_platform": "پلیٹ فارم", "dl_version": "ورژن", "dl_file": "ڈاؤن لوڈ", "dl_seal": "مہر (SHA-256)",
        "dl_none_h": "ابھی کچھ جاری نہیں ہوا", "dl_none_p": "ایپس پائلٹ دکانوں کے ساتھ آزمائش میں ہیں۔ پائلٹ میں شامل ہونے کی درخواست کریں، ہم آپ کو نسخہ بھیج دیں گے۔",
        "dl_seal_h": "ہر فائل پر مہر کیوں ہے", "dl_seal_p": "مہر فائل کا SHA-256 چیک سم ہے۔ اگر آپ کی ڈاؤن لوڈ کی ہوئی فائل کی مہر مختلف ہو تو وہ ہماری جاری کی ہوئی فائل نہیں: اسے نہ لگائیں۔",
        "docs_title": "رہنمائی: منشی", "docs_h": "رہنمائی", "docs_lead": "منشی لگانے اور استعمال کرنے کی مختصر رہنمائی۔ ہر ایک صاف بتاتی ہے کہ کیا ابھی بنا نہیں۔",
        "docs_groups": [("ترتیب", ["docs-install", "docs-pair"]), ("استعمال", ["docs-records", "docs-access"]), ("جوڑنا", ["docs-pos"]), ("مدد", ["docs-help"])],
        "guides": {
            "docs-install": {"title": "دکان کا کمپیوٹر تیار کریں", "sum": "منشی ڈیسک ٹاپ لگائیں اور دکان بنائیں۔",
                             "steps": [("منشی ڈیسک ٹاپ لگا کر کھولیں۔", "یہ دکان کا سرور شروع کرتا ہے۔ پہلے صفحے پر پہلے \"شروع ہو رہا ہے\" اور پھر \"چل رہا ہے\" لکھا آتا ہے۔"),
                                       ("دکان بنائیں۔", "کاروبار کا نام، مالک کا یوزر نیم اور پاس ورڈ لکھیں۔ یہ ایک ہی بار ہوتا ہے۔"),
                                       ("ریکوری کی لکھ لیں۔", "یہ پہلے صفحے پر ایک ہی بار دکھائی جاتی ہے۔ بیک اپ صرف اسی سے کھلتا ہے، اور منشی اسے کبھی نہیں رکھتا۔"),
                                       ("منشی کو پرائیویٹ نیٹ ورک کی اجازت دیں۔", "جب ونڈوز پوچھے تو پرائیویٹ نیٹ ورک چنیں۔ ورنہ فون نہیں جڑ سکتے۔")],
                             "note": "انسٹالر ابھی جاری نہیں ہوا۔ پائلٹ دکانوں کو منشی ٹیم نسخہ دیتی ہے۔"},
            "docs-pair": {"title": "فون جوڑیں", "sum": "منشی موبائل کو وائی فائی پر دکان کے کمپیوٹر سے جوڑیں۔",
                          "steps": [("ڈیسک ٹاپ پر فون کھولیں، پھر فون شامل کریں۔", "ایک QR کوڈ آتا ہے، اور ہاتھ سے لکھنے کے لیے ایک کوڈ بھی۔"),
                                    ("فون پر دکان کے کمپیوٹر سے جوڑیں چنیں، پھر اسکین کریں۔", "وہی وائی فائی استعمال کریں جو دکان کے کمپیوٹر کا ہے۔"),
                                    ("تین الفاظ ملائیں۔", "فون اور ڈیسک ٹاپ پر ایک جیسے تین الفاظ آتے ہیں۔ اگر ملتے ہوں تو ڈیسک ٹاپ پر اجازت دیں دبائیں۔"),
                                    ("فون پر لاگ اِن کریں۔", "اپنا معمول کا یوزر نیم استعمال کریں۔ اب فون دکان ایپ کھولتا ہے۔")],
                          "note": "فی الحال فون صرف دکان کے وائی فائی پر چلتے ہیں۔ فون کے صفحے سے کسی بھی وقت فون روکیں یا ہٹائیں؛ ہٹایا گیا فون فوراً بند ہو جاتا ہے۔"},
            "docs-pos": {"title": "اپنا POS جوڑیں", "sum": "منشی کو دکان کا موجودہ POS پڑھنے دیں۔",
                         "steps": [("ٹیکنیشن POS والے کمپیوٹر پر POS کنیکٹر شروع کرتا ہے۔", "یہ صرف اسی کمپیوٹر پر ترتیب کا صفحہ کھولتا ہے۔"),
                                   ("تلاش کی اجازت دیں۔", "کنیکٹر POS کا ڈیٹا بیس صرف تب ڈھونڈتا ہے جب آپ ایک بار اجازت دیں۔"),
                                   ("ہر پڑھنے کی اجازت دیں۔", "ہر قدم بتاتا ہے کہ وہ کیا پڑھے گا۔ آپ کی اجازت کے بغیر کچھ نہیں پڑھا جاتا، اور اجازت 60 سیکنڈ میں ختم ہو جاتی ہے۔"),
                                   ("پوچھیں۔", "بقایا، فروخت، اسٹاک اور ایکسپائری اب آپ کے POS سے، صرف پڑھ کر، آتے ہیں۔")],
                         "note": "آج NexoPOS پڑھا جاتا ہے؛ دوسرے POS ڈھونڈنے کے عمل سے۔ ڈیسک ٹاپ والی ترتیب میں کنیکٹر ابھی دکان کے کمپیوٹر تک نہیں پہنچتا، اس لیے POS کے اعداد آف لائن دکھتے ہیں جبکہ اندراج، ادائیگیاں اور ریکارڈ کام کرتے رہتے ہیں۔"},
            "docs-records": {"title": "اپنے ٹیبل رکھیں", "sum": "ریکارڈ: دکان جو کچھ بھی لکھتی ہے، اس کے ٹیبل۔",
                             "steps": [("ریکارڈ کھولیں، پھر نیا ٹیبل۔", "منشی کے ساتھ بنائیں (چند سوال)، CSV فائل سے شروع کریں، یا خود ترتیب دیں۔"),
                                       ("تجویز دیکھیں۔", "کچھ بننے سے پہلے نام، قسمیں اور اختیارات بدلیں۔"),
                                       ("قطاریں لکھیں۔", "ہر قسم لکھتے وقت جانچی جاتی ہے: تحریر، پورا عدد، عدد، رقم (روپے)، تاریخ، ہاں/نہیں، اختیارات۔"),
                                       ("بیک اپ لیں۔", "مالک بیک اپ ڈاؤن لوڈ کر سکتا ہے۔ یہ صرف ریکوری کی سے کھلتا ہے۔")],
                             "note": "ٹیبل دکان کے کمپیوٹر پر دکان کے خفیہ ڈیٹا بیس میں رہتے ہیں۔ منشی کی آن لائن سروس انہیں کبھی نہیں رکھتی۔"},
            "docs-access": {"title": "ٹیم، کردار اور منظوری", "sum": "کون کیا کر سکتا ہے، اور کس کام کے لیے مالک چاہیے۔",
                            "steps": [("کسی کو دعوت دیں۔", "ترتیبات، ٹیم، کسی کو دعوت دیں۔ انہیں ایک بار چلنے والا کوڈ دیں؛ یہ 7 دن چلتا ہے۔"),
                                      ("کردار چنیں۔", "مالک: سب کچھ۔ اکاؤنٹنٹ: اندراج کرتا اور جانچتا ہے، ریکارڈ کے ٹیبل بناتا ہے۔ سیلز مین: فروخت اور ادائیگیاں لکھتا ہے۔ صرف دیکھنے والا: دیکھتا اور پوچھتا ہے۔"),
                                      ("منظوری کی حد رکھیں۔", "مالک کے سوا کوئی اس سے زیادہ کا اندراج کرے تو وہ مالک کی منظوری کا انتظار کرتا ہے۔"),
                                      ("مالک کا PIN رکھیں۔", "ادھار کی حد بدلنے یا ڈیٹا مٹانے سے پہلے پوچھا جاتا ہے۔")],
                            "note": "ہر اجازت سرور جانچتا ہے۔ صرف بٹن چھپانا کبھی واحد حفاظت نہیں ہوتی۔"},
            "docs-help": {"title": "جب کچھ کام نہ کرے", "sum": "عام مسئلے، اور ان کا حل۔",
                          "steps": [("فون کہتا ہے دکان کا کمپیوٹر نہیں مل رہا۔", "دیکھیں کہ دونوں ایک ہی وائی فائی پر ہوں، دکان کا کمپیوٹر چالو ہو، اور منشی کو پرائیویٹ نیٹ ورک کی اجازت ہو۔"),
                                    ("POS کے اعداد کہتے ہیں دکان کا کمپیوٹر آف لائن ہے۔", "ڈیسک ٹاپ والی ترتیب میں POS کنیکٹر ابھی جڑا نہیں۔ اندراج، ادائیگیاں اور ریکارڈ پھر بھی چلتے ہیں۔"),
                                    ("مائیکروفون کام نہیں کرتا۔", "پوچھے جانے پر مائیکروفون کی اجازت دیں، یا لکھ دیں۔ ہر صفحہ آواز کے بغیر بھی چلتا ہے۔"),
                                    ("پھر بھی مسئلہ ہے۔", "مدد کے صفحے سے ہمیں لکھیں کہ اسکرین پر کیا دکھ رہا ہے۔")],
                          "note": ""},
        },
        "guide_steps": "قدم", "guide_note": "جاننے کی بات", "guide_back": "تمام رہنمائی", "guide_for": "کس کے لیے",
        "int_title": "رابطے: منشی", "int_h": "رابطے اور سروسز", "int_lead": "منشی آج کس سے جڑتا ہے، اور کیا ابھی آنا ہے۔",
        "integrations": [
            ("NexoPOS", "POS کنیکٹر کے ذریعے صرف پڑھ کر: گاہک اور بقایا، فروخت، اسٹاک، ایکسپائری۔", "preview"),
            ("دوسرے POS", "ڈھونڈنے کا عمل SQLite والے POS ڈیٹا بیس تلاش کر کے پڑھتا ہے، ہر قدم پر مالک کی اجازت سے۔", "preview"),
            ("واٹس ایپ", "گاہکوں کو ادائیگی کی یاد دہانی، منظور شدہ سانچوں میں، STOP کا احترام کرتے ہوئے۔ بنا ہوا ہے؛ دکان کا واٹس ایپ بزنس نمبر جڑنے پر چلتا ہے۔", "testing"),
            ("آواز", "اردو، رومن اردو، پنجابی، پشتو یا انگریزی میں بولیں۔ جواب تحریر اور آواز دونوں میں آتا ہے۔", "testing"),
            ("اپنا سرور", "تکنیکی شراکت دار منشی سروس اپنے انفراسٹرکچر پر PostgreSQL کے ساتھ چلا سکتے ہیں۔", "preview"),
        ],
        "upd_title": "نئی باتیں: منشی", "upd_h": "نئی باتیں", "upd_lead": "کیا بدلا، جس ترتیب سے ہوا۔",
        "updates": [
            ("2026-11-17", "دکان کنسول نئے سرے سے", "اعداد اب پیمانے پر بنتے ہیں، اردو نستعلیق میں پڑھی جاتی ہے، اور دکان کا کمپیوٹر آف لائن ہو تو کنسول صاف بتاتا ہے۔"),
            ("2026-11-17", "دکان کا کمپیوٹر سرور بن گیا", "منشی ڈیسک ٹاپ اب دکان کا سرور چلاتا ہے۔ فون دکان کے وائی فائی پر جڑتے ہیں، اور ریکارڈ کے ٹیبل ایپ کے اندر بنتے ہیں۔"),
            ("2026-11-17", "منشی اپنے سرور پر چلائیں", "جو ٹیمیں منشی خود چلاتی ہیں ان کے لیے PostgreSQL، ڈیوائس پر اعتماد اور نگرانی۔"),
            ("2026-11-16", "POS کنیکٹر پہلے پوچھتا ہے", "مالک کی ہر قدم پر ایک بار اجازت سے پہلے ڈھونڈنے کا عمل کچھ نہیں پڑھتا۔"),
        ],
        "support_title": "مدد: منشی", "support_h": "ہم سے بات کریں",
        "support_lead": "کوئی سوال، کوئی مسئلہ، یا پائلٹ میں شامل ہونا چاہتے ہیں: ہمیں لکھیں، ہم آپ کے دیے ہوئے رابطے پر جواب دیں گے۔",
        "f_topic": "کس بارے میں؟", "f_message": "ہم کیا مدد کر سکتے ہیں؟",
        "topics": [("question", "ایک سوال"), ("problem", "کچھ کام نہیں کر رہا"), ("billing", "بلنگ"), ("other", "پائلٹ میں شامل ہونا، یا کچھ اور")],
        "team_title": "لاگ اِن: منشی", "team_h": "لاگ اِن",
        "team": [("دکان کے مالک اور عملہ", "سوال پوچھنے اور دکان چلانے کے لیے دکان ایپ کھولیں۔", "/app/", "دکان ایپ کھولیں"),
                 ("منشی ٹیم", "دکانیں، دکان کے کمپیوٹر، استعمال اور مدد کی درخواستیں۔", "/admin/", "اسٹاف کنسول"),
                 ("ڈیولپرز", "نگرانی اور تشخیص۔ صرف ڈیولپر اکاؤنٹس۔", "/dev/", "ڈیولپر پورٹل")],
        "privacy_title": "پرائیویسی: منشی", "privacy_h": "پرائیویسی", "draft": "مسودہ",
        "privacy_draft": "سادہ زبان میں ایک مسودہ، قانونی مشورہ نہیں۔ حتمی پالیسی اس کی جگہ لے گی۔",
        "privacy": [
            ("ہم کیا رکھتے ہیں", "آپ کا اکاؤنٹ (نام، یوزر نیم، محفوظ طریقے سے بدلا ہوا پاس ورڈ)، آپ کی بنائی ہوئی دکانیں اور ٹیم، اور منشی سے پوچھے ہر سوال کا ریکارڈ: فون اور شناختی کارڈ نمبر چھپا کر متن، جواب، وقت اور لاگت۔ اصل متن صرف تب رکھا جاتا ہے جب سروس اسے رکھنے کے لیے ترتیب دی گئی ہو، اور تب بھی صرف خفیہ کر کے۔"),
            ("ہم کیا نہیں رکھتے", "آپ کی دکان کے اپنے ریکارڈ (بکری، گاہک، اسٹاک، کھاتے)۔ وہ آپ کے دکان کے کمپیوٹر پر رہتے ہیں۔ آواز کی ریکارڈنگ محفوظ نہیں کی جاتی۔"),
            ("کون دیکھ سکتا ہے", "منشی کا عملہ اور ڈیولپرز الگ الگ لاگ اِن کرتے ہیں۔ ڈیولپرز عام طور پر صرف اعداد دیکھتے ہیں۔ اصل متن پڑھنے کے لیے ایڈمنسٹریٹر اور تحریری وجہ ضروری ہے، اور اس کا ایسا ریکارڈ بنتا ہے جو بدلا نہیں جا سکتا۔"),
            ("آپ کے اختیارات", "آپ اپنے کمپیوٹر پر دکان کا ریکارڈ ایکسپورٹ یا حذف کر سکتے ہیں، ہم سے اپنا اکاؤنٹ حذف کروا سکتے ہیں، اور منشی کی ڈیٹا بیس تک رسائی جب چاہیں آن یا آف کر سکتے ہیں۔"),
            ("رابطہ", "اس سائٹ پر مدد کا فارم استعمال کریں۔"),
        ],
        "terms_title": "شرائط: منشی", "terms_h": "استعمال کی شرائط",
        "terms_draft": "ایک مختصر مسودہ، قانونی مشورہ نہیں۔ حتمی شرائط اس کی جگہ لیں گی۔",
        "terms": [("منشی کا استعمال", "منشی آپ کو اپنے کاروبار کا ریکارڈ پڑھنے اور لکھنے میں مدد دیتا ہے۔ آپ اپنے ریکارڈ اور اس تک رسائی کے ذمہ دار ہیں۔"),
                  ("درستی", "منشی تقریر اور سوال سمجھنے کے لیے مصنوعی ذہانت استعمال کرتا ہے۔ اعداد آپ کے ڈیٹا بیس سے آتے ہیں، اور کچھ لکھنے سے پہلے یہ تصدیق مانگتا ہے، لیکن اہم رقوم آپ خود بھی دیکھ لیں۔"),
                  ("دستیابی", "فون کے لیے دکان کا کمپیوٹر چالو اور اسی وائی فائی پر ہونا ضروری ہے۔"), ("رابطہ", "اس سائٹ پر مدد کا فارم استعمال کریں۔")],
        "footer_tag": "اپنی زبان میں دکان کا حساب پوچھیں۔",
        "foot_groups": [("پلیٹ فارم", ["apps", "downloads", "docs", "integrations", "updates"]), ("مدد", ["support", "team", "privacy", "terms"])],
        "page_names": {"index": "پہلا صفحہ", "apps": "ایپس", "downloads": "ڈاؤن لوڈ", "docs": "رہنمائی", "integrations": "رابطے", "updates": "نئی باتیں", "support": "مدد", "team": "لاگ اِن", "privacy": "پرائیویسی", "terms": "شرائط"},
    },
}

APP_PAGES = {a["id"]: f"app-{a['id']}" for a in APPS}
PAGES = ["index", "apps", *APP_PAGES.values(), "downloads", "docs", *GUIDES, "integrations", "updates", "support", "team", "privacy", "terms"]


def url(t: dict, page: str) -> str:
    base = t["prefix"]
    return (base + "/") if page == "index" and base else "/" if page == "index" else f"{base}/{page}"


def other_url(t: dict, page: str) -> str:
    base = t["other"]
    return (base + "/") if page == "index" and base else "/" if page == "index" else f"{base}/{page}"


def money(n: int, lang: str) -> str:
    """Western digits in lakh grouping, one unbreakable left-to-right unit."""
    s = str(abs(n))
    head, tail = s[:-3], s[-3:]
    while len(head) > 2:
        tail = head[-2:] + "," + tail
        head = head[:-2]
    grouped = (head + "," + tail) if head else tail
    return f'<bdi class="money" dir="ltr"><span class="cur">Rs</span>{grouped}</bdi>'


# ------------------------------------------------------------------ pieces

def stamp(t: dict, status: str, app_id: str | None = None) -> str:
    data = f' data-stamp-for="{app_id}"' if app_id else ""
    return f'<span class="stamp st-{status}"{data}>{e(t["status"][status])}</span>'


def twin(app: dict, lang: str, tag: str = "h2") -> str:
    """The twin label: Urdu and English names at equal size, the page language first."""
    first, second = (app["name"]["en"], app["name"]["ur"]) if lang == "en" else (app["name"]["ur"], app["name"]["en"])
    second_lang = "ur" if lang == "en" else "en"
    return (f'<{tag} class="twin"><span class="twin-a">{e(first)}</span>'
            f'<span class="twin-b" lang="{second_lang}" dir="{"rtl" if second_lang == "ur" else "ltr"}">{e(second)}</span></{tag}>')


def facts(t: dict, app: dict, full: bool = False) -> str:
    platform = app["platform"]
    rows = [(t["f_code"], f'<bdi dir="ltr">{e(app["code"])}</bdi>'),
            (t["f_batch"], f'<span data-batch="{platform}">{e(t["not_yet"]) if platform else "—"}</span>'),
            (t["f_runs"], e(app["runs"][t["lang"]]))]
    if full:
        rows += [(t["f_released"], f'<span data-released="{platform}">—</span>'),
                 (t["f_seal"], f'<span class="seal" data-seal="{platform}">—</span>')]
    return '<dl class="facts">' + "".join(f"<dt>{label}</dt><dd>{value}</dd>" for label, value in rows) + "</dl>"


def carton(t: dict, app: dict, open_flap: str = "", link: bool = True) -> str:
    lang = t["lang"]
    name = twin(app, lang)
    head = f'<a class="carton-link" href="{url(t, APP_PAGES[app["id"]])}">{name}</a>' if link else name
    return (f'<article class="carton band-{app["band"]}{" is-open" if open_flap else ""}">'
            f'<div class="carton-band" aria-hidden="true"><bdi dir="ltr">{e(app["code"])}</bdi></div>'
            f'<div class="carton-face">{head}<p class="carton-role">{e(app["role"][lang])}</p>{stamp(t, app["status"], app["id"])}{facts(t, app)}</div>'
            f'{open_flap}</article>')


def flap(t: dict) -> str:
    """The open carton shows the shop app's Day Book with demo figures, drawn in HTML so it follows theme and language."""
    lang = t["lang"]
    scale = 50000

    def bar(value: int, side: str) -> str:
        return f'<i class="fl-bar fl-bar-{side} w{max(1, round(value / scale * 10))}"></i>' if value else ""

    rows = "".join(
        f'<div class="fl-row"><span class="fl-label">{e(label)}</span><span class="fl-out">{bar(out, "out")}</span>'
        f'<span class="fl-axis" aria-hidden="true"></span><span class="fl-in">{bar(inn, "in")}</span>'
        f'<span class="fl-fig">{money(inn or out, lang)}</span></div>'
        for label, inn, out in t["flap_rows"])
    return (f'<figure class="flap" aria-label="{e(t["flap_caption"])}. {e(t["demo"])}.">'
            f'<div class="fl-screen"><p class="fl-q" dir="auto">{e(t["flap_q"])}</p><p class="fl-say">{e(t["flap_say"])}</p>'
            f'<div class="fl-head" aria-hidden="true"><span></span><span>{e(t["flap_out"])}</span><span></span><span>{e(t["flap_in"])}</span><span></span></div>{rows}</div>'
            f'<figcaption><span>{e(t["flap_caption"])}</span><span class="demo-tag">{e(t["demo"])}</span></figcaption></figure>')


def pilot_form(t: dict, compact: bool = False) -> str:
    return f"""<form id="support" class="leaflet-form" data-lang="{t['lang']}" data-sending="{e(t['f_sending'])}" data-thanks="{e(t['f_thanks'])}" data-error="{e(t['f_error'])}">
  <input type="hidden" name="topic" value="other">
  <label for="pf-name">{e(t['f_name'])}</label><input id="pf-name" name="name" required maxlength="80" autocomplete="name">
  <label for="pf-contact">{e(t['f_contact'])}</label><input id="pf-contact" name="contact" required maxlength="120" autocomplete="email" dir="ltr">
  <label for="pf-message">{e(t['f_shop'])}</label><textarea id="pf-message" name="message" required minlength="10" maxlength="2000" rows="{2 if compact else 4}"></textarea>
  <div class="hp" aria-hidden="true"><label for="pf-website">Website</label><input id="pf-website" name="website" tabindex="-1" autocomplete="off"></div>
  <button class="btn primary" type="submit">{e(t['f_pilot_send'])}</button>
  <p class="hint">{e(t['f_privacy'])}</p><p id="result" role="status"></p>
</form>"""


def page_head(t: dict, h: str, lead: str = "") -> str:
    return f'<header class="page-head wrap"><h1>{e(h)}</h1>{f"<p class=lead>{e(lead)}</p>" if lead else ""}</header>'


def guide_list(t: dict, ids: list[str]) -> str:
    return '<ul class="guide-list">' + "".join(
        f'<li><a href="{url(t, g)}"><span class="g-no"><bdi dir="ltr">{GUIDES.index(g) + 1:02d}</bdi></span><span><b>{e(t["guides"][g]["title"])}</b><small>{e(t["guides"][g]["sum"])}</small></span></a></li>'
        for g in ids) + "</ul>"


# ------------------------------------------------------------------ the page shell

def shell(t: dict, page: str, title: str, body: str, script: bool = False) -> str:
    current = ' aria-current="page"'
    active = "apps" if page.startswith("app-") else "docs" if page.startswith("docs") else page
    nav = "".join(f'<a href="{url(t, p)}"{current if p == active else ""}>{e(label)}</a>' for p, label in t["nav"])
    groups = "".join(f'<div class="foot-group"><h2>{e(g)}</h2><ul>' + "".join(f'<li><a href="{url(t, p)}">{e(t["page_names"][p])}</a></li>' for p in pages) + "</ul></div>"
                     for g, pages in t["foot_groups"])
    other_lang = t["other_lang"]
    return f"""<!doctype html>
<html lang="{t['lang']}" dir="{t['dir']}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#eef0ed" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#0e1318" media="(prefers-color-scheme: dark)">
<title>{e(title)}</title>
<meta name="description" content="{e(t['tagline'])}">
<link rel="icon" href="/app/icon.svg" type="image/svg+xml">
<link rel="alternate" hreflang="{other_lang}" href="{other_url(t, page)}">
<link rel="preload" href="/common/fonts/sourcesans3.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="/common/tokens.css">
<link rel="stylesheet" href="/common/base.css">
<link rel="stylesheet" href="/site/assets/site.css">
</head>
<body class="pg-{page.split('-')[0]}">
<a class="skip" href="#main">{e(t['skip'])}</a>
<header class="top"><div class="wrap bar">
  <a class="brand" href="{url(t, 'index')}"><img src="/app/icon.svg" alt="" width="30" height="30"><span class="brand-twin"><b>{e(t['brand'])}</b><span lang="{other_lang}">{e(t['brand_other'])}</span></span></a>
  <nav class="main-nav" aria-label="{'Main' if t['lang'] == 'en' else 'مینو'}">{nav}</nav>
  <div class="actions"><a class="lang" href="{other_url(t, page)}" hreflang="{other_lang}" lang="{other_lang}">{e(t['other_label'])}</a><a class="btn" href="{url(t, 'team')}">{e(t['signin'])}</a></div>
</div></header>
<main id="main">
{body}
</main>
<footer class="foot"><div class="wrap foot-grid">
  <div class="foot-brand"><img src="/app/icon.svg" alt="" width="34" height="34"><p><b>{e(t['brand'])}</b> <span lang="{other_lang}">{e(t['brand_other'])}</span></p><p class="muted">{e(t['footer_tag'])}</p></div>
  {groups}
</div><div class="wrap foot-base"><span>© {e(t['brand'])}</span><a class="lang" href="{other_url(t, page)}" hreflang="{other_lang}" lang="{other_lang}">{e(t['other_label'])}</a></div></footer>
{'<script src="/site/assets/site.js"></script>' if script else ''}
</body>
</html>
"""


# ------------------------------------------------------------------ pages

def build(lang: str) -> dict[str, str]:
    t = TEXT[lang]
    pages: dict[str, str] = {}
    by_id = {a["id"]: a for a in APPS}

    # Home: the shelf of cartons (Desktop open on the Day Book), the leaflet with the pilot form, then the promises, the map, updates.
    shelf = "".join(carton(t, a, flap(t) if a["id"] == "desktop" else "") for a in APPS)
    points = "".join(f'<li><b>{e(h)}</b><span>{e(p)}</span></li>' for h, p in t["home_points"])
    promises = "".join(f'<article class="promise pr-{i}"><span class="pr-no" aria-hidden="true"><bdi dir="ltr">{i + 1}</bdi></span><h3>{e(h)}</h3><p>{e(p)}</p></article>'
                       for i, (h, p) in enumerate(t["promises"]))
    latest = "".join(f'<li><time datetime="{d}"><bdi dir="ltr">{d}</bdi></time><b>{e(h)}</b></li>' for d, h, _ in t["updates"][:3])
    pages["index"] = shell(t, "index", t["home_title"], f"""
<section class="hero"><div class="wrap hero-grid">
  <div class="shelf" role="list" aria-label="{e(t['shelf_label'])}">{shelf}</div>
  <aside class="leaflet hero-leaflet">
    <h1>{e(t['home_h'])}</h1>
    <p class="lead">{e(t['home_lead'])}</p>
    <ol class="points">{points}</ol>
    <div class="fold"><h2>{e(t['pilot_h'])}</h2><p class="muted">{e(t['pilot_p'])}</p>{pilot_form(t, compact=True)}</div>
  </aside>
</div></section>
<section class="band-section"><div class="wrap">
  <div class="sec-head"><h2>{e(t['promise_h'])}</h2><p>{e(t['promise_sub'])}</p></div>
  <div class="promises">{promises}</div>
</div></section>
<section><div class="wrap">
  <div class="sec-head"><h2>{e(t['map_h'])}</h2><p>{e(t['map_sub'])}</p></div>
  <div class="map" role="img" aria-label="{e(t['map_sub'])}">
    <div class="node node-shop"><b>{e(t['map_shop'])}</b><span>{e(t['map_shop_p'])}</span></div>
    <div class="link link-wifi" aria-hidden="true"><span>Wi-Fi</span></div>
    <div class="node node-phone"><b>{e(t['map_phone'])}</b><span>{e(t['map_phone_p'])}</span></div>
    <div class="link link-pos" aria-hidden="true"><span>read-only</span></div>
    <div class="node node-pos"><b>{e(t['map_pos'])}</b><span>{e(t['map_pos_p'])}</span></div>
    <div class="node node-away">{stamp(t, 'unpublished')}<b>{e(t['map_away'])}</b><span>{e(t['map_away_p'])}</span></div>
  </div>
</div></section>
<section class="quiet"><div class="wrap split-2">
  <div><h2>{e(t['latest_h'])}</h2><ul class="upd-mini">{latest}</ul><p><a class="text-link" href="{url(t, 'updates')}">{e(t['all_updates'])}</a></p></div>
  <div><h2>{e(t['docs_h'])}</h2>{guide_list(t, GUIDES[:3])}</div>
</div></section>""", script=True)

    # Apps
    rows = "".join(f'<tr><th scope="row"><a href="{url(t, APP_PAGES[a["id"]])}">{e(a["name"][lang])}</a></th><td>{e(a["runs"][lang])}</td><td>{stamp(t, a["status"], a["id"])}</td><td><span data-batch="{a["platform"]}">{e(t["not_yet"]) if a["platform"] else "—"}</span></td></tr>' for a in APPS)
    pages["apps"] = shell(t, "apps", t["apps_title"], f"""
{page_head(t, t['apps_h'], t['apps_lead'])}
<section class="tight"><div class="wrap"><div class="shelf shelf-wide" role="list">{"".join(carton(t, a) for a in APPS)}</div></div></section>
<section class="quiet"><div class="wrap"><div class="table-scroll"><table class="data"><thead><tr><th scope="col">{e(t['dl_app'])}</th><th scope="col">{e(t['f_runs'])}</th><th scope="col">{e(t['app_status'])}</th><th scope="col">{e(t['f_batch'])}</th></tr></thead><tbody>{rows}</tbody></table></div></div></section>""", script=True)

    # One page per app: the carton large, the leaflet beside it.
    for a in APPS:
        d = t["apps_detail"][a["id"]]
        lst = lambda items: "<ul class='ticks'>" + "".join(f"<li>{e(i)}</li>" for i in items) + "</ul>"  # noqa: E731
        get = (f'<a class="btn primary" href="{url(t, "downloads")}" data-get="{a["platform"]}">{e(t["app_get"])}</a>' if a["platform"] in ("windows", "android")
               else f'<a class="btn primary" href="{url(t, "support")}">{e(t["pilot_h"])}</a>')
        pages[APP_PAGES[a["id"]]] = shell(t, APP_PAGES[a["id"]], f"{a['name'][lang]}: {t['brand']}", f"""
<section class="app-hero"><div class="wrap app-grid">
  <div class="carton carton-xl band-{a['band']}"><div class="carton-band" aria-hidden="true"><bdi dir="ltr">{e(a['code'])}</bdi></div>
    <div class="carton-face">{twin(a, lang, 'h1')}<p class="carton-role">{e(a['role'][lang])}</p>{stamp(t, a['status'], a['id'])}{facts(t, a, full=bool(a['platform']))}<p class="cta">{get}</p></div></div>
  <div class="leaflet">
    <section class="fold"><h2>{e(t['app_does'])}</h2>{lst(d['does'])}</section>
    <section class="fold"><h2>{e(t['app_needs'])}</h2>{lst(d['needs'])}</section>
    <section class="fold"><h2>{e(t['app_status'])}</h2><p>{e(d['status'])}</p></section>
    <section class="fold"><h2>{e(t['app_release'])}</h2><div data-notes="{a['platform']}"><p class="muted">{e(t['release_none'])}</p></div></section>
    <section class="fold"><h2>{e(t['app_guides'])}</h2>{guide_list(t, d['guides'])}</section>
  </div>
</div></section>""", script=True)

    # Downloads: one row per installable app; site.js fills versions, files and seals from releases.json.
    dl_rows = "".join(f'<tr data-platform="{a["platform"]}"><th scope="row">{e(a["name"][lang])}</th><td>{e(a["runs"][lang])}</td><td data-batch="{a["platform"]}">{e(t["not_yet"])}</td><td data-file="{a["platform"]}">{stamp(t, a["status"], a["id"])}</td><td><span class="seal" data-seal="{a["platform"]}">—</span></td></tr>'
                      for a in APPS if a["platform"] in ("windows", "android"))
    pages["downloads"] = shell(t, "downloads", t["downloads_title"], f"""
{page_head(t, t['downloads_h'], t['downloads_lead'])}
<section class="tight"><div class="wrap">
  <div class="table-scroll"><table class="data" id="downloads" data-file-label="{e(t['dl_file'])}" data-released="{e(t['status']['released'])}"><thead><tr><th scope="col">{e(t['dl_app'])}</th><th scope="col">{e(t['dl_platform'])}</th><th scope="col">{e(t['dl_version'])}</th><th scope="col">{e(t['dl_file'])}</th><th scope="col">{e(t['dl_seal'])}</th></tr></thead><tbody>{dl_rows}</tbody></table></div>
  <div class="notice" id="dl-none"><h2>{e(t['dl_none_h'])}</h2><p>{e(t['dl_none_p'])}</p><p><a class="btn primary" href="{url(t, 'support')}">{e(t['pilot_h'])}</a></p></div>
</div></section>
<section class="quiet"><div class="wrap narrow"><h2>{e(t['dl_seal_h'])}</h2><p>{e(t['dl_seal_p'])}</p></div></section>""", script=True)

    # Docs and the guides
    groups = "".join(f'<section class="doc-group"><h2>{e(g)}</h2>{guide_list(t, ids)}</section>' for g, ids in t["docs_groups"])
    pages["docs"] = shell(t, "docs", t["docs_title"], f"""
{page_head(t, t['docs_h'], t['docs_lead'])}
<section class="tight"><div class="wrap doc-groups">{groups}</div></section>""")
    for g in GUIDES:
        gd = t["guides"][g]
        steps = "".join(f'<li><h2>{e(h)}</h2><p>{e(p)}</p></li>' for h, p in gd["steps"])
        others = [x for x in GUIDES if x != g]
        pages[g] = shell(t, g, f"{gd['title']}: {t['brand']}", f"""
<article class="guide"><div class="wrap guide-grid">
  <div class="leaflet guide-body">
    <p class="crumb"><a href="{url(t, 'docs')}">{e(t['guide_back'])}</a></p>
    <h1>{e(gd['title'])}</h1><p class="lead">{e(gd['sum'])}</p>
    <ol class="steps" aria-label="{e(t['guide_steps'])}">{steps}</ol>
    {f'<aside class="note"><p class="note-title">{e(t["guide_note"])}</p><p>{e(gd["note"])}</p></aside>' if gd['note'] else ''}
  </div>
  <nav class="guide-side" aria-label="{e(t['docs_h'])}">{guide_list(t, others)}</nav>
</div></article>""")

    # Integrations
    items = "".join(f'<li class="integ"><div><h2>{e(n)}</h2><p>{e(p)}</p></div>{stamp(t, s)}</li>' for n, p, s in t["integrations"])
    pages["integrations"] = shell(t, "integrations", t["int_title"], f"""
{page_head(t, t['int_h'], t['int_lead'])}
<section class="tight"><div class="wrap"><ul class="integs">{items}</ul></div></section>""")

    # Updates
    ups = "".join(f'<li class="upd"><time datetime="{d}"><bdi dir="ltr">{d}</bdi></time><div><h2>{e(h)}</h2><p>{e(p)}</p></div></li>' for d, h, p in t["updates"])
    pages["updates"] = shell(t, "updates", t["upd_title"], f"""
{page_head(t, t['upd_h'], t['upd_lead'])}
<section class="tight"><div class="wrap narrow"><ol class="upds">{ups}</ol></div></section>""")

    # Support: the full form (every topic), with the pilot as a topic.
    topics = "".join(f'<option value="{v}">{e(label)}</option>' for v, label in t["topics"])
    pages["support"] = shell(t, "support", t["support_title"], f"""
{page_head(t, t['support_h'], t['support_lead'])}
<section class="tight"><div class="wrap narrow"><div class="leaflet">
<form id="support" class="leaflet-form" data-lang="{lang}" data-sending="{e(t['f_sending'])}" data-thanks="{e(t['f_thanks'])}" data-error="{e(t['f_error'])}">
  <label for="s-name">{e(t['f_name'])}</label><input id="s-name" name="name" required maxlength="80" autocomplete="name">
  <label for="s-contact">{e(t['f_contact'])}</label><input id="s-contact" name="contact" required maxlength="120" autocomplete="email" dir="ltr">
  <label for="s-topic">{e(t['f_topic'])}</label><select id="s-topic" name="topic">{topics}</select>
  <label for="s-message">{e(t['f_message'])}</label><textarea id="s-message" name="message" required minlength="10" maxlength="2000" rows="6"></textarea>
  <div class="hp" aria-hidden="true"><label for="s-website">Website</label><input id="s-website" name="website" tabindex="-1" autocomplete="off"></div>
  <button class="btn primary" type="submit">{e(t['f_send'])}</button>
  <p class="hint">{e(t['f_privacy'])}</p><p id="result" role="status"></p>
</form></div></div></section>""", script=True)

    # Sign in
    people = "".join(f'<li class="door"><div><h2>{e(h)}</h2><p>{e(p)}</p></div><a class="btn{" primary" if href == "/app/" else ""}" href="{href}">{e(label)}</a></li>' for h, p, href, label in t["team"])
    pages["team"] = shell(t, "team", t["team_title"], f"""
{page_head(t, t['team_h'])}
<section class="tight"><div class="wrap narrow"><ul class="doors">{people}</ul></div></section>""")

    for key in ("privacy", "terms"):
        secs = "".join(f"<h2>{e(h)}</h2><p>{e(p)}</p>" for h, p in t[key])
        pages[key] = shell(t, key, t[f"{key}_title"], f"""
{page_head(t, t[f'{key}_h'])}
<section class="tight"><div class="wrap narrow"><div class="leaflet legal"><p class="note-line"><span class="stamp st-preview">{e(t['draft'])}</span> {e(t[f'{key}_draft'])}</p>{secs}</div></div></section>""")
    return pages


def main() -> None:
    for lang in TEXT:
        folder = OUT / lang
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob("*.html"):
            old.unlink()
        for name, content in build(lang).items():
            (folder / f"{name}.html").write_text(content, encoding="utf-8")
    print(f"Wrote {len(PAGES)} pages in {len(TEXT)} languages to {OUT}")


if __name__ == "__main__":
    main()

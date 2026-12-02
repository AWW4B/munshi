# Munshi: judge access and sample inputs

Munshi is a voice-first AI agent for a POS. Judges should test the **agent**, not the POS screens. The agent explains what is on the screen, does ordinary jobs by operating the screens itself, and for sensitive money jobs shows the person where to click.

## How to get in

Shops are created and run in the **Windows desktop app**. The website (https://munshipos.duckdns.org) is the download and help site; it does not hold a shop.

**Access is not ready to share yet. `[NEEDS CONFIRMATION]`**

- The public installer (v0.8.0, GitHub `AWW4B/universal-pos-downloads`) is the older version. It does not contain the redesigned screens, the always-open assistant button, or the **Load demo data** button used below. The next release must be published first.
- The assistant also needs the platform team's approval for the demo business and the online model key to be set on the server. Both are done by the team, not by the judge.
- No demo username or password has been created. A shop is made on first launch of the app with a name, username and password the person chooses, so no shared credential is needed. Do not share a real shop's login. A test shop must not be registered on the live service without the owner's say-so.

**Steps once the release is published**

1. Install the app. Windows may say "Windows protected your PC": press More info, then Run anyway (the installer is not signed).
2. Create a shop (shop name, username, password of 8 or more characters). Write down the recovery code it shows.
3. Open Settings, Data, Backups and press **Load demo data**. This fills an empty shop with about 50 products, 24 customers (some owe money), 8 suppliers and 45 days of sales, buying and expenses. It is made-up data.
4. Press **Ask your assistant** at the bottom of any screen. Type, or press the microphone and speak.

## Five sample inputs

Typed input is what the team has tested. How spoken Urdu sounds, and recognition of real accents, has **not** been checked by another Urdu speaker.

| # | What the judge says or types | Screen to start on | What a successful result looks like |
|---|---|---|---|
| 1 | "Yeh screen par kya dikh raha hai?" (what am I looking at?) | Home | The assistant describes the cards on Home in plain Roman Urdu: today's sales against a usual day, cash in the drawer, who owes you, profit for 30 days, what needs you. It names the real figures on screen. |
| 2 | "Profit ka matlab kya hai?" | Home or Reports | A plain-words explanation of the profit sum (sales profit, plus other income, minus expenses) with this shop's own numbers. |
| 3 | "Kis ka udhaar baqi hai?" (who still owes me?) | Any | The assistant opens Customers, with those who owe listed first, and says who and how much. Nothing is changed. |
| 4 | "500 ka chai ka kharcha likho" (or "add expense 500 for tea") | Any | The assistant says what it will do and asks for **Confirm**. After Confirm the judge watches it open the expense form, type the amount and note, and save. The new expense appears under Money in and out. |
| 5 | "Supplier ko payment kaise karte hain?" (how do I pay a supplier?) | Any | For a money job the assistant does **not** do it. It opens the right screen and shows, step by step, where to click. The judge presses the final button. |
| 6 | "Sella Rice ka stock 500 minus kardo" (Reduce Sella Rice stock by 500) | Any | guides all the way till removed the stock |

## What the judge should notice

- The assistant works through the screens (it opens them, types, presses), the same as a person would. Ordinary jobs do not write to the database behind the screens.
- It asks before it changes anything.
- Replies are in Roman Urdu unless the person chooses English (Voice settings).

## Not in the demo

Punjabi or Pashto (answered in Roman Urdu), Urdu script screen labels (buttons and labels are still English), a real handwriting reader, real WhatsApp sending.

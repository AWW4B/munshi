# Changes

Each release takes the lines under "Unreleased" (see `tools/release.py`). Write them for shopkeepers.

## Unreleased

## 1.0.1 - 2026-12-02
- Signing in with an account from another computer now sets the shop up online straight away, so an account that has the assistant approved in advance (such as a judge's) has it ready at once.

## 1.0.0 - 2026-12-02
- New name and logo: the product is now **Tez Khata**, in the app, on the phone and on the website. The logo is see-through, so it suits light and dark backgrounds; on the website it lifts a little when you point at it.
- New address: tezkhata.duckdns.org. The old address no longer works, so apps older than 1.0 cannot reach the online service; install this version.
- The downloads are now TezKhata-setup.exe and TezKhata.apk. The Windows app installs under its new name; your shop's records stay where they are, so remove the old app once the new one opens your shop.
- Saying "Sella Rice ka stock 500 minus kardo" now works; the sample shop has figures that look like a real shop.

## 0.9.0 - 2026-12-02
- A new look for the desktop app and the phone screen: one calm colour, one typeface, one main button on each screen, day-first dates ("2 Dec 2026, 8:54 pm") and amounts with a clear minus ("− Rs. 420").
- Menu: Home, Sell, Stock, Customers, Money, Settings. The assistant opens from the top bar as a panel on the right; your name at the top right holds My password and Sign out.
- Home shows today's sales against a usual day, cash in the drawer, who owes you and whom you owe, profit for the last 30 days with every part, what needs you, and sales per day with their values.
- New sale: search first, categories as buttons, prices with "Rs.", stock shown only when low or out, plus and minus for quantity, the customer's discount named on the bill, and a Charge button that shows the amount.
- Stock: Products (with Categories), Buying (what is on its way, then what arrived), Suppliers, Stock history in plain words. Customers: who owes you first, with Receive payment where money is due. Paper ledger is now "Import paper register" on Customers.
- Money: Cash drawer says what it should hold and tells you at once if your count is short or over; Money in and out puts Expenses and Other income together with this month and last month; Reports compare each period with the one before; Analytics is now called Advice.
- Settings has four groups: Shop, People, Connections, Data. Shop details shows a receipt preview. Backups say when they were made, Activity reads as sentences, the Staff list says what each role may do.
- One rule for low stock everywhere (out at zero, low at the minimum you set). A bill with nothing paid says Unpaid, not Partial. The sample data no longer includes a customer named "Walk-in Customer".
- A phone is no longer preset to act as the owner: choose who will use it.
- The phone shows Sales today with a usual day, the money you hold and owe, what needs you and today's bills; the assistant sits at the bottom with a microphone, and a confirmation shows once and folds away.
- Past sales: Today, Yesterday, 7 days, All or Custom, with totals and the amount still due.
- Other income can be exported to a spreadsheet.
- The assistant is one press away on every screen: "Ask your assistant" and a microphone at the bottom, with a question worth asking on that screen.
- One chat for each person, kept for good on the shop computer, also shown on the phone. Older messages are one press away ("Earlier messages"). The assistant is told a short summary of what is older plus the last 20 messages, so it follows what you said before without sending the whole chat.
- After 200 messages the older part of the chat is compressed into a log on this computer and the last 20 carry on; you do not notice. Under Voice you choose who writes the summary: the online model (default), a small free model you can download to this computer (about 1.1 GB; needs a newer processor), or simple rules.
- Inter, the typeface, now comes inside the app: no download, and it works offline.
- The web dashboard no longer has a link or key. Turn it on in the app with your password, then on the website choose Sign in, Shop owner, and use the same username and password.
- The assistant shows what it is doing: listening (red), writing down what you said, thinking. On the computer press Ctrl+K to ask, Ctrl+M to speak, Esc to close; the box is ready to type in after every answer. On the phone the microphone turns red while it listens.
- The assistant understands more ways of saying things: sales in Roman Urdu ("sella rice bechna h 10 kilo ali ko", "ali ne cake rusk khareda"), numbers said in Urdu words ("panch sau"), Urdu-script names matched to your own products and customers, and "add a staff member" in Urdu. A sold item with no number is one. Answers about products show product names, never ids.
- Sign in comes first on a new computer. An owner account made on another computer signs in here with its username and password (the first time needs internet; your shop's records come back from a backup under Settings, Data). Only the username, shop name and a scrambled password go online. With no internet you can still create a new shop.
- Signing out asks first, so an accidental press does not log you out. The first-shop form no longer has an optional name, and the setup guide no longer asks for a receipt footer.
- Website: one Sign in. Choose Shop owner, Platform team or Server admin, then give the ID and password. The Support page has a form that sends a message to the platform team. The docs explain what is new, how to use your voice, and every feature with pictures. Pictures open large and sharp, and can be zoomed and moved. A dark look follows your device or the moon button.

## 0.8.0 - 2026-12-01
- The assistant explains every screen and common word (udhaar, shift, void, backup and more) in everyday language, and says what each job will change.
- Returns: mark damaged goods so they do not go back into stock, or choose Return and exchange.
- Voiding a sale records the money handed back, so the drawer count is right.
- A customer can have a standing discount, applied on every sale to them. Products can have a description.
- Product report: rank by revenue, quantity sold or profit. A cashier sees only the expenses they entered.
- Owner web dashboard: turn it on under Manage, Business, and open your private link to see today's figures from anywhere. The shop computer must be on and online; the figures travel encrypted.
- Paper ledger: Read online drafts the entries from a handwritten page with the paid online reader, only when you ask; you still check every line.
- A new shop shows a recovery code: if the Business Owner forgets the password, the code sets a new one. An existing shop makes one under My password.
- Everyone can change their own password (My password, bottom of the menu).
- The shop's first account is now the Business Owner. It can add other Shop Owners; Shop Owners add managers and cashiers.
- Sign-in no longer shows shop names or account details to someone who does not know the password.
- Very long names and passwords, and oversized requests, are refused.
- Several tills selling at the same moment no longer risk a "database is locked" error, and a change is saved completely or not at all.
- The app starts a little faster, and free listening gives its memory back when unused.
- The assistant answers sooner and costs less: a question asked before is answered without calling the online model (also offline), short follow-ups such as "aur kal?" work, and repeated speech is not made again.

## 0.7.1 - 2026-12-01
- A phone paired while the computer was offline can later connect from other networks.

## 0.7.0 - 2026-12-01
- Analytics for the owner: restock advice, sales forecast and margins, worked out on the shop computer.
- Setup guide for a new shop, and tips on every screen.
- Describe the records you need and get lists suggested.
- Paper ledger: add photos of old pages, check each line and bring it into udhaar.
- WhatsApp with your own business account: receipts, reminders, statements and supplier orders.
- The assistant answers in Roman Urdu unless you choose English, and covers the new screens.
- Website sign-in to the platform dashboard.

## 0.6.1 - 2026-11-29
- The apps use the new online address, munshipos.duckdns.org.

## 0.6.0 - 2026-11-29
- Suppliers, purchase orders, split payment, held sales, cash drawer, other income and cash flow.
- Staff manage only lower roles; repeated saves are recorded once; records can be exported.
- Dashboards by role on the computer and the phone.

## 0.5.0 - 2026-11-27
- The assistant knows the app and shows which button to press; free listening on the computer.

## 0.4.0 - 2026-11-27
- Spoken replies in Urdu.

## 0.3.0 - 2026-11-27
- One assistant approval per business, handed down by rank.

## 0.2.0 - 2026-11-27
- First desktop app with the shop on your own computer, and the Android app.

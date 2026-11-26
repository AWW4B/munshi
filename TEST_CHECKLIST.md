# Munshi test checklist (2026-11-24)

Tick `[x]` as you go. Write what you saw after a ❌.

## Known issues (found, not fixed yet)
- [ ] **Agent answers about stock/sales stay at "wait, I'll check"**: the AI key works (live server answered every `/api/agent/chat` with 200, no quota/key errors). The shop has no POS stock connected, and the app's reply does not say so clearly. *App issue, not the API.*
- [ ] **Admin portal: "Something is wrong from our side" on every page but Audit**: the server reads `AI_REQUESTS`, `QUERY_LOG`, `REMINDERS` from the Core database on Oracle, where they do not exist (ORA-00942). Pages hit: Overview, Usage, Quality, Messaging. *Code bug.*

## 1. Desktop: install and start
- [ ] Installer runs, Munshi opens to the login screen
- [ ] Windows network prompt for `munshi-hub`: Allow
- [ ] Sign up (shop name, username, password), lands on Today
- [ ] Close window: stays in tray. Tray → Quit closes it. Reopen: still signed in, data there

## 2. Entries (desktop)
- [ ] + Add → Fill in → Sale → Review → Save: shows on Today at once
- [ ] Payment received
- [ ] Purchase
- [ ] Expense
- [ ] Undo from the toast removes the entry
- [ ] Money and Customers pages show the entries

## 3. Assistant on screen (desktop, Ask)
- [ ] `open stock` switches to Stock
- [ ] `open settings then type My Shop in Shop name` types into the field
- [ ] `click Today`
- [ ] `2 kg sugar sold to Ahmed at 160`: opens Today, fills the form, saves
- [ ] Question `aaj ki bikri?` gives a figure
- [ ] No suggestion chips anywhere (desktop Ask, phone, Records designer)

## 4. Records (own tables and schema)
- [ ] New table with AI: describe → Suggest columns → create
- [ ] New table by hand with text, number, amount, date, yes/no, choice columns
- [ ] Add rows; wrong types refused
- [ ] Rename a column, add a column
- [ ] Archive a table, restore it
- [ ] Download a backup

## 5. Stock and POS (only with NexoPOS)
- [ ] Settings → Data: connect the POS, check the mapping
- [ ] Stock → product → Correct the stock count → Save
- [ ] Ask: `<product> ka stock 40` does it by itself
- [ ] Ask a stock question after the POS is connected: real answer

## 6. Phone
- [ ] APK installs
- [ ] Pair by QR on the same Wi-Fi; check codes match; Allow on desktop
- [ ] Sign in on the phone
- [ ] Record an entry from the phone; desktop updates without reload
- [ ] Ask from the phone: an answer, not only "wait"
- [ ] Customer balance on the phone
- [ ] Approvals: salesman entry above the limit waits for the owner
- [ ] Mobile data (Wi-Fi off): still reaches the shop through the server
- [ ] Desktop pauses the phone, then removes it: phone locked out

## 7. Team and settings (desktop)
- [ ] Invite a salesman; they sign in
- [ ] Approval limit
- [ ] Owner PIN asked before changing a credit limit
- [ ] Urdu language; light and dark appearance

## 8. Website (https://munshi-api-fast.duckdns.org)
- [ ] Home in English and Urdu: hero animation, words light while scrolling, cards
- [ ] Download page: both Download buttons work
- [ ] Help: support form sends and shows a reference
- [ ] Privacy and Terms open
- [ ] Login → staff console: sign in works
- [ ] Console pages: Overview, Usage, Quality, Messaging (expected ❌, known issue above), Audit ✅

## 9. Developer portal
- [ ] /dev/ (not served on the live server by design: 404 expected)

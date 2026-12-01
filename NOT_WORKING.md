# Asked for in the priorities, not working yet

Source of the asks: `TASKS.md`. Remove a line when it works in the running app. What was never checked is in
`STATE.md` under UNVERIFIED.

## Priority 1: agent
- Covers: editing existing records (other than price), custom-list records, adding fields, income, supplier
  payments, purchase orders and the cash drawer. For the money ones it only shows where to click.
- Roman Urdu covers the assistant's replies, guides, screen explanations and tips. Still English: screen labels and
  buttons, form errors, the assistant panel's own buttons, and a rare reply with no wording yet.
- The Roman Urdu wording has not been checked by another Urdu speaker. Punjabi and Pashto are answered in Roman Urdu.
- Speech recognition and the model are not streamed, so speech does not start within the first sentence.
- Phone pairing cannot be revoked from the web (owners have no web account).
- A typed pairing code works only on the same network; away from it the QR code is needed.
- A phone paired while the computer was offline works away from the shop only after it has connected once on the
  shop Wi-Fi with the computer online. Other networks always need internet on both sides.
- The installer adds no Windows firewall rule: the Windows prompt must be allowed for same-Wi-Fi connection.
- No direct peer-to-peer path: the network address, otherwise the relay.
- No free (offline) speaking voice (the only Urdu one needs a GPL engine; declined).

## Priority 2: desktop
- Sales: no exchange. Voiding a part-paid sale does not record the money handed back.
- Products: no description, images, variants or unit conversions; units have no screen.
- Stock: movement history shows recent entries only; valuation is at cost price only.
- Purchases: no invoice attachment; orders cannot be printed or sent.
- Customers: no customer discount; a return has no damaged-goods condition.
- Expenses: no attached evidence.
- Cash flow: no opening balance per payment method; purchases made before 2026-11-29 are not counted.
- Reports: product performance ranks by revenue only.
- New Priority 2 screens have no Urdu text.
- External POS screen does nothing useful in the desktop app.
- The website's marketing text still describes the old online product.

## Priority 3: security
- Business Owner is not a rank of its own: the main shop's Owner acts as it. Proposed with the Priority 4 web
  dashboards, where it first has somewhere to sign in.
- Nobody can switch off a second owner account made by an earlier version (nothing ranks above an Owner there).
- Managers and cashiers cannot change their own password; the Owner does it.
- The online-service token and the phone certificate keys are stored unencrypted in the shop's data folder, and
  the token travels inside backups and packages.
- Refused (403) requests are not written to the audit log; failed sign-ins of unknown usernames neither.
- The sign-in lock after failed attempts resets when the app restarts.
- A cashier still sees the expense list.

## Priority 4: dashboards
- Web dashboards for Business and Shop Owners: none. No owner web sign-up or sign-in, no live figures on the web,
  no side-by-side shops, no web device revoking. Waiting for the owner's decision on the design (`STATE.md`).
- The website's two sign-ins are separate: platform accounts (online service) and the website server's
  administrator. The server console cannot create shop accounts (shops are made in the desktop app).
- The website offers no shop screens (removed on request), so the server's shop endpoints have none there.
- Phone: no analytics alerts (they come with Priority 5); no separate PC status card (the header shows it).
- Platform: request logs and latency cover assistant calls only, not every request; phones are not listed (the
  online service does not know them).
- Desktop: "assistant use" is this shop's share; the business total is on Assistant access.

## Priority 5
- Analytics: no nightly batch (worked out when the screen or the phone asks, then stored for the day); no unit
  conversions to account for (the app has none); the assistant cannot explain an analytics figure; no draft order
  made from a suggestion; managers cannot be given access (owner only, as decided).
- Analytics on the web: none (no owner web dashboard). The phone shows restock advice only.
- Setup wizard: "custom database" means your own lists and fields, not a separate database server.
- Tutorials and the analytics, setup and describe screens are in English only.
- AI schema builder: suggestions only add new lists; adding fields to an existing list is not offered.

## Priority 6: paper ledger
- **No reader that handles Urdu handwriting.** None that is compact and offline was found. The app uses Tesseract
  only if it is installed; the installer does not include it, it is made for print, and it was not run here. In
  practice the Owner types the entries beside the picture.
- Running balances on the page are not read; entries map to customer udhaar only, not to custom lists.
- Pictures are not straightened or cropped; PDF is not accepted. Backups made from the app do not include the
  pictures (the "move this shop" package covers uploaded files, not the ledger folder).
- Photographing from the Android app is untried (the browser version of the phone screen works).

## Priority 7: WhatsApp
- Never sent through a real WhatsApp account; tried against a local stand-in only.
- The Owner must create four templates in Meta, with the body text exactly as shown.
- No delivery or read receipts (that needs a public web hook), no incoming messages, no automatic reminders.
- Messages are only sent while the computer is online; nothing retries by itself.
- "Order confirmation" is a purchase order sent to a supplier; the app has no customer orders.
- The token is protected for this Windows user only: enter it again after moving the shop to another computer.
- Screens are in English; the templates may be in any language the Owner creates.

## Elsewhere in the feature list
- Urdu / right-to-left: the language setting changes nothing (A20).
- Coupons and branches (A15.1, A15.3): not to be built without approval.

# Asked for in the priorities, not working yet

Source of the asks: `TASKS.md`. Remove a line when it works in the running app. What was never checked is in
`STATE.md` under UNVERIFIED.

## Priority 1: agent
- Covers: editing existing records (other than price), custom-list records, adding fields, income, supplier
  payments, purchase orders and the cash drawer. For the money ones it only shows where to click.
- Screen explanations are in English only.
- Punjabi and Pashto wording not checked by a speaker; the action summary inside a reply stays English.
- Speech recognition and the model are not streamed, so speech does not start within the first sentence.
- Phone pairing cannot be revoked from the web (owners have no web account).
- A typed pairing code works only on the same network; away from it the QR code is needed.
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
- The website still has the old platform console and AI log pages beside the new platform page.
- Phone: no analytics alerts (they come with Priority 5); no separate PC status card (the header shows it).
- Platform: request logs and latency cover assistant calls only, not every request; phones are not listed (the
  online service does not know them).
- Desktop: "assistant use" is this shop's share; the business total is on Assistant access.

## Priority 5
- No analytics (A25), no setup wizard or tutorials (A17), no AI-assisted schema builder (A19).

## Priority 6 and 7
- No Urdu ledger OCR; no WhatsApp.

## Elsewhere in the feature list
- Urdu / right-to-left: the language setting changes nothing (A20).
- Coupons and branches (A15.1, A15.3): not to be built without approval.

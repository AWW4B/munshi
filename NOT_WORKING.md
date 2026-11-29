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
- Reports: product performance ranks by revenue only; no sales export screen.
- New Priority 2 screens have no Urdu text.
- External POS screen does nothing useful in the desktop app.
- The website's marketing text still describes the old online product.

## Priority 3: security
- Ranks are owner, manager, cashier, platform admin. No Business Owner above Shop Owner, no Developer or Tester,
  and the create-only-below-your-rank rule is not enforced everywhere.
- The AI key is stored in the database in plain text; external database passwords are only encoded.
- The app's sign-in token is a plain file.
- The assistant's log keeps the first 200 characters of each question.
- Payment on a past sale, sales return and direct purchase from the old forms may send no idempotency key.

## Priority 4: dashboards
- Desktop: no per-role cards (expected cash, payables, agent cost, phones, last backup, connection).
- Phone: only a first role summary.
- Web: no dashboards; platform views not rebuilt.

## Priority 5
- No analytics (A25), no setup wizard or tutorials (A17), no AI-assisted schema builder (A19).

## Priority 6 and 7
- No Urdu ledger OCR; no WhatsApp.

## Elsewhere in the feature list
- Urdu / right-to-left: the language setting changes nothing (A20).
- Coupons and branches (A15.1, A15.3): not to be built without approval.

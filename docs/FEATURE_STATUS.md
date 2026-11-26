# Appendix A feature status (Phase 0.5)

Static mapping of the working tree, 2026-11-25. **Nothing here is Verified Complete**: no feature has had its live click-through yet. Full rows with file:line evidence:
- [audit/features-A4-A12.md](audit/features-A4-A12.md) — 41 rows: Implemented 3, Partially 25, Missing 13
- [audit/features-A13-A25.md](audit/features-A13-A25.md) — 35 rows: Implemented 6, Partially 20, Needs Improvement 1, Missing 8

## Implemented (code path for all three test cases; still needs the live check)
5.1 remote connectivity and relay · 5.2 QR pairing · 6.1 owner remote access · 16.2 agent actions through the same services · 16.4 explaining figures · 16.5 security actions guided, not done · 16.6 deterministic-first, no local LLM · 16.7 per-user context · 16.9 four languages.

## Missing
- **POS core (AWW-29):** 7.3 discounts/tax, 7.6 receipts/printing, 8.1 products and categories, 8.2 identifiers/images, 8.3 prices and variants, 9.1 supplier profiles, 9.2 purchase orders, 9.5 purchase returns, 10.4 customer returns.
- **Money:** 11.2 cash drawer, 11.3 refunds and reconciliation, 12.2 additional income, 12.4 profit and loss, 13.4 payment reports, 14.3 shifts.
- **Onboarding:** 17.2 tutorials.
- **Analytics:** 25.1 forecasting, 25.2 reorder suggestions, 25.3 margin insights.
- **Audit-only, absent:** 15.1 coupons, 15.3 multi-branch.

## Partially implemented — the biggest gaps
- 7.1/7.2 search and cart exist only through dictation and the Stock page; no barcode, no cart UI.
- 7.4 one payment method per entry, not stored; no split payments. 7.5 no hold/resume list. 7.7 undo only, no refunds or exchanges.
- 8.5 sales do not deduct stock; 8.6 the stock_moves ledger is never shown; 8.7 no reorder level setting, no valuation.
- 9.4 no supplier balance. 10.1 customers only created implicitly. 10.3 credit limit not enforced at sale time.
- 12.1 no expense categories. 12.3 no cash/bank balance, no payables.
- 13.x reports: no weekly/custom range, no stock value, no supplier ledger, no expense categories.
- 14.1 role change for existing users missing. 14.2 audit has no old/new values. 14.4 no restore.
- 15.2 offline: local functions work, but there is no outbound queue for writes made while offline.
- 16.1 no "which Ali?" disambiguation. 16.3 opening a report by name fails. 16.8 no cache of intents/results.
- 17.1 a checklist, not a resumable wizard. 19.1 no relations or constraints in the schema builder.
- 4.1 the Core DB also holds conversation memory (memory_items, threads), which is more than identity metadata.
- 4.2 case 3: the console shows customer text (AWW-16).
- 6.3 a cashier ("salesman") can read every financial report; no written permission matrix (6.2).

# Permission matrix (PRD 6.2, 6.3, 14.1, A22)

Enforced on the server. Source of truth in code: `cloud/munshi_cloud/permissions.py` plus each route's role list. The screens only hide what a role may not do. Checked through the real HTTP API in `cloud/tests/test_permissions.py`.

Roles in code → PRD: `owner` = Owner · `accountant` = Admin / Manager · `salesman` = Cashier · `viewer` = Read-only (extra role). `staff` / `admin` are Systoso platform accounts: no shop records.

| What | Owner | Manager | Cashier | Read-only |
|---|---|---|---|---|
| Record, confirm, undo own sales / payments / entries | yes | yes | yes | – |
| See everyone's entries, daybook totals, POS rows | yes | yes | own entries only | yes |
| Sales reports, shop totals, money owed in all | yes | yes | – | yes |
| Purchases and expenses lists | yes | yes | – | yes |
| Customers and a customer's ledger | yes | yes | yes | yes |
| Products and stock levels | yes | yes | yes | yes |
| Correct a stock count | yes | yes | – | – |
| Scan khata pages, add rows to a Records table | yes | yes | yes | – |
| Create or change Records tables (incl. from a scan) | yes | yes | – | – |
| Bring in files (bulk import), download tables as CSV | yes | yes | – | – |
| Archive, restore, delete tables; backup | yes | – | – | – |
| Approve entries over the limit; credit limits; PIN | yes | – | – | – |
| Shop settings (change) | yes | – | – | – |
| Team list, invite people | yes | – | – | – |
| Plan and usage | yes | – | – | – |
| Connections status | yes | yes | – | – |
| Activity log | everyone's | own | own | own |
| Data setup (POS source, mapping, AI table access, glossary, example queries, link) | yes | – | – | – |
| Phones: pair, pause, remove | owner on the shop computer | – | – | – |
| Request AI access | yes | – | – | – |
| Export or delete all data | yes | – | – | – |

## Assistant
It obeys the same table. A cashier may ask about stock, expiry and customer balances only; shop-wide figures, purchases, expenses and free-form POS queries are refused before anything is looked up. A role that cannot record entries gets no draft.

## Not covered yet
- Per-user configurable permissions (PRD 6.2 "configurable"): the roles are fixed.
- Changing an existing member's role and deactivating them from the Team screen (14.1 case 3, 6.5 case 3): no control yet.
- The AI assistant's on-screen actions are limited by `agent_actions.py` roles; a live check with the real model is still to do.

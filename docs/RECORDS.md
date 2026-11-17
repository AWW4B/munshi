# Records: the shop's own tables, inside the app

Everything is done in the Munshi app (desktop window or a paired phone, under **Records**). There are no separate tools, scripts or
schema files. An owner who has never designed a table answers a few questions and Munshi proposes one.

## Decisions

| Question | Decision | Why |
|---|---|---|
| Where do the tables live? | In the shop's own encrypted database (SQLCipher, key sealed to the shop computer) in the shop server's folder. | The shop's records stay on the shop's computer (decision U5). The desktop and paired phones reach them through the shop server, so there is one copy and no syncing. |
| What about Munshi's online service? | It never holds these tables. Without a shop server, Records answers "lives on the shop computer". | Same reason. Remote access will go through the relay, not a copy. |
| Who may do what? | Everyone reads. Owner, accountant and salesman add and edit rows. Owner and accountant design, import and delete rows. The owner archives tables and downloads backups. | Matches the roles the rest of the app uses for entries. |
| How are tables stored? | Each table is a real SQLite table with generated names (`ct_…`, `c_…`). What people type are only labels. | No SQL injection through names, and names can be in Urdu. |
| Can a table change later? | Yes: add columns, rename table and columns, hide columns, describe. Hidden columns and archived tables keep their data. | First tables rarely fit at once. Change must never lose data. |
| Value kinds | Text, whole number, number, amount (Rs), date, yes/no, one of a few options. | Enough for shop records, and every kind validates on entry and import. |
| Limits | 50 tables, 40 columns, 500,000 rows per table, 5 MB / 50,000 rows per import. | Keep a shop computer responsive. They are in `custom.py`. |
| Recovery | The recovery key is shown once on the desktop home page after setup, and the owner confirms they wrote it down. Owners can download a `.munshibak` backup from Records. | A backup opens only with that key. Munshi never stores it. |

## Three ways to start

1. **Build it with Munshi** (recommended). Munshi asks what the owner keeps track of, one short question at a time, then proposes a table.
   - **With an AI model configured:** a free conversation in the owner's language (English, Urdu or Roman Urdu), at most 4 questions, then a proposal.
   - **Without one, or if the model fails:** a guided interview. Ready-made tables (udhaar book, medicines and expiry, suppliers, expenses, staff and pay, customer orders) take one extra question about what else is written. "Something else" asks for a name and the things written each time, and the kind of each value is guessed from its name.
   - Every proposal is checked on the server before the owner sees it: known kinds, unique names, real options, no made-up id columns.
2. **Start from a file.** A CSV, for example saved from Excel. The headings become columns, and their kinds are guessed from the first 50 rows (dates, amounts, whole numbers, yes/no, a few repeated options). The owner checks the proposal. The table is created and the rows come in only if every row is valid; otherwise the bad rows are listed.
3. **Set it up myself.** Name the table and its columns.

In all three the owner edits the proposal (names, kinds, required, options, add or remove columns) before anything is created.

## Living with a table

- A new table shows a note for its first 3 weeks: use it, and change it when something is missing. Munshi also says this when it
  proposes a table, because a first design usually needs a few weeks of real use before it fits.
- **Improve with Munshi** on a table asks what is missing and proposes columns to add (or renames). The owner ticks what to apply.
- **Change columns:** rename, hide, add. **Bring in rows from a file.** **Download as CSV** (spreadsheet formulas are neutralised).
- When one device adds or changes a row, the others refresh (the `records` change hint, see `docs/DESKTOP_HUB.md`).

## Code

`cloud/munshi_cloud/records.py` (routes and roles), `table_designer.py` (interview, templates, type guessing, checks),
`agent/munshi_agent/localdb/custom.py` (the tables themselves), `static/app/desktop/views/records.js` (the screens). Tests:
`cloud/tests/test_records.py` (built with Munshi and improved later, from a file, roles, a model's proposal checked, the recovery key).

## Not done yet

- Asking the assistant questions about these tables ("how much udhaar is outstanding?"). The tables are typed and labelled, so this is
  the next step.
- The guided interview's fixed sentences are translated. Its sentence listing a template's columns is English with the column names.
- Bringing back a hidden column or an archived table from the app (the data is kept; the API can restore a table).
- Restoring a backup from the app (it is done with the recovery key by `munshi_agent.localdb.backup.restore_backup`).

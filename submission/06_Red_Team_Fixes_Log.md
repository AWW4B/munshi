# Red-team fixes log

**No notes, recording or message from the red-team critique class were found in the repository or project notes. `[NEEDS CONFIRMATION]` Please paste the actual critique so the table can name the real people and issues.** Nothing below is attributed to the red team.

What the project did record is its own security and quality audit, done 2026-11-29 (see `STATE.md`, "Security"). These are real fixes and are listed as internal findings:

| Issue identified | Who identified it | What we fixed / Why we didn't |
|---|---|---|
| A manager or owner could create or edit accounts of equal or higher rank | Internal audit, 2026-11-29 (`STATE.md`) | Fixed: only ranks below your own can be created, edited or switched off. Rules in `universapos/PERMISSIONS.md`. |
| Platform accounts could open any shop's data | Internal audit, 2026-11-29 | Fixed: the "enter a shop" feature was removed; the platform AI log holds no question text. |
| Expense, stock change and sale return could be saved twice by a repeated request | Internal audit, 2026-11-29 | Fixed: each saves once (request keys), with tests in `universapos/tests/test_sales_integrity.py`. |
| One shop could possibly see another's data | Internal audit, 2026-11-29 | Checked: 171 requests from a second shop saw and changed nothing of the first. |
| Purchases, recycle bin and external databases were open to roles that should not see them | Internal audit, 2026-11-29 | Fixed: closed to those roles. |
| Sign-in showed shop names or account details to someone without the password | Internal audit (0.8.0 notes) | Fixed in 0.8.0. |
| Online-service token and phone keys are stored unencrypted in the shop's data folder | Internal audit | **Not fixed.** Listed in `NOT_WORKING.md`; needs an operating-system key store. |
| Refused requests and failed sign-ins of unknown users are not in the audit log; the sign-in lock resets on restart | Internal audit | **Not fixed.** Listed in `NOT_WORKING.md`. |
| Roman Urdu wording has not been read by another Urdu speaker | Team note (`NOT_WORKING.md`) | **Not fixed.** Needs an Urdu speaker to review; the most important open risk for our users. |
| Screen labels and buttons are still English | Team note (`NOT_WORKING.md`) | **Not fixed.** The assistant explains them in Roman Urdu instead. |

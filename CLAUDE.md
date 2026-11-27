# Module: pos-ai

Question-to-SQL engine used by the shop server.

Work only inside this module unless the task changes something it shares with another one (see `CLAUDE.md` on `main`).

- The model never words or computes figures: code formats results.
- Stored dates are shop-local time.

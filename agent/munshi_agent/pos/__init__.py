"""The shop-PC POS agent: answers questions about whatever POS database the shop has, on the shop's own computer.

Built from the agent in pos-agent.zip, reshaped to fit Munshi:

  profile.py   reads any local SQLite database's structure into a normalized schema profile (metadata only)
  concepts.py  the canonical things a shop has -- sales, sale lines, products, stock, customers, payments ...
  mapping.py   links each concept to the shop's real tables and columns, suggested with a confidence per field
  derive.py    turns a confirmed mapping into the read-only SQL behind each catalog dataset
  compiler.py  wraps that SQL with a validated query spec (filters, grouping, limits)
  executor.py  runs it read-only, against only the tables and columns the mapping names
  scan.py      finds candidate POS databases on the computer (from the zip)
  rag.py       hybrid retrieval over the schema profile, for free-text questions (from the zip)
  nl2sql.py    question -> one read-only SELECT, written by the model through the cloud proxy (from the zip)
  agent.py     PosAgent: the one object the shop server (hub) holds

Nothing here holds an API key. The model is reached through the Munshi cloud's AI proxy with the shop's enrolled
agent token, and the fixed screens (stock, reports, today, daybook, customers) never call the model at all.

No POS is special-cased in code. The shop's own Munshi database is one mapping template, NexoPOS is another, and
any other SQLite POS gets a suggested mapping the owner confirms.
"""

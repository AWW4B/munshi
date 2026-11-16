# Permission-based local POS agent

Run this agent **on the customer's POS computer**. The setup screen listens only
on `127.0.0.1`. Its private URL is printed in the terminal. Nothing is scanned
when the agent starts or when the screen opens.

## Start locally

From this repository's configured Python environment:

```bash
.venv/bin/python -m munshi_agent discover --home .dev/pos-connector --port 8765
```

On Windows, use `.venv\Scripts\python` instead. For a separate installation,
install the local `protocol` and `agent` packages with Python 3.11 or newer:

```bash
python -m pip install ./protocol ./agent
python -m munshi_agent discover
```

Open the **complete private URL** printed by the command on that computer.
The browser remembers the access token for that tab and removes it from the URL.
Keep the screen open for incoming cloud query approvals. Stop with Ctrl+C.
This is a Python distribution, not yet a signed Windows installer.

## What the customer approves

Each action first produces a review card. Only **Allow once** executes the exact
reviewed operation. Deny, expiry (60 seconds), reuse, and cancellation do not grant
access. There is no blanket approval or automatic approval mode.

1. Search a chosen POS folder for source/database filenames. The scan is bounded
   to 5,000 entries and six directory levels. Hidden files, dependency folders and
   links are skipped. Search results explicitly report truncation.
2. Optionally inspect selected source files, up to 32 KB each. Local structural
   hints identify tables, classes, functions and database engines. Source is never
   executed or uploaded. This does not claim to understand an entire application.
3. Open one selected SQLite database read-only and check its format.
4. Read schema metadata: tables, column names/types, primary/foreign keys, indexes.
   Views, virtual tables and internal tables are excluded. No records are read.
5. Optionally inspect up to three masked sample rows, or count rows, from one
   explicitly selected table. Each is a separate approval. Sample masking is a
   conservative name-based heuristic, not a guarantee for every custom PII field;
   samples remain local and are never passed to the mapping model.
6. Suggest mappings locally, or separately approve sending schema metadata to
   the configured AI provider. No rows, source contents, database paths or
   database credentials are included in that model request.
7. Review/edit the mappings and approve saving `adapter.json` locally.
8. Approve each test query. Results appear in the local screen.
9. Approve enrollment and the outward connection to Munshi. Every cloud query
   needs another local approval, showing its fields/filters and destination.

"Stop & clear permissions" disconnects the cloud, cancels pending approvals and
clears current access. The saved adapter stays on disk; loading it later requires
fresh consent, as does every subsequent query. Current operations are bounded;
stopping waits for an already-approved operation to finish. The local audit file
contains actions, timestamps, outcomes and scope hashes, not records or secrets.

## Using it with Ask AI

The owner enables **Add your records → Connect existing POS → Allow schema
discovery** in Munshi. A Munshi administrator generates a one-time enrollment
code for that shop. In the local setup screen, save a reviewed adapter, enter the
Munshi server URL and code, approve enrollment, then approve connecting.

The existing cloud interpreter turns the question into a structured query.
The agent validates that query against the approved mapping, asks the person on
the POS computer, and runs a parameterized SELECT after approval. Only approved
rows return to Munshi, where its existing answer/AI pipeline handles them.
The POS does not need an inbound port or a public database address.

Discovered adapters require the local screen for cloud queries; starting them as
an unattended agent/service does not bypass approval. Existing fixed NexoPOS
agents retain their existing behavior. Interactive agents reject automatic
software updates. Cloud owner permission is checked on connection and each query;
revoking it disconnects interactive agents and cancels pending requests.

## Optional mapping AI settings

Use environment variables, or pass an explicit local file:

```bash
.venv/bin/python -m munshi_agent discover --home .dev/pos-connector --env-file .env
```

The mapping client accepts an OpenAI-compatible Chat Completions endpoint:

```dotenv
MUNSHI_DISCOVERY_BASE_URL=https://your-provider.example/v1
MUNSHI_DISCOVERY_MODEL=your-model-id
MUNSHI_DISCOVERY_API_KEY=your-key
```

If those are omitted, it reuses `MUNSHI_LLM_BASE_URL`, `MUNSHI_LLM_MODEL` and
`OPENAI_API_KEY` for an OpenAI-compatible `MUNSHI_LLM_PROVIDER=openai` configuration.
The model must support JSON-object responses and `max_completion_tokens`.
Endpoint/model are shown before approval; the key is never sent to the browser.
HTTP is allowed only for a loopback provider; external endpoints require HTTPS.
No redirects are followed. API usage is shown in the local screen for the current
session; it is not combined with cloud usage. Missing provider token counts are
shown as unknown. Local suggestions do not call a model or require a key.

## Supported mappings and limits

This first discovery connector executes **SQLite** queries. Other database files
can appear as candidates, but MySQL, PostgreSQL, SQL Server, Access and encrypted
SQLite require additional connectors. Source inspection offers hints; a database
on a separate server cannot be found solely by searching local files.

Each logical dataset maps columns from **one ordinary table**. For example:

```json
{
  "customer_balances": {
    "table": "clients",
    "columns": {"customer_name": "full_name", "balance_due": "balance"}
  },
  "stock": {
    "table": "inventory",
    "columns": {"product_name": "title", "quantity": "current_qty"}
  }
}
```

Only mapped fields may be selected, filtered, grouped or aggregated. Unmapped
fields fail explicitly; they are never replaced with invented zeroes. The current
logical catalog uses PKR and ISO dates. The reviewer must check row semantics
(e.g. completed sales only), amount units and dates. Joins, computed balances,
status filters, currency conversion and multi-table adapters need developer
review; they are not generated by this version. The existing NexoPOS adapter
still supports its reviewed multi-table queries.

Queries recheck the schema fingerprint and database file identity. A schema or
file replacement requires reinspection. Database reads use SQLite `mode=ro`,
`query_only`, disabled trusted schema, a table/column/function authorizer, bounded
results and a progress deadline. Neither model output nor saved mappings accept
raw SQL. DB files are never modified.

## Fictional demo

Choose a new directory (the generator refuses an existing one):

```bash
.venv/bin/python agent/examples/create_demo.py .dev/discovery-demo-pos
.venv/bin/python -m munshi_agent discover --home .dev/discovery-demo-agent
```

Search the absolute path of `.dev/discovery-demo-pos`, open `demo-pos.sqlite`,
inspect schema, suggest locally, review/save and query. Expected customer balances:
Demo Ayesha 1,250; Demo Bilal 800; Demo Sana 0. Their total is 2,050.

Automated tests use fresh dummy databases, a fake mapping API and a real local
WebSocket between cloud and agent. No real customer folder is scanned and no
paid external model call is needed for these tests.

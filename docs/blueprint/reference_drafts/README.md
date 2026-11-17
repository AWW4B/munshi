# Reference drafts: untested and not wired in

These modules were written during planning, before the work was switched to planning-only. They are **not part of the application**:
- nothing imports them;
- they were never run;
- `cloud/munshi_cloud/` is unchanged from commit `89c8281`.

The implementer may copy them into `cloud/munshi_cloud/` as the starting point of the named tasks. When doing so, they **must** apply the corrections in `../03_SPECIFICATIONS.md` §1.4, and test them as `../04_TASKS.md` specifies.

| Draft | Task | State and known gaps |
|---|---|---|
| `aiconfig.py` | AI-01 | Complete config loader with secret-safe `describe()`. Missing: `MODEL_CAPS`, `reasoning_effort`, `compaction_max_tokens`, TTS routes. |
| `llm.py` | AI-02 | OpenAI and Anthropic streaming adapters, retries, TTFT and usage, `Trace`/`CallRecord`, token estimate. Missing: caps handling, logprobs, JSON-decode-in-stream handling, the log redaction filter. |
| `telemetry.py` | AI-03 | Schema, redaction, record, purge, aggregates. Calls `store.extend()`, which does not exist until BE-01. |
| `language.py` | AI-04 | Deterministic detection and `combine()`. Lexicons need native-speaker review (D5). |
| `interpreter.py` | AI-04 | System prompt, strict schemas, `to_interpretation`, composer with placeholder templates, `rephrase`. Move the prompts to `prompts/*.txt`. |
| `assistant.py` | AI-05 | Full pipeline, gate, confirm/correct flow, background triggers, draft read-back. Missing: the reply-language order (§1.4.6) and the logprob-based confidence. |
| `memory/store.py` | AI-06 | All layers' tables and operations. Replace the token-overlap similarity in retrieval with FTS5 (§1.4.1); keep Jaccard for dedup. |
| `memory/manager.py` | AI-06 | Context builder, triggers, supervised `apply()`, feedback, human-in-the-loop. Switch scoring to FTS5 bm25. |
| `memory/compaction.py` | AI-06 | Trigger, structured summary, preservation guard, coverage, retries, backoff, extractive fallback. Add the `MAX_TOKENS` cap. |
| `speech.py` | AI-07 | xAI, OpenAI and Azure STT/TTS adapters. Apply the §1.4.4 changes: routes, `gpt-transcribe`, removing undocumented `logprobs`, OpenAI TTS marked deprecated. |
| `shopdata.py` | BE-03, BE-07, BE-08, BE-10 | Settings matching the settings screen, PIN, entries, approvals, credit limits, reminders, opt-outs, invites, stock adjustments, CSV import. **Adapt the import output to the F26 shapes.** |
| `messaging.py` | BE-06 | Meta and Twilio adapters, webhook verification and parsing, phone normalisation. Add template listing for `/api/connections`. |

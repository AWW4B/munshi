"""The conversation pipeline behind /api/ask: from words (typed or spoken) to an answer in the owner's language.

  1. Speech to text (when audio is sent), keeping the provider's measured confidence.
  2. Language identification: deterministic first, then reconciled with the model's reading.
  3. Memory: the manager's context package (no model call) plus this thread's recent turns.
  4. Understanding: a catalogue fast path (no model) for the common questions, otherwise one interpreter call.
  5. Confidence policy: below a threshold, ask "did you mean ...?" in the owner's language and wait.
  6. Action: look up records through the shop agent, draft an entry for read-back, or reply.
  7. Answer: figures written by code. Wording in the owner's language with placeholders filled by code.
  8. Bookkeeping: thread messages, session memory, the request log. Then, in the background and only when
     triggered: the memory manager (Instance 1) and the compaction engine (Instance 2).
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import secrets
import time
from dataclasses import dataclass, field

from munshi_protocol import SpecError, validate_spec

from . import answers, catalogue
from .aiconfig import AIConfig
from .gateway import AgentError, AgentHub, AgentUnavailable
from .interpreter import SYSTEM_PROMPT, Composer, Interpretation, Interpreter
from .language import combine, detect
from .llm import LLMClient, LLMError, LLMNotConfigured, LLMUnavailable, Trace, estimate_tokens
from .memory import CompactionEngine, MemoryManager, MemoryStore
from .memory.compaction import HARD_LIMIT
from .memory.manager import safe_run
from .shopdata import ENTRY_LABELS, ShopData
from .speech import SpeechError, SpeechService
from .store import Store
from .telemetry import Telemetry, new_request_id, session_ref

log = logging.getLogger("munshi.assistant")

CONFIRM_PROMPT = {
    "ur": "کیا آپ یہ پوچھ رہے ہیں: «{x}»؟",
    "ur_roman": "Kya aap yeh keh rahe hain: “{x}”?",
    "en": "Did you mean: “{x}”?",
    "pa": "کی تسی ایہ آکھ رہے او: «{x}»؟",
    "ps": "ایا تاسو دا وایئ: «{x}»؟",
}
HELP = {
    "ur": "میں آپ کی دکان کے ریکارڈ سے جواب دیتا ہوں۔ مثلاً پوچھیں: آج کی بکری، کس نے پچاس ہزار سے زیادہ دینا ہے، کم اسٹاک۔",
    "ur_roman": "Main aap ki dukaan ke record se jawab deta hoon. Maslan poochein: aaj ki bikri, kis ne 50 hazaar se zyada dena hai, low stock.",
    "en": "I answer from your shop records. Try: sales today, who owes me more than 50,000, low stock.",
    "pa": "میں تہاڈی دکان دے ریکارڈ توں جواب دیندا ہاں۔ پچھو: اج دی وکری، کنہے پنجاہ ہزار توں ودھ دینا اے۔",
    "ps": "زه ستاسو د دوکان له ریکارډ څخه ځواب درکوم. وپوښتئ: د نن خرڅلاو، چا ته له پنځوس زره زیات پور دی.",
}
OFFLINE = {
    "ur": "آپ کا دکان والا کمپیوٹر آف لائن ہے۔ اسے آن کر کے انٹرنیٹ سے جوڑیں۔",
    "en": "Your shop computer is offline. Make sure it is on and connected to the internet.",
    "pa": "تہاڈا دکان والا کمپیوٹر آف لائن اے۔",
    "ps": "ستاسو د دوکان کمپیوټر آفلاین دی.",
}
SAVE_QUESTION = {"ur": "محفوظ کر دوں؟", "ur_roman": "Save kar doon?", "en": "Shall I save it?", "pa": "سانبھ دیاں؟", "ps": "ثبت یې کړم؟"}
KIND_WORDS = {
    "en": ENTRY_LABELS,
    "ur": {"sale": "فروخت", "payment_received": "وصولی", "purchase": "خریداری", "payment_made": "ادائیگی", "expense": "خرچہ"},
    "pa": {"sale": "وکری", "payment_received": "وصولی", "purchase": "خریداری", "payment_made": "ادائیگی", "expense": "خرچہ"},
    "ps": {"sale": "خرڅلاو", "payment_received": "ترلاسه پیسې", "purchase": "پېرود", "payment_made": "ورکړه", "expense": "لګښت"},
}


@dataclass
class Assessment:
    confirm: bool
    reasons: list[str] = field(default_factory=list)


def assess(policy, *, stt: float | None, language: float, interpretation: float, translation: float, lang: str, intent: str,
           source: str) -> Assessment:
    """The human-in-the-loop gate. Only consequential intents (looking up records, recording entries) are gated.
    Small talk is never interrupted, and a vetted catalogue match is trusted more than a model's guess."""
    reasons = []
    if stt is not None and stt < policy.stt_min:
        reasons.append("transcription")
    if intent in {"query", "entry"}:
        if language < policy.language_min:
            reasons.append("language")
        if source == "model" and interpretation < policy.interpretation_min:
            reasons.append("interpretation")
        if source == "model" and lang != "en" and translation < policy.translation_min:
            reasons.append("translation")
    return Assessment(bool(reasons), reasons)


def _variant(lang: str, romanized: bool) -> str:
    return "ur_roman" if lang == "ur" and romanized else lang


class Assistant:
    def __init__(self, *, store: Store, hub: AgentHub, config: AIConfig, primary: LLMClient, manager_llm: LLMClient, compaction_llm: LLMClient,
                 speech: SpeechService, telemetry: Telemetry, shop: ShopData):
        self.store, self.hub, self.config, self.speech, self.telemetry, self.shop = store, hub, config, speech, telemetry, shop
        self.primary = primary
        self.interpreter = Interpreter(primary)
        self.composer = Composer(primary)
        self.memory = MemoryStore(store)
        self.manager = MemoryManager(self.memory, manager_llm, config.memory)
        self.compaction = CompactionEngine(self.memory, compaction_llm, config.memory, config.primary,
                                           primary_system_tokens=estimate_tokens(SYSTEM_PROMPT))
        self._background: set[asyncio.Task] = set()

    # ------------------------------------------------------------------ entry point
    async def handle(self, *, user: dict, token: str | None, tenant: dict, shop: dict, text: str | None = None, audio: bytes | None = None,
                     audio_type: str = "", client_stt_confidence: float | None = None, client_language: str | None = None,
                     thread_id: str | None = None, confirm_token: str | None = None, confirm: bool | None = None, channel: str = "text") -> dict:
        trace, request_id, started = Trace(), new_request_id(), time.perf_counter()
        sref = session_ref(token)
        thread = self.memory.open_thread(tenant["id"], user["id"], thread_id)
        log_fields: dict = {"tenant_id": tenant["id"], "user_id": user["id"], "session_ref": sref, "thread_id": thread["id"], "channel": channel}
        stt_conf, transcript = None, None

        def finish(response: dict, status: str, **extra) -> dict:
            log_fields.update(extra)
            log_fields.setdefault("output", response.get("answer"))
            log_fields["status"] = status
            log_fields["total_ms"] = int((time.perf_counter() - started) * 1000)
            try:
                self.telemetry.record(request_id, trace, **log_fields)
            except Exception:  # noqa: BLE001 - logging must never break an answer
                log.exception("request log failed")
            response.update(request_id=request_id, thread_id=thread["id"])
            return response

        # 1. Speech to text
        if audio is not None:
            channel = log_fields["channel"] = "voice"
            try:
                heard = await self.speech.transcribe(audio, audio_type, language=client_language or self.config.stt.language,
                                                     keyterms=_keyterms(), trace=trace)
            except SpeechError as exc:
                return finish({"kind": "message", "answer": str(exc), "speech_unavailable": True}, "error", error=str(exc)[:300])
            text, stt_conf, transcript = heard.text, heard.confidence, heard.text
            log_fields.update(transcript=transcript, stt_confidence=stt_conf)
            if not text:
                return finish({"kind": "message", "answer": _pick(HELP, self.config.default_language, False), "heard": ""}, "unsupported")
        elif client_stt_confidence:
            stt_conf = max(0.0, min(1.0, float(client_stt_confidence)))
            channel = log_fields["channel"] = "voice"
            log_fields.update(transcript=text, stt_confidence=stt_conf)
        text = (text or "").strip()
        log_fields["query"] = text

        # 2. A pending confirmation answered with Yes: run what was understood, no new interpretation.
        working = self.memory.working(thread)
        pending = working.get("pending") if working else None
        if confirm_token and pending and secrets.compare_digest(str(confirm_token), str(pending.get("token", ""))):
            self.memory.set_working(thread["id"], None)
            if confirm:
                it = Interpretation.from_json(pending["interpretation"])
                self.manager.record_feedback(user_id=user["id"], kind="confirm", request_id=pending.get("request_id"), thread_id=thread["id"],
                                             detail=it.interpretation_english, memory_used=[])
                return await self._act(it, text=pending["text"], user=user, tenant=tenant, shop=shop, thread=thread, trace=trace,
                                       finish=finish, log_fields=log_fields, romanized=pending.get("romanized", False), memory_ids=[])
            # "No, I meant ...": the new text is a correction. Mark the original request and teach the feedback loop.
            self.telemetry.mark_feedback(pending.get("request_id", ""), user["id"], "corrected", corrected=True)
            self.manager.record_feedback(user_id=user["id"], kind="correction", request_id=pending.get("request_id"), thread_id=thread["id"],
                                         detail=f"Munshi understood '{pending['interpretation'].get('interpretation_english')}' but the owner meant '{text}'",
                                         memory_used=[])
            log_fields["user_corrected"] = 1
            if not text:
                return finish({"kind": "message", "answer": _pick(HELP, pending["interpretation"].get("language", "ur"), False)}, "cancelled")

        if not text:
            return finish({"kind": "message", "answer": _pick(HELP, self.config.default_language, False)}, "unsupported")

        # 3. Language, first opinion
        guess = detect(text, self.config.default_language)
        if client_language in self.config.languages and guess.confidence < 0.5:
            guess = guess.__class__(client_language, 0.5, guess.script, guess.mixed, guess.romanized)

        # Compaction before the prompt is built when the thread has reached the hard limit (otherwise it runs after).
        if self.compaction.should_compact(thread) and self.compaction.prompt_tokens(thread) >= HARD_LIMIT * self.config.primary.window:
            await self.compaction.compact(thread, trace, manager=self.manager)
            thread = self.memory.get_thread(thread["id"])

        # 4. Memory context (deterministic retrieval)
        package = self.manager.build_context(user_id=user["id"], thread=thread, query=text, session_ref=sref)
        trace.time("memory_ms", package.elapsed_ms)
        log_fields.update(memory_used=package.item_ids, context_tokens=package.tokens)

        # 5. Understanding
        matched = catalogue.match(text)
        if matched and guess.confidence >= self.config.policy.language_min:
            it = Interpretation(language=guess.language, language_confidence=guess.confidence, intent="query", interpretation=text,
                                interpretation_english=text, interpretation_confidence=0.95, translation_confidence=1.0, action="catalogue",
                                catalogue_id=matched[0], params=matched[1], source="catalogue")
        elif self.interpreter.enabled:
            history = [{"role": m["role"], "content": m["content"]} for m in self.memory.messages(thread["id"], limit=6)]
            try:
                it = await self.interpreter.interpret(text, history=history, context=package.text, hint_language=guess.language, trace=trace)
            except LLMUnavailable as exc:
                return finish({"kind": "message", "answer": "The assistant is busy. Please try again shortly.", "retry": True, "status_code": 503},
                              "error", error=str(exc)[:300])
            except (LLMError, LLMNotConfigured) as exc:
                return finish({"kind": "message", "answer": _pick(HELP, guess.language, guess.romanized)}, "error", error=str(exc)[:300])
            it.language, it.language_confidence = combine(guess, it.language, it.language_confidence)
        elif matched:
            it = Interpretation(language=guess.language, language_confidence=guess.confidence, intent="query", interpretation=text,
                                interpretation_english=text, action="catalogue", catalogue_id=matched[0], params=matched[1], source="catalogue")
        else:
            self._log_query(tenant, shop, user, text, "llm", None, "unsupported", error="planner disabled")
            return finish({"kind": "message", "answer": _pick(HELP, guess.language, guess.romanized), "language": guess.language},
                          "unsupported", language=guess.language, language_confidence=guess.confidence)

        log_fields.update(language=it.language, language_confidence=it.language_confidence, interpretation=it.interpretation_english or it.interpretation,
                          interpretation_confidence=it.interpretation_confidence,
                          translation_confidence=it.translation_confidence if it.language != "en" else None)

        # 6. Confidence policy
        verdict = assess(self.config.policy, stt=stt_conf, language=it.language_confidence, interpretation=it.interpretation_confidence,
                         translation=it.translation_confidence, lang=it.language, intent=it.intent, source=it.source)
        if verdict.confirm:
            token_value = secrets.token_urlsafe(9)
            self.memory.set_working(thread["id"], {"pending": {"token": token_value, "interpretation": it.to_json(), "text": text,
                                                               "request_id": request_id, "romanized": guess.romanized}},
                                    ttl_minutes=self.config.memory.working_ttl_minutes)
            shown = it.interpretation or text
            question = _pick(CONFIRM_PROMPT, it.language, guess.romanized).format(x=shown)
            self.memory.add_message(thread["id"], "user", text, language=it.language, tokens=estimate_tokens(text), request_id=request_id)
            self.memory.add_message(thread["id"], "assistant", question, language=it.language, tokens=estimate_tokens(question), request_id=request_id)
            return finish({"kind": "confirm", "answer": question, "interpretation": shown, "heard": transcript or text, "confirm_token": token_value,
                           "reasons": verdict.reasons, "language": it.language,
                           "confidence": _confidences(stt_conf, it)}, "confirm", needed_confirmation=1, confirmation_reason=",".join(verdict.reasons))

        return await self._act(it, text=text, user=user, tenant=tenant, shop=shop, thread=thread, trace=trace, finish=finish,
                               log_fields=log_fields, romanized=guess.romanized, memory_ids=package.item_ids, stt_conf=stt_conf, sref=sref)

    # ------------------------------------------------------------------ actions
    async def _act(self, it: Interpretation, *, text, user, tenant, shop, thread, trace, finish, log_fields, romanized, memory_ids,
                   stt_conf=None, sref=None) -> dict:
        lang = it.language
        conf = _confidences(stt_conf, it)
        self.memory.add_message(thread["id"], "user", text, language=lang, tokens=estimate_tokens(text))

        def reply(answer: str, status: str, kind: str = "message", **extra) -> dict:
            self.memory.add_message(thread["id"], "assistant", answer, language=lang, tokens=estimate_tokens(answer))
            self._after(user, tenant, thread, text, it, sref)
            return finish({"kind": kind, "answer": answer, "language": lang, "confidence": conf, **extra}, status, route=it.source)

        if it.intent in {"chat", "memory", "clarify", "unsupported"}:
            answer = it.reply or _pick(HELP, lang, romanized)
            if _unsourced_figures(answer, text):
                answer = _pick(HELP, lang, romanized)
            return reply(answer, it.intent)

        if it.intent == "entry":
            entry = it.entry or {}
            draft = self.shop.create_draft(tenant_id=tenant["id"], shop_id=shop["id"], user_id=user["id"], kind=entry.get("kind"), party=entry.get("party", ""),
                                           lines=entry.get("items", []), amount=entry.get("amount", 0), on_credit=entry.get("on_credit", False),
                                           note=entry.get("note", ""), source="voice" if stt_conf is not None else "text", heard=text, language=lang,
                                           confidence=it.interpretation_confidence)
            spoken = draft_sentence(draft, lang, romanized)
            payload = draft_payload(draft, spoken, lang)
            return reply(spoken, "draft", kind="draft", draft=payload)

        # A question about records
        if self.store.queries_this_month(tenant["id"]) >= tenant["monthly_query_quota"]:
            return finish({"kind": "message", "answer": "Monthly question limit reached for your plan.", "status_code": 402}, "quota")
        model = None if it.source == "catalogue" else self.primary.model
        try:
            spec = catalogue.build(it.catalogue_id, it.params or {}) if it.action == "catalogue" else it.spec
            spec = validate_spec(spec)
        except SpecError as exc:
            self._log_query(tenant, shop, user, text, it.source, model, "rejected", error=str(exc)[:500])
            return reply(f"{_pick(HELP, lang, romanized)}", "rejected")
        output_types = spec.pop("output_types")
        try:
            result = await self.hub.query(shop["id"], spec)
        except AgentUnavailable:
            self._log_query(tenant, shop, user, text, it.source, model, "offline", spec=spec)
            return finish({"kind": "message", "answer": _pick(OFFLINE, lang, False), "status_code": 503, "offline": True}, "offline")
        except AgentError as exc:
            self._log_query(tenant, shop, user, text, it.source, model, "error", spec=spec, error=f"{exc.code}: {exc}"[:500])
            return finish({"kind": "message", "answer": str(exc), "status_code": 502}, "error", error=str(exc)[:300])
        rows = answers.normalise_rows(result["rows"], output_types)
        self._log_query(tenant, shop, user, text, it.source, model, "ok", spec=spec, row_count=len(rows), elapsed_ms=result.get("elapsed_ms"))
        answer, written_by = await self.composer.compose(language=lang, question=text, columns=result["columns"], types=output_types, rows=rows,
                                                         truncated=result["truncated"], trace=trace)
        return reply(answer, "ok", kind="result", columns=result["columns"], column_types=output_types, rows=rows, truncated=result["truncated"],
                     route="catalogue" if it.source == "catalogue" else "llm", written_by=written_by)

    def _log_query(self, tenant, shop, user, question, route, model, status, **extra) -> None:
        self.store.log_query(tenant_id=tenant["id"], shop_id=shop["id"], user_id=user["id"], question=question,
                             route="catalogue" if route == "catalogue" else "llm", model=model, status=status, **extra)

    # ------------------------------------------------------------------ background memory work
    def _after(self, user, tenant, thread, text, it: Interpretation, sref) -> None:
        topic = (it.interpretation_english or text)[:60]
        session = self.memory.session(sref)
        self.memory.update_session(sref, user["id"], {"language": it.language, "recent_topics": session.get("recent_topics", []) + [topic]},
                                   ttl_hours=self.config.memory.session_ttl_hours)
        fresh = self.memory.get_thread(thread["id"])
        reason = self.manager.should_run(fresh, text, user["id"]) if self.manager.llm.enabled else None
        if reason:
            self._spawn(self._run_manager(tenant["id"], user["id"], thread["id"], reason))
        if self.compaction.llm.enabled and self.compaction.should_compact(fresh):
            self._spawn(self._run_compaction(fresh))
        elif not self.compaction.llm.enabled and self.compaction.prompt_tokens(fresh) >= HARD_LIMIT * self.config.primary.window:
            self._spawn(self._run_compaction(fresh))  # model-free fallback still protects the window

    async def _run_manager(self, tenant_id, user_id, thread_id, reason) -> None:
        trace = Trace()
        await safe_run(self.manager, tenant_id=tenant_id, user_id=user_id, thread_id=thread_id, reason=reason, trace=trace)
        self.telemetry.record_background(trace)

    async def _run_compaction(self, thread) -> None:
        trace = Trace()
        try:
            await self.compaction.compact(thread, trace, manager=self.manager)
        except Exception:  # noqa: BLE001 - background work must not crash the loop
            log.exception("compaction crashed")
        self.telemetry.record_background(trace)

    def _spawn(self, coro) -> None:
        task = asyncio.get_running_loop().create_task(coro)
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    async def drain(self) -> None:
        """Wait for background memory work (tests and graceful shutdown)."""
        while self._background:
            await asyncio.gather(*list(self._background), return_exceptions=True)


# ---------------------------------------------------------------------- helpers
def _pick(table: dict, lang: str, romanized: bool) -> str:
    return table.get(_variant(lang, romanized)) or table.get(lang) or table["en"]


def _confidences(stt, it: Interpretation) -> dict:
    """Each figure labelled by where it came from, so nobody mistakes a model's self-report for a measurement."""
    return {
        "stt": {"value": stt, "source": "measured (speech provider)"} if stt is not None else None,
        "language": {"value": it.language_confidence, "source": "heuristic+model" if it.source == "model" else "heuristic"},
        "interpretation": {"value": it.interpretation_confidence, "source": "model self-report" if it.source == "model" else "catalogue rule"},
        "translation": {"value": it.translation_confidence, "source": "model self-report"} if it.language != "en" and it.source == "model" else None,
    }


_FIGURE = re.compile(r"\d[\d,.]{2,}")


def _unsourced_figures(answer: str, question: str) -> bool:
    """A chat reply must not carry figures that are not in the owner's own words (they could only be invented)."""
    said = {f.replace(",", "") for f in _FIGURE.findall(question)}
    return any(f.replace(",", "") not in said for f in _FIGURE.findall(answer))


def _money(value: float) -> str:
    return answers.format_value(value, "pkr")


def draft_sentence(draft: dict, lang: str, romanized: bool) -> str:
    """The read-back before saving. Every figure is the owner's own, formatted by code."""
    kind = KIND_WORDS.get(lang, KIND_WORDS["en"]).get(draft["kind"], draft["kind"])
    items = ", ".join(f"{_num(l.get('quantity'))} {l.get('unit', '')} {l['product']}".replace("  ", " ") for l in draft["lines"])
    party = draft["party"] or "-"
    credit = draft["on_credit"]
    if lang == "en" or (lang == "ur" and romanized):
        base = f"{ENTRY_LABELS.get(draft['kind'], draft['kind'])}{' on credit' if credit else ''}: {party}{' - ' + items if items else ''}, total {_money(draft['total'])}."
        return f"{base} {_pick(SAVE_QUESTION, lang, romanized)}"
    credit_word = {"ur": " ادھار", "pa": " ادھار", "ps": " پور"}.get(lang, "") if credit else ""
    return f"{kind}{credit_word}: {party}{' - ' + items if items else ''}، کل {_money(draft['total'])}۔ {_pick(SAVE_QUESTION, lang, romanized)}"


def draft_payload(draft: dict, spoken: str, lang: str) -> dict:
    return {"id": draft["id"], "kind": ENTRY_LABELS.get(draft["kind"], draft["kind"]), "kind_id": draft["kind"], "party": draft["party"],
            "lines": [{"product": l["product"], "quantity": l.get("quantity", 0), "unit": l.get("unit", ""), "price": l.get("price", 0)} for l in draft["lines"]],
            "total": draft["total"], "on_credit": bool(draft["on_credit"]), "spoken": spoken, "confidence": draft["confidence"], "heard": draft["heard"],
            "language": lang}


def _num(v) -> str:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return ""
    return str(int(f)) if f.is_integer() else f"{f:g}"


def _keyterms() -> list[str]:
    return ["udhaar", "bikri", "Munshi", "lakh", "hazaar", "Panadol"]


__all__ = ["Assistant", "assess", "draft_sentence"]

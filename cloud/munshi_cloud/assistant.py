"""The conversation pipeline behind /api/ask: from words (typed or spoken) to an answer in the owner's language.

  1. Speech to text (when audio is sent), keeping the provider's measured confidence.
  2. Language identification: deterministic first, then reconciled with the model's reading.
  3. Memory: the manager's context package (FTS5 retrieval, no model call) plus this thread's recent turns.
  4. Understanding: a catalogue fast path (no model) for the common questions, otherwise one interpreter call.
  5. Confidence policy: below a threshold, ask "did you mean ...?" in the owner's language and wait.
  6. Action: look up records through the shop agent, draft an entry for read-back, or reply.
  7. Answer: figures written by code. Wording in the owner's language with placeholders filled by code.
  8. Bookkeeping: thread messages, session memory, the request log. Then, in the background and only when triggered:
     the memory supervisor (Instance A) and the compaction engine (Instance B).
"""

from __future__ import annotations

import asyncio
import copy
import logging
import re
import secrets
import time
from dataclasses import dataclass, field

from munshi_protocol import SpecError, validate_spec
from munshi_protocol.spec import available_spec

from . import agent_actions, answers, catalogue
from .aiconfig import AIConfig
from .permissions import COUNTER_DATASETS, can
from .posport import AgentError, AgentUnavailable, PosPort
from .interpreter import SYSTEM_PROMPT, Composer, Interpretation, Interpreter
from .language import LanguageGuess, combine, detect
from .llm import LLMClient, LLMError, LLMNotConfigured, LLMUnavailable, Trace, current_trace, estimate_tokens
from .memory import CompactionEngine, MemoryManager, MemoryStore
from .memory.compaction import HARD_LIMIT
from .memory.manager import safe_run
from .prompts import PROMPT_VERSION
from .shopdata import ENTRY_LABELS, ShopData
from .speech import SpeechError, SpeechService
from .store import Store
from .telemetry import Telemetry, new_request_id, session_ref

log = logging.getLogger("munshi.assistant")

# Fixed sentences, in each language and (for Urdu) each script. The model never writes these, so they cannot be wrong
# about numbers, and they work with no model configured.
CONFIRM_PROMPT = {
    "ur": "کیا آپ یہ پوچھ رہے ہیں: «{x}»؟",
    "ur_roman": "Kya aap yeh keh rahe hain: “{x}”?",
    "en": "Did you mean: “{x}”?",
    "pa": "کی تسی ایہہ آکھ رہے او: «{x}»؟",
    "ps": "ایا تاسو دا وایئ: «{x}»؟",
}
HELP = {
    "ur": "میں آپ کی دکان کے ریکارڈ سے اس کا جواب نہیں نکال سکا۔ ذرا دوسرے الفاظ میں پوچھیں۔",
    "ur_roman": "Main aap ki dukaan ke record se is ka jawab nahin nikaal saka. Zara doosre alfaaz mein poochein.",
    "en": "I answer from your shop records, but I could not get this one from them. Please ask it another way.",
    "pa": "میں تہاڈی دکان دے ریکارڈ توں ایہدا جواب نئیں کڈھ سکیا۔ ہور طرح پچھو۔",
    "ps": "زه ستاسو د دوکان له ریکارډ څخه د دې ځواب ونه موندلای شوم. مهرباني وکړئ په بل ډول یې وپوښتئ.",
}
OFFLINE = {
    "ur": "آپ کا دکان والا کمپیوٹر آف لائن ہے۔ اسے آن کر کے انٹرنیٹ سے جوڑیں۔",
    "ur_roman": "Aap ka dukaan wala computer offline hai. Usay on kar ke internet se jorein.",
    "en": "Your shop computer is offline. Make sure it is on and connected to the internet.",
    "pa": "تہاڈا دکان والا کمپیوٹر آف لائن اے۔",
    "ps": "ستاسو د دوکان کمپیوټر آفلاین دی.",
}
SAVE_QUESTION = {"ur": "محفوظ کر دوں؟", "ur_roman": "Save kar doon?", "en": "Shall I save it?", "pa": "سانبھ دیاں؟", "ps": "ثبت یې کړم؟"}
KIND_WORDS = {
    "ur": {"sale": "فروخت", "payment_received": "وصولی", "purchase": "خریداری", "payment_made": "ادائیگی", "expense": "خرچہ"},
    "pa": {"sale": "وکری", "payment_received": "وصولی", "purchase": "خریداری", "payment_made": "ادائیگی", "expense": "خرچہ"},
    "ps": {"sale": "خرڅلاو", "payment_received": "ترلاسه پیسې", "purchase": "پېرود", "payment_made": "ورکړه", "expense": "لګښت"},
}
CREDIT_WORD = {"ur": " ادھار", "pa": " ادھار", "ps": " پور"}
SCREEN_TTL_S = 180
ACTION_CONFIRM = {
    "ur": "میں یہ کروں گا: «{x}»۔ کروں؟",
    "ur_roman": "Main yeh karoon ga: “{x}”. Karoon?",
    "en": "I will do this: “{x}”. Shall I go ahead?",
    "pa": "میں ایہہ کراں گا: «{x}»۔ کراں؟",
    "ps": "زه به دا وکړم: «{x}». وکړم؟",
}
ACTION_UNCLEAR = {
    "ur": "میں یہ منشی میں اس طرح نہیں کر سکا۔ ذرا دوسرے الفاظ میں بتائیں، یا بتائیں کون سا صفحہ اور کون سا بٹن۔",
    "ur_roman": "Main yeh Munshi mein is tarah nahin kar saka. Zara doosre alfaaz mein bataiye, ya batayein kaunsa page aur kaunsa button.",
    "en": "I could not work out how to do that in Munshi. Please say it another way, or tell me which page and button.",
    "pa": "میں ایہہ منشی وچ اس طرحاں نئیں کر سکیا۔ ہور طرحاں دسو۔",
    "ps": "ما دا په منشي کې دا ډول ونه کړای شو. مهرباني وکړئ بل ډول ووایاست.",
}
NOT_ALLOWED = {
    "ur": "آپ کے اکاؤنٹ کو یہ کرنے کی اجازت نہیں۔ مالک سے کہیں۔",
    "ur_roman": "Aap ke account ko yeh karne ki ijazat nahin. Malik se kahein.",
    "en": "Your account is not allowed to do this. Ask the owner.",
    "pa": "تہاڈے اکاؤنٹ نوں ایہہ کرن دی اجازت نئیں۔",
    "ps": "ستاسو حساب ته د دې اجازه نشته.",
}
NO_SCREEN = {
    "ur": "مجھے آپ کی اسکرین نظر نہیں آ رہی۔ وہ صفحہ کھولیں جس کے بارے میں پوچھنا ہے، پھر دوبارہ پوچھیں۔",
    "ur_roman": "Mujhe aap ki screen nazar nahin aa rahi. Woh page kholein jis ke baare mein poochna hai, phir dobara poochein.",
    "en": "I cannot see your screen. Open the page you mean, then ask again.",
    "pa": "مینوں تہاڈی سکرین نئیں دسدی۔ اوہ صفحہ کھولو تے فیر پچھو۔",
    "ps": "زه ستاسو سکرین نه ګورم. هغه پاڼه پرانیزئ او بیا وپوښتئ.",
}
CANCELLED = {
    "ur": "ٹھیک ہے، میں نے کچھ نہیں کیا۔ بتائیں آپ کیا چاہتے ہیں۔",
    "ur_roman": "Theek hai, maine kuch nahin kiya. Bataiye aap kya chahte hain.",
    "en": "Okay, I have not done anything. Tell me what you would like.",
    "pa": "ٹھیک اے، میں کجھ نئیں کیتا۔ دسو کی چاہندے او۔",
    "ps": "ښه، ما څه ونه کړل. ووایاست چې څه غواړئ.",
}
NOTHING_WAITING = {
    "ur": "ابھی ہاں یا نہیں کا انتظار کرنے والی کوئی بات نہیں۔ بتائیں میں کیا کروں؟",
    "ur_roman": "Abhi haan ya nahin ka intezar karne wali koi baat nahin. Bataiye main kya karoon?",
    "en": "Nothing is waiting for a yes or no. Tell me what you would like.",
    "pa": "ہالے ہاں جاں نہیں دی انتظار والی کوئی گل نئیں۔",
    "ps": "اوس د هو یا نه انتظار نشته.",
}

_YES = {"yes", "yeah", "yep", "yup", "ok", "okay", "haan", "han", "haa", "ha", "ji", "jee", "theek", "thik", "bilkul", "sahi", "zaroor", "karo", "kardo", "kar", "do", "ہاں", "جی",
        "ٹھیک", "بالکل", "صحیح", "ضرور", "کرو", "کریں", "کر", "دو", "hai", "ہے", "g", "please", "dein", "den"}
_YES_STRONG = _YES - {"hai", "ہے", "g", "please", "dein", "den", "do", "دو", "kar", "کر"}
_NO = {"no", "nope", "nahi", "nahin", "nai", "na", "cancel", "ruko", "stop", "change", "badlo", "badlein", "badlen", "tabdeel", "نہیں", "نہ", "نہی", "روکو", "منسوخ",
       "تبدیل", "بدلیں", "mat", "مت", "ji", "جی"}
_NO_STRONG = _NO - {"mat", "مت", "ji", "جی"}


def polarity(text: str, bare_ok: bool = True) -> str | None:
    """"yes" or "no" when the whole utterance is only a yes or a no in English, Roman Urdu or Urdu ("haan ji", "nahin", "theek hai"), else None."""
    words = [w for w in re.split(r"[\s.,!?؟،۔:;\-]+", (text or "").lower()) if w]
    if not words or len(words) > 4:
        return None
    if all(w in _YES for w in words) and any(w in _YES_STRONG for w in words):
        return "yes" if bare_ok or not set(words) <= {"ok", "okay"} else None
    if all(w in _NO for w in words) and any(w in _NO_STRONG for w in words):
        return "no"
    return None


# "What do these numbers mean": a question about the screen itself, so the catalogue of shop questions must not take it.
_ABOUT_SCREEN = re.compile(r"\b(numbers?|graphs?|charts?|figures|screen|page|bars?|table)\b|گراف|نمبر|اسکرین|چارٹ|صفحہ", re.I)
_ASKS_MEANING = re.compile(r"\b(kya|matlab|mean|means|meaning|show|shows|explain|samjh\w*|samajh\w*|batao|bataiye|what|describe|read)\b|کیا|مطلب|سمجھ|بتا", re.I)


def asks_about_screen(text: str) -> bool:
    return bool(_ABOUT_SCREEN.search(text) and _ASKS_MEANING.search(text))

# A transaction told in a sentence ("Rehman ko 20 carton udhaar par diye") versus a question that uses the same words
# ("kis ne 50 hazaar se zyada udhaar dena hai"). The catalogue fast path must never swallow the first kind.
_ENTRY_VERBS = re.compile(r"\b(udhaar|udhar|diye|diya|liye|liya|khareed\w*|kharid\w*|becha|bech\w*|mila|mile|wasool\w*|received|paid|payment|carton|dozen|kharcha|expense|sold|bought|sale kiya)\b", re.I)
_QUESTION = re.compile(r"\?|؟|\b(kitn[aeiy]|kya|kaun|kon|kis|who|what|how|which|show|batao|bataiye|dikhao|dikhaiye|list|zyada|more than|top|total|kul)\b|کتن|کیا|کون|کس|زیادہ|بتا|دکھا", re.I)
_HAS_NUMBER = re.compile(r"\d|\b(hazaar|hazar|lakh|sau|crore|dhai|dedh|sawa)\b|ہزار|لاکھ", re.I)


def looks_like_entry(text: str) -> bool:
    return bool(_ENTRY_VERBS.search(text) and _HAS_NUMBER.search(text) and not _QUESTION.search(text))


@dataclass
class Assessment:
    confirm: bool
    reasons: list[str] = field(default_factory=list)


def assess(policy, *, stt: float | None, language: float, interpretation: float, translation: float, lang: str, intent: str, source: str,
           voice_write: bool = False) -> Assessment:
    """The human-in-the-loop gate. Only consequential intents (looking up records, recording entries) are gated.
    Small talk is never interrupted, and a vetted catalogue match is trusted more than a model's guess."""
    reasons = []
    if stt is not None and stt < policy.stt_min:
        reasons.append("transcription")
    if intent in {"query", "entry", "action"}:
        if source == "model" and interpretation < policy.interpretation_min:
            reasons.append("interpretation")
    if voice_write:                      # anything spoken that would change the shop's data is read back and waits for a yes
        reasons.append("voice_write")
    # Which language it was only matters when something is written down: Roman Urdu is often scored as Punjabi or Hindi, and
    # stopping every plain question to ask "did you mean" left owners with no answer at all. A looked-up answer shows what it read.
    if intent == "entry":
        if language < policy.language_min:
            reasons.append("language")
        if source == "model" and lang != "en" and translation < policy.translation_min:
            reasons.append("translation")
    return Assessment(bool(reasons), reasons)


def _variant(lang: str, romanized: bool) -> str:
    return "ur_roman" if lang == "ur" and romanized else lang


def _pick(table: dict, lang: str, romanized: bool = False) -> str:
    return table.get(_variant(lang, romanized)) or table.get(lang) or table["en"]


@dataclass
class Turn:
    """Everything one request needs to carry between the pipeline's steps."""
    user: dict
    tenant: dict
    shop: dict
    thread: dict
    sref: str | None
    request_id: str = field(default_factory=new_request_id)
    trace: Trace = field(default_factory=Trace)
    started: float = field(default_factory=time.perf_counter)
    log: dict = field(default_factory=dict)
    settings: dict = field(default_factory=dict)
    stt_confidence: float | None = None
    romanized: bool = False
    memory_ids: list = field(default_factory=list)
    screen: dict | None = None
    notes: list = field(default_factory=list)

    def __post_init__(self):
        current_trace.set(self.trace)     # memory writes made while serving this request report into its trace


class Assistant:
    def __init__(self, *, store: Store, pos: PosPort, config: AIConfig, primary: LLMClient, manager_llm: LLMClient, compaction_llm: LLMClient,
                 speech: SpeechService, telemetry: Telemetry, shop: ShopData):
        self.store, self.pos, self.config, self.speech, self.telemetry, self.shop = store, pos, config, speech, telemetry, shop
        self.primary = primary
        self.interpreter = Interpreter(primary)
        self.composer = Composer(primary)
        self.memory = MemoryStore(store)
        self.manager = MemoryManager(self.memory, manager_llm, config.memory)
        self.compaction = CompactionEngine(self.memory, compaction_llm, config.memory, config.primary, primary_system_tokens=estimate_tokens(SYSTEM_PROMPT))
        self._background: set[asyncio.Task] = set()
        self._screens: dict[str, tuple[float, dict]] = {}    # the last screen each user's app described, for questions that arrive as audio

    # ------------------------------------------------------------------ the screen the app is showing
    def remember_screen(self, user_id: str, screen: dict | None) -> None:
        if screen:
            self._screens[user_id] = (time.time(), screen)
            for key in [k for k, (at, _) in self._screens.items() if time.time() - at > SCREEN_TTL_S]:
                self._screens.pop(key, None)

    def recent_screen(self, user_id: str) -> dict | None:
        held = self._screens.get(user_id)
        return held[1] if held and time.time() - held[0] <= SCREEN_TTL_S else None

    # ------------------------------------------------------------------ entry point
    async def handle(self, *, user: dict, token: str | None, tenant: dict, shop: dict, text: str | None = None, audio: bytes | None = None,
                     audio_type: str = "", client_stt_confidence: float | None = None, client_language: str | None = None,
                     thread_id: str | None = None, confirm_token: str | None = None, confirm: bool | None = None, screen: dict | None = None) -> dict:
        turn = Turn(user=user, tenant=tenant, shop=shop, sref=session_ref(token), thread=self.memory.open_thread(tenant["id"], user["id"], thread_id),
                    settings=self.shop.settings(tenant["id"]), screen=screen or self.recent_screen(user["id"]))
        self.remember_screen(user["id"], screen)
        turn.log.update(tenant_id=tenant["id"], user_id=user["id"], session_ref=turn.sref, thread_id=turn.thread["id"], channel="text",
                        prompt_version=PROMPT_VERSION, temperature=self.config.primary.temperature)
        thread = turn.thread

        # A shop computer's own tenant row carries no allowance: the Munshi server counts the questions at its AI proxy (agentproxy.py).
        if tenant["plan"] != "shop-server" and self.store.queries_this_month(tenant["id"]) >= tenant["monthly_query_quota"]:
            return self._finish(turn, {"kind": "message", "answer": "Monthly question limit reached for your plan.", "status_code": 402}, "quota")

        # 1. Speech to text
        if audio is not None:
            turn.log["channel"] = "voice"
            try:
                heard = await self.speech.transcribe(audio, audio_type, language=client_language, keyterms=self._keyterms(turn), trace=turn.trace)
            except SpeechError as exc:
                return self._finish(turn, {"kind": "message", "answer": str(exc), "speech_unavailable": True, "status_code": 502}, "error", error=str(exc)[:300])
            text, turn.stt_confidence = heard.text, heard.confidence
            turn.log.update(transcript=heard.text, stt_confidence=heard.confidence)
        elif client_stt_confidence:
            turn.stt_confidence = max(0.0, min(1.0, float(client_stt_confidence)))
            turn.log.update(channel="voice", transcript=text, stt_confidence=turn.stt_confidence)
        text = (text or "").strip()
        turn.log["query"] = text

        # 2. A pending confirmation, answered. A spoken or typed yes/no ("haan", "nahin") answers the waiting card, whatever the button flag says.
        pending = (self.memory.working(thread) or {}).get("pending")
        yes_no = polarity(text)
        if yes_no and pending and (not confirm_token or secrets.compare_digest(str(confirm_token), str(pending.get("token", "")))):
            confirm_token, confirm = pending["token"], yes_no == "yes"
            if not confirm:
                text = ""
        elif polarity(text, bare_ok=False):
            said = detect(text, self.config.default_language)
            return self._finish(turn, {"kind": "message", "answer": _pick(NOTHING_WAITING, said.language, said.romanized), "ack": polarity(text), "language": said.language}, "ack")
        if confirm_token and pending and secrets.compare_digest(str(confirm_token), str(pending.get("token", ""))):
            self.memory.set_working(thread["id"], None)
            if confirm:
                it = Interpretation.from_json(pending["interpretation"])
                turn.romanized = pending.get("romanized", False)
                turn.screen = pending.get("screen") or turn.screen
                self.manager.record_feedback(user_id=user["id"], kind="confirm", request_id=pending.get("request_id"), thread_id=thread["id"],
                                             detail=it.interpretation_english, memory_used=[])
                turn.log.update(query=pending["text"], language=it.language, route=it.source)
                return await self._act(turn, it, pending["text"], record_user=False)
            # "No, I meant ...": the new text is a correction of the earlier request.
            self.telemetry.mark_feedback(pending.get("request_id", ""), user["id"], "corrected", corrected=True)
            self.manager.record_feedback(user_id=user["id"], kind="correction", request_id=pending.get("request_id"), thread_id=thread["id"],
                                         detail=f"Munshi understood '{pending['interpretation'].get('interpretation_english')}' but the owner meant '{text}'", memory_used=[])
            turn.log["user_corrected"] = 1
            if not text:
                saved_lang = pending["interpretation"].get("language", "ur")
                return self._finish(turn, {"kind": "message", "answer": _pick(CANCELLED, saved_lang, pending.get("romanized", False)), "cancelled": True, "language": saved_lang},
                                    "cancelled")
        if not text:
            return self._finish(turn, {"kind": "message", "answer": _pick(HELP, self.config.default_language)}, "unsupported")

        # 3. Language, first opinion
        guess = detect(text, self.config.default_language)
        if client_language in self.config.languages and guess.confidence < 0.5:
            guess = LanguageGuess(client_language, 0.5, guess.script, guess.mixed, guess.romanized)
        turn.romanized = guess.romanized

        # The prompt would overflow the window: compact first (the model-free fallback guarantees this terminates).
        if self.compaction.prompt_tokens(thread) >= HARD_LIMIT * self.config.primary.window and self.compaction.should_compact(thread):
            await self.compaction.compact(thread, turn.trace, manager=self.manager)
            thread = turn.thread = self.memory.get_thread(thread["id"])

        # 4. Memory context (deterministic retrieval, no model call)
        package = self.manager.build_context(user_id=user["id"], thread=thread, query=text, session_ref=turn.sref)
        turn.trace.time("memory_ms", package.elapsed_ms)
        turn.memory_ids = package.item_ids
        turn.log.update(memory_used=package.item_ids, context_tokens=package.tokens)
        turn.trace.context = _context_record(package)

        # 5. Understanding
        about_screen = bool(turn.screen) and asks_about_screen(text)
        matched = None if looks_like_entry(text) or about_screen else catalogue.match(text)
        available = self.pos.available_datasets(shop["id"])
        if matched and not available_spec(catalogue.build(matched[0], matched[1]), available):
            matched = None  # let the interpreter plan using only this POS's approved fields
        if matched and guess.confidence >= self.config.policy.language_min:
            it = Interpretation(language=guess.language, language_confidence=guess.confidence, intent="query", interpretation=text, interpretation_english=text,
                                interpretation_confidence=0.95, translation_confidence=1.0, action="catalogue", catalogue_id=matched[0], params=matched[1], source="catalogue")
        elif self.interpreter.enabled:
            history = [{"role": m["role"], "content": m["content"]} for m in self.memory.messages(thread["id"], limit=6)]
            try:
                it = await self.interpreter.interpret(text, history=history, context=package.text, hint_language=guess.language, trace=turn.trace,
                                                      available_datasets=available, screen=turn.screen)
            except LLMUnavailable as exc:
                return self._finish(turn, {"kind": "message", "answer": "The assistant is busy. Please try again shortly.", "retry": True, "status_code": 503},
                                    "error", error=str(exc)[:300])
            except LLMError as exc:  # rejected, malformed: degrade to help text rather than failing the owner's request
                return self._finish(turn, {"kind": "message", "answer": _pick(HELP, guess.language, guess.romanized), "language": guess.language}, "error", error=str(exc)[:300])
            it = await self._repair_spec(it, text, history, package.text, guess, turn, available)
            it.language, it.language_confidence = combine(guess, it.language, it.language_confidence)
        elif matched:
            it = Interpretation(language=guess.language, language_confidence=guess.confidence, intent="query", interpretation=text, interpretation_english=text,
                                interpretation_confidence=0.9, action="catalogue", catalogue_id=matched[0], params=matched[1], source="catalogue")
        elif about_screen:       # no model: the screen's own figures, described by code
            it = Interpretation(language=guess.language, language_confidence=guess.confidence, intent="explain", interpretation=text, interpretation_english=text,
                                interpretation_confidence=0.9, reply=agent_actions.screen_summary(turn.screen), source="code")
        else:
            self._log_query(turn, text, "llm", None, "unsupported", error="no model configured")
            return self._finish(turn, {"kind": "message", "answer": _pick(HELP, guess.language, guess.romanized), "language": guess.language}, "unsupported",
                                language=guess.language, language_confidence=guess.confidence)
        it.language = self._reply_language(it, turn)
        plan = self._check_action(it, turn)
        turn.log.update(language=it.language, language_confidence=it.language_confidence, interpretation=it.interpretation_english or it.interpretation,
                        interpretation_confidence=it.interpretation_confidence, translation_confidence=it.translation_confidence if it.language != "en" else None)

        # 6. Confidence policy: ask before acting on something that may have been misheard or misread
        verdict = assess(self.config.policy, stt=turn.stt_confidence, language=it.language_confidence, interpretation=it.interpretation_confidence,
                         translation=it.translation_confidence, lang=it.language, intent=it.intent, source=it.source,
                         voice_write=turn.log["channel"] == "voice" and it.intent == "action" and bool(plan and plan.writes))
        if verdict.confirm:
            token_value = secrets.token_urlsafe(9)
            self.memory.set_working(thread["id"], {"pending": {"token": token_value, "interpretation": it.to_json(), "text": text, "request_id": turn.request_id,
                                                               "romanized": turn.romanized, "screen": turn.screen}}, ttl_minutes=self.config.memory.working_ttl_minutes)
            shown = it.interpretation or text
            question = _pick(ACTION_CONFIRM if it.intent == "action" else CONFIRM_PROMPT, it.language, turn.romanized).format(x=shown)
            self.memory.add_message(thread["id"], "user", text, language=it.language, tokens=estimate_tokens(text), request_id=turn.request_id)
            self.memory.add_message(thread["id"], "assistant", question, language=it.language, tokens=estimate_tokens(question), request_id=turn.request_id)
            return self._finish(turn, {"kind": "confirm", "answer": question, "interpretation": shown, "heard": turn.log.get("transcript") or text,
                                       "confirm_token": token_value, "reasons": verdict.reasons, "confirm_kind": "action" if it.intent == "action" else "question", "language": it.language, "confidence": _confidences(turn.stt_confidence, it)},
                                "confirm", needed_confirmation=1, confirmation_reason=",".join(verdict.reasons))

        return await self._act(turn, it, text)

    async def _repair_spec(self, it: Interpretation, text: str, history: list[dict], context: str, guess: LanguageGuess, turn: Turn,
                           available: dict | None) -> Interpretation:
        """A model-written query that names a column the dataset does not have is sent back to the model once, with the reason, instead of
        ending in the fixed help sentence. A second failure keeps the first answer: the owner then gets the help sentence as before."""
        if it.intent != "query" or it.action != "spec":
            return it
        try:
            validate_spec(copy.deepcopy(it.spec))
            return it
        except SpecError as exc:
            reason = str(exc)
        note = (f"\n[Your previous query was rejected: {reason} Write it again using only the datasets and columns listed in the instructions, "
                f"or answer with intent clarify if they cannot answer it.]")
        try:
            retry = await self.interpreter.interpret(text + note, history=history, context=context, hint_language=guess.language, trace=turn.trace,
                                                     available_datasets=available)
        except LLMError:
            return it
        return retry

    def _check_action(self, it: Interpretation, turn: Turn):
        """Validate what the interpreter wants done on screen. An action that cannot be done safely and exactly becomes a clarify with a fixed
        sentence (never a guess); a new customer becomes a credit entry the owner reads back and saves. Returns the plan, or None."""
        if it.intent != "action":
            return None
        role = turn.user.get("role", "")
        try:
            plan = agent_actions.plan_action(it.act, role=role, screen=turn.screen)
        except agent_actions.ActionError as exc:
            turn.log["error"] = f"action refused: {exc}"[:300]
            it.intent = "clarify"
            it.reply = _pick(NOT_ALLOWED if exc.code == "not_allowed" else ACTION_UNCLEAR, it.language, turn.romanized)
            return None
        if plan.entry is not None:
            it.intent, it.entry = "entry", plan.entry
            turn.notes = plan.notes
            return None
        if plan.writes and role not in agent_actions.WRITE_ROLES:
            it.intent, it.reply = "clarify", _pick(NOT_ALLOWED, it.language, turn.romanized)
            return None
        return plan

    # ------------------------------------------------------------------ actions
    async def _act(self, turn: Turn, it: Interpretation, text: str, record_user: bool = True) -> dict:
        lang, romanized = it.language, turn.romanized
        thread, user, tenant, shop = turn.thread, turn.user, turn.tenant, turn.shop
        conf = _confidences(turn.stt_confidence, it)
        if record_user:
            self.memory.add_message(thread["id"], "user", text, language=lang, tokens=estimate_tokens(text), request_id=turn.request_id)

        def reply(answer: str, status: str, kind: str = "message", **extra) -> dict:
            self.memory.add_message(thread["id"], "assistant", answer, language=lang, tokens=estimate_tokens(answer))
            self._after(turn, text, it)
            return self._finish(turn, {"kind": kind, "answer": answer, "language": lang, "confidence": conf, **extra}, status, route=it.source)

        if it.intent == "action":
            plan = self._check_action(it, turn)
            if plan is None:                     # the checks failed now (the screen or the role changed since): say so, do nothing
                if it.intent == "entry":
                    return await self._act(turn, it, text, record_user=False)
                return reply(it.reply or _pick(ACTION_UNCLEAR, lang, romanized), "clarify")
            summary = it.interpretation or it.interpretation_english or text
            self._log_query(turn, text, it.source, self.primary.model, "action")
            return reply(summary, "action", kind="action", action={**plan.payload(summary), "act": it.act})        # act: for a phone, which does it through the API

        if it.intent == "explain":
            if not turn.screen:
                return reply(_pick(NO_SCREEN, lang, romanized), "clarify")
            answer = it.reply or agent_actions.screen_summary(turn.screen)
            if _unsourced_figures(answer, text, agent_actions.screen_text(turn.screen)):
                answer = agent_actions.screen_summary(turn.screen) or _pick(HELP, lang, romanized)
            return reply(answer, "explain")

        if it.intent in {"chat", "memory", "clarify", "unsupported"}:
            answer = it.reply or _pick(HELP, lang, romanized)
            if _unsourced_figures(answer, text):
                answer = _pick(HELP, lang, romanized)
            if it.intent in {"clarify", "unsupported"}:
                self._log_query(turn, text, it.source, self.primary.model, it.intent)
            return reply(answer, it.intent)

        if it.intent == "entry":
            if not can(user["role"], "entries.record"):
                return reply(_pick(NOT_ALLOWED, lang, romanized), "unsupported")
            entry = it.entry or {}
            draft = self.shop.create_draft(tenant_id=tenant["id"], shop_id=shop["id"], user_id=user["id"], kind=entry.get("kind"), party=entry.get("party", ""),
                                           lines=entry.get("items", []), amount=entry.get("amount", 0), on_credit=entry.get("on_credit", False), note=entry.get("note", ""),
                                           source="voice" if turn.log["channel"] == "voice" else "text", heard=text, language=lang,
                                           confidence=it.interpretation_confidence, request_id=turn.request_id)
            spoken = draft_sentence(draft, lang, romanized)
            return reply(spoken, "draft", kind="draft", draft=draft_payload(draft, spoken, lang), notes=turn.notes)

        # A question about records
        model = None if it.source == "catalogue" else self.primary.model
        try:
            spec = catalogue.build(it.catalogue_id, it.params or {}) if it.action == "catalogue" else it.spec
            spec = validate_spec(spec)
        except SpecError as exc:
            self._log_query(turn, text, it.source, model, "rejected", error=str(exc)[:500])
            turn.log["error"] = str(exc)[:300]          # shown to staff in the request log, so a rejected query is never a silent canned reply
            return reply(_pick(HELP, lang, romanized), "rejected")
        if not can(user["role"], "reports.view") and spec.get("dataset") not in COUNTER_DATASETS:
            self._log_query(turn, text, it.source, model, "rejected", error="role may not see shop-wide figures")
            return reply(_pick(NOT_ALLOWED, lang, romanized), "rejected")
        output_types = spec.pop("output_types")
        tool_started = time.perf_counter()
        tool = {"kind": "pos_query", "dataset": spec.get("dataset"), "spec": spec, "status": "ok"}
        turn.trace.tool_calls.append(tool)
        try:
            result = await self.pos.query(shop["id"], spec)
            tool.update(row_count=len(result["rows"]), truncated=result.get("truncated"), elapsed_ms=int((time.perf_counter() - tool_started) * 1000),
                        result={"columns": result["columns"], "rows": result["rows"]})
        except AgentUnavailable:
            tool.update(status="offline", elapsed_ms=int((time.perf_counter() - tool_started) * 1000))
            self._log_query(turn, text, it.source, model, "offline", spec=spec)
            return self._finish(turn, {"kind": "message", "answer": _pick(OFFLINE, lang, romanized), "status_code": 503, "offline": True, "language": lang}, "offline")
        except AgentError as exc:
            if exc.code == "unmapped" and it.action != "catalogue":
                # The model planned a valid catalogue question, but this shop's POS is not mapped well enough for that
                # dataset yet (or has no such table). The POS agent can still answer in the owner's own words: it has
                # the model write one SELECT for this shop's schema, through the cloud's AI proxy, and runs it here.
                tool.update(status="unmapped", elapsed_ms=int((time.perf_counter() - tool_started) * 1000))
                if not can(turn.user.get("role"), "reports.view"):     # free-form SQL over the whole POS: reports roles only
                    return reply(_pick(NOT_ALLOWED, lang, romanized), "rejected")
                return await self._ask_agent(turn, it, text, model, reply)
            tool.update(status="error", error=f"{exc.code}: {exc}", elapsed_ms=int((time.perf_counter() - tool_started) * 1000))
            self._log_query(turn, text, it.source, model, "error", spec=spec, error=f"{exc.code}: {exc}"[:500])
            return self._finish(turn, {"kind": "message", "answer": str(exc), "status_code": 502}, "error", error=str(exc)[:300])
        rows = answers.normalise_rows(result["rows"], output_types)
        self._log_query(turn, text, it.source, model, "ok", spec=spec, row_count=len(rows), elapsed_ms=result.get("elapsed_ms"))
        answer, written_by = await self.composer.compose(language=lang, question=text, columns=result["columns"], types=output_types, rows=rows,
                                                         truncated=result["truncated"], trace=turn.trace)
        turn.log["written_by"] = written_by
        return reply(answer, "ok", kind="result", columns=result["columns"], column_types=output_types, rows=rows, truncated=result["truncated"],
                     route="catalogue" if it.source == "catalogue" else "llm", written_by=written_by)

    async def _ask_agent(self, turn: Turn, it: Interpretation, text: str, model: str | None, reply) -> dict:
        """A free-text question about the shop's records, answered by the POS agent's NL2SQL."""
        lang, romanized, shop = it.language, turn.romanized, turn.shop
        started = time.perf_counter()
        tool = {"kind": "pos_agent_ask", "status": "ok"}
        turn.trace.tool_calls.append(tool)
        try:
            out = await self.pos.ask(shop["id"], text)
        except AgentUnavailable:
            tool.update(status="offline", elapsed_ms=int((time.perf_counter() - started) * 1000))
            self._log_query(turn, text, "agent", model, "offline")
            return self._finish(turn, {"kind": "message", "answer": _pick(OFFLINE, lang, romanized), "status_code": 503, "offline": True, "language": lang}, "offline")
        except AgentError as exc:
            tool.update(status="error", error=f"{exc.code}: {exc}", elapsed_ms=int((time.perf_counter() - started) * 1000))
            self._log_query(turn, text, "agent", model, "error", error=f"{exc.code}: {exc}"[:500])
            return self._finish(turn, {"kind": "message", "answer": str(exc), "status_code": 502}, "error", error=str(exc)[:300])
        rows, columns = out["rows"], out["columns"]
        # The row count, not the rows: the shop's records are not kept in the request's trace.
        tool.update(row_count=len(rows), elapsed_ms=int((time.perf_counter() - started) * 1000))
        self._log_query(turn, text, "agent", model, "ok", row_count=len(rows))
        turn.log["written_by"] = "agent"
        return reply(out["answer"], "ok", kind="result", columns=columns, column_types=_column_types(rows, len(columns)), rows=rows,
                     truncated=len(rows) >= 200, route="agent", written_by="agent")

    def _reply_language(self, it: Interpretation, turn: Turn) -> str:
        """The language of the answer: this message's, when clear; else the session's; else the shop's setting; else the default."""
        if it.language_confidence >= self.config.policy.language_min:
            return it.language
        session = self.memory.session(turn.sref, turn.user["id"]).get("language")
        if session in self.config.languages:
            return session
        setting = turn.settings.get("answerLanguage")
        return setting if setting in self.config.languages else self.config.default_language

    def _log_query(self, turn: Turn, question, route, model, status, **extra) -> None:
        self.store.log_query(tenant_id=turn.tenant["id"], shop_id=turn.shop["id"], user_id=turn.user["id"], question=question,
                             route="catalogue" if route == "catalogue" else "llm", model=model, status=status, **extra)

    def _finish(self, turn: Turn, response: dict, status: str, **extra) -> dict:
        turn.log.update(extra)
        turn.log.setdefault("output", response.get("answer"))
        turn.log["status"] = status
        turn.log["total_ms"] = int((time.perf_counter() - turn.started) * 1000)
        try:
            self.telemetry.record(turn.request_id, turn.trace, **turn.log)
        except Exception:  # noqa: BLE001 - logging must never break an answer
            log.exception("request log failed")
        response.update(request_id=turn.request_id, thread_id=turn.thread["id"])
        if turn.log.get("transcript") and turn.log.get("channel") == "voice":
            response.setdefault("heard", turn.log["transcript"])   # what the speech recogniser heard, shown as the owner's side of the conversation
        return response

    def _keyterms(self, turn: Turn) -> list[str]:
        nick = [n.get("nick") or n.get("name") for n in turn.settings.get("nicknames", []) if isinstance(n, dict)]
        return ["udhaar", "bikri", "lakh", "hazaar", *[n for n in nick if n]][:100]

    # ------------------------------------------------------------------ the "record an entry" form
    async def draft_from_text(self, *, user: dict, token: str | None, tenant: dict, shop: dict, text: str) -> dict:
        """Turn a sentence typed or spoken into the entry form into a draft (never saved here). The answer is a /api/ask-style
        envelope; kind "message" with status_code 422 means the sentence did not describe a transaction."""
        turn = Turn(user=user, tenant=tenant, shop=shop, sref=session_ref(token), thread=self.memory.open_thread(tenant["id"], user["id"]),
                    settings=self.shop.settings(tenant["id"]))
        turn.log.update(tenant_id=tenant["id"], user_id=user["id"], session_ref=turn.sref, thread_id=turn.thread["id"], channel="form", query=text,
                        prompt_version=PROMPT_VERSION, temperature=self.config.primary.temperature)
        guess = detect(text, self.config.default_language)
        turn.romanized = guess.romanized
        if not self.interpreter.enabled:
            return self._finish(turn, {"kind": "message", "answer": "Understanding a sentence needs the AI assistant, which is not set up yet. Use Fill in instead.",
                                       "status_code": 422}, "unsupported")
        package = self.manager.build_context(user_id=user["id"], thread=turn.thread, query=text, session_ref=turn.sref)
        turn.trace.context = _context_record(package)
        try:
            it = await self.interpreter.interpret(text, history=[], context=package.text, hint_language=guess.language, trace=turn.trace, force_entry=True)
        except LLMUnavailable as exc:
            return self._finish(turn, {"kind": "message", "answer": "The assistant is busy. Please try again shortly.", "status_code": 503}, "error", error=str(exc)[:300])
        except LLMError as exc:
            return self._finish(turn, {"kind": "message", "answer": "I could not read that. Use Fill in instead.", "status_code": 422}, "error", error=str(exc)[:300])
        it.language, it.language_confidence = combine(guess, it.language, it.language_confidence)
        it.language = self._reply_language(it, turn)
        turn.log.update(language=it.language, language_confidence=it.language_confidence, interpretation=it.interpretation_english,
                        interpretation_confidence=it.interpretation_confidence)
        if it.intent != "entry" or not it.entry:
            reply = it.reply or "I could not tell what to record. Say who, what and how much, or use Fill in."
            return self._finish(turn, {"kind": "message", "answer": reply, "status_code": 422, "language": it.language}, "clarify")
        entry = it.entry
        draft = self.shop.create_draft(tenant_id=tenant["id"], shop_id=shop["id"], user_id=user["id"], kind=entry.get("kind"), party=entry.get("party", ""),
                                       lines=entry.get("items", []), amount=entry.get("amount", 0), on_credit=entry.get("on_credit", False), note=entry.get("note", ""),
                                       source="text", heard=text, language=it.language, confidence=it.interpretation_confidence, request_id=turn.request_id)
        spoken = draft_sentence(draft, it.language, turn.romanized)
        return self._finish(turn, {"kind": "draft", "answer": spoken, "language": it.language, "draft": draft_payload(draft, spoken, it.language)}, "draft", route="model")

    async def explain(self, *, user: dict, token: str | None, tenant: dict, text: str, language: str | None = None) -> str:
        """Say a code-written sentence again, simply, in the owner's language. Raises LLMNotConfigured when there is no model."""
        if not self.composer._explain_llm.enabled:
            raise LLMNotConfigured("explain: no model configured")
        settings = self.shop.settings(tenant["id"])
        preferred = settings.get("answerLanguage")
        lang = language if language in self.config.languages else (preferred if preferred in self.config.languages else self.config.default_language)
        trace, request_id = Trace(), new_request_id()
        started = time.perf_counter()
        status, out = "ok", text
        try:
            out = await self.composer.rephrase(text, lang, trace)
        except LLMError:
            status = "error"
            raise
        finally:
            self.telemetry.record(request_id, trace, tenant_id=tenant["id"], user_id=user["id"], session_ref=session_ref(token), channel="explain", query=text,
                                  output=out, language=lang, status=status, total_ms=int((time.perf_counter() - started) * 1000), prompt_version=PROMPT_VERSION)
        return out

    # ------------------------------------------------------------------ feedback
    def feedback(self, user: dict, request_id: str, kind: str, detail: str | None = None) -> bool:
        """Thumbs up/down or a correction on an earlier answer. Rates the memories that answer used."""
        row = self.telemetry.store._one("SELECT user_id, thread_id, memory_used FROM ai_requests WHERE id = ?", (request_id,))
        if row is None or row["user_id"] != user["id"]:
            return False
        import json
        used = json.loads(row["memory_used"]) if row["memory_used"] else []
        self.telemetry.mark_feedback(request_id, user["id"], {"up": "up", "down": "down"}.get(kind, "corrected"), corrected=kind == "correction")
        self.manager.record_feedback(user_id=user["id"], kind=kind, request_id=request_id, thread_id=row["thread_id"], detail=detail, memory_used=used)
        return True

    # ------------------------------------------------------------------ background memory work
    def _after(self, turn: Turn, text: str, it: Interpretation) -> None:
        user, tenant, thread = turn.user, turn.tenant, turn.thread
        topic = (it.interpretation_english or text)[:60]
        session = self.memory.session(turn.sref, user["id"])
        self.memory.update_session(turn.sref, user["id"], {"language": it.language, "recent_topics": session.get("recent_topics", []) + [topic]},
                                   ttl_hours=self.config.memory.session_ttl_hours)
        fresh = self.memory.get_thread(thread["id"])
        reason = "memory_request" if it.intent == "memory" else self.manager.should_run(fresh, text, user["id"])
        if reason and self.manager.llm.enabled:
            self._spawn(self._run_manager(tenant["id"], user["id"], thread["id"], reason, turn.request_id))
        needs = self.compaction.should_compact(fresh)
        if needs and (self.compaction.llm.enabled or self.compaction.prompt_tokens(fresh) >= HARD_LIMIT * self.config.primary.window):
            self._spawn(self._run_compaction(fresh, turn.request_id))

    async def _run_manager(self, tenant_id, user_id, thread_id, reason, request_id) -> None:
        trace = Trace()
        current_trace.set(trace)      # memory changes made by the supervisor belong to this background run, not to the request that triggered it
        await safe_run(self.manager, tenant_id=tenant_id, user_id=user_id, thread_id=thread_id, reason=reason, trace=trace)
        self.telemetry.record_background(trace, request_id)

    async def _run_compaction(self, thread, request_id) -> None:
        trace = Trace()
        current_trace.set(trace)
        try:
            await self.compaction.compact(thread, trace, manager=self.manager)
        except Exception:  # noqa: BLE001 - background work must not crash the loop
            log.exception("compaction crashed")
        self.telemetry.record_background(trace, request_id)

    def _spawn(self, coro) -> None:
        task = asyncio.get_running_loop().create_task(coro)
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    async def drain(self) -> None:
        """Wait for background memory work (tests and graceful shutdown)."""
        while self._background:
            await asyncio.gather(*list(self._background), return_exceptions=True)


# ---------------------------------------------------------------------- helpers
def _context_record(package) -> dict:
    """What the model was given from memory, for the observability record."""
    return {"text": package.text, "budget": package.budget, "tokens": package.tokens, "elapsed_ms": package.elapsed_ms, "sections": package.sections, "entries": package.entries}


def _confidences(stt, it: Interpretation) -> dict:
    """Each figure labelled by where it came from, so nobody mistakes a model's self-report for a measurement."""
    interpretation_source = "catalogue rule" if it.source == "catalogue" else ("model self-report + token probability" if it.intent_probability is not None else "model self-report")
    return {
        "stt": {"value": stt, "source": "measured (speech provider)"} if stt is not None else None,
        "language": {"value": it.language_confidence, "source": "heuristic + model" if it.source == "model" else "heuristic"},
        "interpretation": {"value": it.interpretation_confidence, "source": interpretation_source},
        "translation": {"value": it.translation_confidence, "source": "model self-report"} if it.language != "en" and it.source == "model" else None,
    }


_FIGURE = re.compile(r"\d[\d,.]{2,}")


def _unsourced_figures(answer: str, question: str, shown: str = "") -> bool:
    """A chat reply must not carry figures that are not in the owner's own words or on the screen they asked about (they could only be invented)."""
    said = {f.replace(",", "").rstrip(".") for f in _FIGURE.findall(f"{question} {shown}")}
    return any(f.replace(",", "").rstrip(".") not in said for f in _FIGURE.findall(answer))


def _column_types(rows: list[list], width: int) -> list[str]:
    """Display types for an agent's result, which carries no catalog types: a column is a number when every value is."""
    types = []
    for i in range(width):
        values = [r[i] for r in rows if i < len(r) and r[i] is not None]
        types.append("number" if values and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in values) else "text")
    return types


def _money(value: float) -> str:
    return answers.format_value(value, "pkr")


def _num(v) -> str:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return ""
    return str(int(f)) if f.is_integer() else f"{f:g}"


def draft_sentence(draft: dict, lang: str, romanized: bool) -> str:
    """The read-back before saving. Every figure is the owner's own, formatted by code."""
    items = ", ".join(" ".join(p for p in (_num(l.get("quantity")), l.get("unit", ""), l["product"]) if p) for l in draft["lines"])
    party, credit = draft["party"] or "-", draft["on_credit"]
    if lang == "en" or (lang == "ur" and romanized):
        label = ENTRY_LABELS.get(draft["kind"], draft["kind"])
        base = f"{label}{' on credit' if credit else ''}: {party}{' - ' + items if items else ''}, total {_money(draft['total'])}."
    else:
        label = KIND_WORDS.get(lang, KIND_WORDS["ur"]).get(draft["kind"], draft["kind"]) + (CREDIT_WORD.get(lang, "") if credit else "")
        base = f"{label}: {party}{' - ' + items if items else ''}، کل {_money(draft['total'])}۔"
    return f"{base} {_pick(SAVE_QUESTION, lang, romanized)}"


def draft_payload(draft: dict, spoken: str, lang: str) -> dict:
    return {"id": draft["id"], "kind": ENTRY_LABELS.get(draft["kind"], draft["kind"]), "kind_id": draft["kind"], "party": draft["party"],
            "lines": [{"product": l["product"], "quantity": l.get("quantity", 0), "unit": l.get("unit", ""), "price": l.get("price", 0)} for l in draft["lines"]],
            "total": draft["total"], "on_credit": bool(draft["on_credit"]), "spoken": spoken, "confidence": draft["confidence"], "heard": draft["heard"], "language": lang}

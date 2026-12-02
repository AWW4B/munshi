import { useNavigate } from "react-router-dom";
import { useEffect, useRef, useState } from "react";
import { endpoints } from "../api/endpoints";
import { useAuth } from "../context/AuthContext";
import { useToast } from "../context/ToastContext";
import { operate } from "../lib/operator";
import { showGuide } from "../lib/guide";
import { toWav } from "../lib/wav";
import { VoiceSettings } from "../components/assistant/VoiceSettings";
import { readPage } from "../lib/pageContext";
import { lastPage } from "../components/assistant/AssistantDock";
import { readHistory, writeHistory } from "../lib/assistantHistory";
import { Button } from "../components/ui/Button";
import { Spinner } from "../components/ui/Feedback";
import { LOCAL_SHOP } from "../lib/site";

/**
 * AI Assistant — ask questions about this shop's data in English,
 * Urdu script (اردو) or Roman Urdu. Answers come back in the language
 * you asked in. The backend scopes every query to the logged-in user's
 * business and runs read-only SQL only.
 */

// examples in the language the person chose for replies
const SAMPLES = {
  en: ["What are today's sales?", "Which products are running low?", "Which customers still owe money?"],
  roman_ur: ["aaj ki sale kitni hai?", "kam stock wale products dikhao", "kis gahak ka udhaar baqi hai?"],
};


/** The assistant. `docked` is the small panel available on every screen. */
export default function AiAssistantPage({ docked = false, autoListen = false, starter = "" }) {
  const { user } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  const isOwner = user?.role === "owner" || user?.role === "superadmin";
  const [status, setStatus] = useState(null);
  const [voiceOpen, setVoiceOpen] = useState(false);
  // {role:'user'|'ai'|'err', text, sql?, meta?}; written through to the history, so it
  // is still there after the assistant has moved to another screen and back.
  const [msgs, setShown] = useState(() => readHistory(user?.id));
  const setMsgs = (change) => {
    const next = change(readHistory(user?.id));
    writeHistory(user?.id, next);
    setShown(next);
  };
  const voiceRef = useRef(false); // the last question was spoken
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [keyInput, setKeyInput] = useState("");
  const [savingKey, setSavingKey] = useState(false);
  const [recording, setRecording] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [speakingIdx, setSpeakingIdx] = useState(null);
  const scrollRef = useRef(null);
  const recorderRef = useRef(null);
  const inputRef = useRef(null);
  const audioRef = useRef(null);
  const speechRef = useRef(0);

  const loadStatus = () => endpoints.aiStatus().then(setStatus).catch(() => setStatus(null));
  useEffect(() => { loadStatus(); }, []);

  // One chat for good: what is kept on the shop computer is the truth, and older messages are one press away.
  const [more, setMore] = useState(false);
  useEffect(() => {
    endpoints.aiChat().then((chat) => {
      const kept = chat.messages.map(({ id, role, text }) => ({ id, role, text }));
      if (kept.length) { writeHistory(user?.id, kept); setShown(kept); }
      setMore(chat.more);
    }, () => {});
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  async function loadEarlier() {
    const first = msgs.find((m) => m.id);
    if (!first) return;
    try {
      const chat = await endpoints.aiChat(first.id);
      const older = chat.messages.map(({ id, role, text }) => ({ id, role, text }));
      setShown((current) => [...older, ...current]);
      setMore(chat.more);
    } catch (err) {
      toast.error(err.message);
    }
  }
  // a question handed over from the call to action on another screen
  useEffect(() => { if (starter) ask(starter); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Token/cost usage summary (owners + super admin only; others get 403).
  const [usage, setUsage] = useState(null);
  useEffect(() => {
    if (!isOwner) return;
    endpoints.aiAnalytics().then(setUsage).catch(() => {});
  }, [isOwner]);

  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [msgs, busy]);

  const [requesting, setRequesting] = useState(false);
  async function requestAccess() {
    setRequesting(true);
    try {
      await endpoints.aiRequestAccess();
    } catch (err) {
      setMsgs((m) => [...m, { role: "err", text: err.message }]);
    }
    await loadStatus();
    setRequesting(false);
  }

  // A real navigation in this window; the pause lets the reply be read first.
  function follow(res) {
    // instructions are shown on the real screen: the person presses, nothing is done for them
    if (res.guide) setTimeout(() => showGuide(res), 600);
    else if (res.path) setTimeout(() => navigate(res.path), 1200);
  }

  async function perform(res) {
    let ok = true;
    let reason = "";
    const finished = [];
    try {
      await operate(res.steps, navigate, (note) => finished.push(note));
    } catch (err) {
      ok = false;
      reason = err.message;
      if (finished.length) reason += ` Already done: ${finished.join("; ")}.`;
    }
    endpoints.aiOperated(ok).catch(() => {});
    const text = ok ? res.done_text : `${res.failed_text} ${reason}`;
    endpoints.aiChatNote(ok ? "ai" : "err", text, ok).catch(() => {});
    setMsgs((m) => [...m, { role: ok ? "ai" : "err", text }]);
    if (ok) toast.success(text);
    else toast.error(text);
  }

  async function settle(res) {
    setMsgs((m) => [...m.filter((x) => x.role !== "pending"),
      { role: "ai", text: res.answer, sql: res.sql, meta: res.meta, actionId: res.action_id }]);
    if (voiceRef.current) say(res.answer);
    if (res.tool === "operate") await perform(res);
    else follow(res);
  }

  async function decide(actionId, accept) {
    if (busy) return;
    setBusy(true);
    // Buttons go away at once, so one proposal cannot be sent twice.
    setMsgs((m) => m.map((x) => (x.actionId === actionId ? { ...x, actionId: null } : x)));
    try {
      await settle(await endpoints.aiConfirm(actionId, accept));
    } catch (err) {
      setMsgs((m) => [...m, { role: "err", text: err?.message || "Request failed. Check the records before trying again." }]);
    } finally {
      setBusy(false);
    }
  }

  async function ask(text, spoken = false) {
    voiceRef.current = spoken;
    stopSpeaking();
    const question = (text ?? q).trim();
    if (!question || busy) return;
    setQ("");
    setMsgs((m) => [...m, { role: "user", text: question }, { role: "pending" }]);
    setBusy(true);
    try {
      // On the assistant's own page, "this screen" means the one the person came from.
      const page = docked ? readPage() : lastPage();
      const res = await endpoints.aiAsk(question, page);
      const usage = res.usage || {};
      const meta = [
        res.elapsed_ms ? `${res.elapsed_ms} ms` : null,
        res.cached ? "cached" : null,
        usage.cost_usd != null ? `${usage.tokens_in ?? 0}+${usage.tokens_out ?? 0} tok · $${usage.cost_usd.toFixed(6)}` : null,
      ].filter(Boolean).join(" · ");
      await settle({ ...res, meta });
    } catch (err) {
      setMsgs((m) => [...m.filter((x) => x.role !== "pending"), { role: "err", text: err?.message || "Request failed." }]);
    } finally {
      setBusy(false);
    }
  }

  // ---- voice question (STT): MediaRecorder → /api/ai/transcribe → auto-ask --
  async function toggleMic() {
    if (!canListen) return;
    stopSpeaking(); // speaking over the assistant interrupts it
    if (recorderRef.current && recorderRef.current.state === "recording") {
      recorderRef.current.stop();
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      const chunks = [];
      recorderRef.current = recorder;
      recorder.ondataavailable = (ev) => chunks.push(ev.data);
      recorder.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        setRecording(false);
        const blob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
        setTranscribing(true);
        try {
          const fd = new FormData();
          // listening on this computer reads WAV
          if (status.listen === "free") fd.append("file", await toWav(blob), "question.wav");
          else fd.append("file", blob, "question.webm");
          const { text, confidence } = await endpoints.aiTranscribe(fd);
          if (!text) {
            setMsgs((m) => [...m, { role: "err", text: "I did not catch that. Please say it again." }]);
          } else if (confidence !== null && confidence < 0.6) {
            // Unsure speech is read back and waits for the person.
            setQ(text);
            const check = `I may have misheard: "${text}". Check it, then press Ask.`;
            setMsgs((m) => [...m, { role: "ai", text: check }]);
            say(check);
          } else {
            ask(text, true);
          }
        } catch (err) {
          setMsgs((m) => [...m, { role: "err", text: `🎙 ${err?.message || "Transcription failed."}` }]);
        } finally {
          setTranscribing(false);
        }
      };
      recorder.start();
      setRecording(true);
    } catch {
      setMsgs((m) => [...m, { role: "err", text: "🎙 Microphone unavailable in this browser." }]);
    }
  }

  // ---- spoken answer (TTS) -------------------------------------------------
  // Spoken sentence by sentence: the first starts playing while the rest are made.
  function stopSpeaking() {
    speechRef.current += 1;
    audioRef.current?.pause();
    audioRef.current = null;
    setSpeakingIdx(null);
  }

  async function say(text, index = -1) {
    if (!status?.can_speak) return;
    stopSpeaking();
    const run = speechRef.current;
    const found = (text.match(/[^.!?۔؟\n]+(?:[.!?۔؟]+(?=\s|$)|\n|$)|[^\n]+?(?=\n|$)/g) ?? [text])
      .map((part) => part.trim()).filter(Boolean);
    // The first sentence alone so the voice starts soon, the rest together: each part is a paid request.
    const sentences = [found[0], found.slice(1).join(" ").slice(0, 1500)].filter(Boolean);
    if (!sentences.length) return;
    setSpeakingIdx(index);
    try {
      let upcoming = endpoints.aiTts(sentences[0]);
      for (let i = 0; i < sentences.length; i += 1) {
        const blob = await upcoming;
        if (run !== speechRef.current) return;
        if (i + 1 < sentences.length) upcoming = endpoints.aiTts(sentences[i + 1]);
        const audio = new Audio(URL.createObjectURL(blob));
        audioRef.current = audio;
        await new Promise((resolve, reject) => {
          audio.onended = resolve;
          audio.onpause = resolve;
          audio.onerror = reject;
          audio.play().catch(reject);
        });
        URL.revokeObjectURL(audio.src);
        if (run !== speechRef.current) return;
      }
    } catch (err) {
      toast.error(err?.message || "The reply could not be spoken.");
    }
    if (run === speechRef.current) setSpeakingIdx(null);
  }

  const speak = (index, text) => (speakingIdx === index ? stopSpeaking() : say(text, index));

  async function saveKey() {
    if (!keyInput.trim()) return;
    setSavingKey(true);
    try {
      await endpoints.aiSetKey(keyInput.trim());
      setKeyInput("");
      await loadStatus();
    } catch (err) {
      setMsgs((m) => [...m, { role: "err", text: err?.message || "Could not save the key." }]);
    } finally {
      setSavingKey(false);
    }
  }

  const ready = Boolean(status?.enabled && status?.key_set);
  const canListen = status?.can_listen ?? ready;

  // The keyboard is enough: the box is ready to type in, and comes back after every answer
  useEffect(() => { if (!busy && !recording) inputRef.current?.focus(); }, [busy, recording, status]);
  // Ctrl+M anywhere in the app starts or stops listening
  useEffect(() => {
    const toggle = () => toggleMic();
    window.addEventListener("upos:mic", toggle);
    return () => window.removeEventListener("upos:mic", toggle);
  });

  // The floating microphone button opens the panel already listening.
  const listened = useRef(false);
  useEffect(() => {
    if (autoListen && canListen && !listened.current) {
      listened.current = true;
      toggleMic();
    }
  }, [autoListen, canListen]);
  const badge = !status
    ? { tone: "wait", text: "Checking..." }
    : status.access && !status.enabled
      ? { tone: status.access === "pending" ? "warn" : "bad",
          text: { offline: "Offline", pending: "Waiting for approval", blocked: "Switched off" }[status.access] ?? "Access needed" }
    : !status.enabled
      ? { tone: "bad", text: "Engine offline" }
      : !status.key_set
        ? { tone: "warn", text: "Key needed" }
        : { tone: "ok", text: status.model ? "Ready - " + status.model : "Ready" };

  return (
    <div className={docked ? "ai-shell ai-shell--docked" : "ai-shell"}>
      {!docked && (
      <header className="page-head ai-head">
        <div className="page-head__main">
          <h2>AI Assistant</h2>
          <div className="page-head__sub">
            Ask in English, Urdu or Roman Urdu. Answers come from this shop&apos;s
            data, read-only.
          </div>
        </div>
        <span className={"ai-status ai-status--" + badge.tone} role="status">
          <span className="ai-status__dot" aria-hidden="true" />
          {badge.text}
        </span>
      </header>
      )}
      {docked && <span className={"ai-status ai-status--" + badge.tone} role="status">
        <span className="ai-status__dot" aria-hidden="true" />{badge.text}</span>}
      {status?.access && !status.enabled && (
        <div className="ai-setup" role="status">
          <p>
            {status.access === "offline"
              ? "Assistant is offline. Selling still works, and typed commands work if your business was approved."
              : status.reason}
          </p>
          <div className="ai-setup__row">
            {isOwner && ["not_requested", "denied", "revoked"].includes(status.access) && (
              <Button variant="primary" size="sm" onClick={requestAccess} disabled={requesting}>
                {requesting ? <Spinner size={14} /> : "Request access"}
              </Button>
            )}
            <Button variant="ghost" size="sm" onClick={loadStatus}>Check again</Button>
          </div>
        </div>
      )}
      {!status?.access && status && !status.enabled && (
        <p className="muted" role="status">{status.reason || "The assistant is unavailable."}</p>
      )}

      {status?.enabled && !status.key_set && (
        <div className="ai-banner ai-banner--warn" role="alert">
          <span className="ai-banner__mark" aria-hidden="true">!</span>
          <div className="ai-banner__body">
            <strong>No OpenAI key configured.</strong>{" "}
            {isOwner
              ? "Paste your key below to start asking questions."
              : "Ask the shop Owner to add the key on this page."}
          </div>
        </div>
      )}

      {!docked && !LOCAL_SHOP && usage?.totals && (
        <div className="ai-usage">
          <strong>
            {user?.role === "superadmin"
              ? "Platform AI usage (all shops)"
              : "Your AI usage"}
          </strong>
          <span>{usage.totals.requests} questions</span>
          <span>
            {(usage.totals.tokens_in ?? 0).toLocaleString()} +{" "}
            {(usage.totals.tokens_out ?? 0).toLocaleString()} tokens
          </span>
          <span>
            <strong>${(usage.totals.cost_usd ?? 0).toFixed(4)}</strong>
          </span>
          {usage.totals.cache_hits > 0 && <span>{usage.totals.cache_hits} cached</span>}
          {usage.avg_llm_latency_ms != null && (
            <span>~{Math.round(usage.avg_llm_latency_ms / 100) / 10}s avg</span>
          )}
        </div>
      )}

      {status?.enabled && !status.key_set && isOwner && (
        <div className="ai-setup">
          <strong>Setup:</strong> paste your OpenAI API key to enable the assistant.
          <div className="ai-setup__row">
            <input
              type="password" value={keyInput} placeholder="sk-proj-..."
              aria-label="OpenAI API key"
              onChange={(e) => setKeyInput(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && saveKey()}
            />
            <Button variant="primary" size="sm" onClick={saveKey}
              disabled={savingKey || !keyInput.trim()}>
              {savingKey ? <Spinner size={14} /> : "Save key"}
            </Button>
          </div>
        </div>
      )}

      <div className="ai-messages" ref={scrollRef} aria-live="polite">
        {more && <button type="button" className="link-btn ai-earlier" onClick={loadEarlier}>Earlier messages</button>}
        {msgs.length === 0 && (
          <div className="ai-empty">
            <p className="ai-empty__text">Ask about sales, stock, customers or expenses.</p>
          </div>
        )}
        {msgs.map((m, i) =>
          m.role === "pending" ? (
            <div key={i} className="ai-msg ai-msg--ai">
              <Spinner size={14} /> Thinking...
            </div>
          ) : (
            <div key={i} dir="auto"
              className={"ai-msg ai-msg--" + (m.role === "user" ? "user" : m.role === "err" ? "err" : "ai")}>
              <span style={{ whiteSpace: "pre-line" }}>{m.text}</span>
              {m.sql && (
                <details>
                  <summary>SQL used{m.meta ? " - " + m.meta : ""}</summary>
                  <pre>{m.sql}</pre>
                </details>
              )}
              {!m.sql && m.role === "ai" && m.meta && (
                <div className="ai-msg__meta">{m.meta}</div>
              )}
              {m.actionId && i === msgs.length - 1 && (
                <div className="ai-setup__row" dir="ltr">
                  <Button variant="primary" size="sm" disabled={busy}
                    onClick={() => decide(m.actionId, true)}>Confirm</Button>
                  <Button variant="ghost" size="sm" disabled={busy}
                    onClick={() => decide(m.actionId, false)}>Cancel</Button>
                </div>
              )}
              {m.role === "ai" && status?.can_speak && (
                <button type="button" className="ai-speak" dir="ltr"
                  onClick={() => speak(i, m.text)}>
                  {speakingIdx === i ? "Stop" : "Listen"}
                </button>
              )}
            </div>
          ),
        )}
      </div>

      <div className="ai-composer">
        {voiceOpen && <VoiceSettings onChange={loadStatus} />}
        {!docked && <div className="ai-chips" aria-label="Sample questions">
          {(SAMPLES[status?.reply] ?? SAMPLES.roman_ur).map((s) => (
            <button key={s} type="button" className="ai-chip" dir="auto"
              disabled={!ready || busy} onClick={() => ask(s)}>{s}</button>
          ))}
        </div>}

        {(recording || transcribing || busy) && (
          <p className={"ai-state" + (recording ? " ai-state--rec" : "")} role="status" aria-live="assertive">
            {recording ? "Sun raha hoon… bol kar Ctrl+M ya ■ dabayein"
              : transcribing ? "Aap ki baat likh raha hoon…" : "Soch raha hoon…"}
          </p>
        )}
        <form className="ai-form" onSubmit={(e) => { e.preventDefault(); ask(); }}>
          <textarea
            className="ai-input"
            ref={inputRef}
            value={q}
            placeholder={ready
              ? "Ask here, or press Ctrl+M and speak"
              : "Type a command, for example: open stock"}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(); }
            }}
            dir="auto"
            rows={1}
          />
          <button type="button" className={"ai-mic" + (recording ? " ai-mic--rec" : "")}
            title="Speak (Ctrl+M)" aria-label="Ask by voice"
            onClick={toggleMic} disabled={!canListen || busy || transcribing}>
            {transcribing ? "..." : recording ? "\u25A0" : "\uD83C\uDFA7"}
          </button>
          <Button variant="ghost" aria-expanded={voiceOpen} onClick={() => setVoiceOpen((v) => !v)}>Voice</Button>
          <Button variant="primary" onClick={() => ask()}
            disabled={busy || !q.trim()}>
            {busy ? <Spinner size={14} /> : "Ask"}
          </Button>
        </form>
      </div>
    </div>
  );
}

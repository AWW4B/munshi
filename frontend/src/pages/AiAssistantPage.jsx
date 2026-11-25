import { useEffect, useRef, useState } from "react";
import { endpoints } from "../api/endpoints";
import { useAuth } from "../context/AuthContext";
import { Button } from "../components/ui/Button";
import { Spinner } from "../components/ui/Feedback";

/**
 * AI Assistant — ask questions about this shop's data in English,
 * Urdu script (اردو) or Roman Urdu. Answers come back in the language
 * you asked in. The backend scopes every query to the logged-in user's
 * business and runs read-only SQL only.
 */

const SAMPLES = [
  "آج کی فروخت کتنی ہے؟",
  "aaj ki sale kitni hai?",
  "سب سے زیادہ فروخت والا پروڈکٹ کون سا ہے؟",
  "kam stock wale products dikhao",
  "اسٹاک ختم ہونے والے پروڈکٹس",
  "Which customers still owe money?",
];


export default function AiAssistantPage() {
  const { user } = useAuth();
  const isOwner = user?.role === "owner" || user?.role === "superadmin";
  const [status, setStatus] = useState(null);
  const [msgs, setMsgs] = useState([]); // {role:'user'|'ai'|'err', text, sql?, meta?}
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [keyInput, setKeyInput] = useState("");
  const [savingKey, setSavingKey] = useState(false);
  const [recording, setRecording] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [speakingIdx, setSpeakingIdx] = useState(null);
  const scrollRef = useRef(null);
  const recorderRef = useRef(null);
  const audioRef = useRef(null);

  const loadStatus = () => endpoints.aiStatus().then(setStatus).catch(() => setStatus(null));
  useEffect(() => { loadStatus(); }, []);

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

  async function ask(text) {
    const question = (text ?? q).trim();
    if (!question || busy || !ready) return;
    setQ("");
    setMsgs((m) => [...m, { role: "user", text: question }, { role: "pending" }]);
    setBusy(true);
    try {
      const res = await endpoints.aiAsk(question);
      const usage = res.usage || {};
      const meta = [
        res.elapsed_ms ? `${res.elapsed_ms} ms` : null,
        res.cached ? "cached" : null,
        usage.cost_usd != null ? `${usage.tokens_in ?? 0}+${usage.tokens_out ?? 0} tok · $${usage.cost_usd.toFixed(6)}` : null,
      ].filter(Boolean).join(" · ");
      setMsgs((m) => [...m.slice(0, -1),
        { role: "ai", text: res.answer, sql: res.sql, meta }]);
    } catch (err) {
      setMsgs((m) => [...m.slice(0, -1), { role: "err", text: err?.message || "Request failed." }]);
    } finally {
      setBusy(false);
    }
  }

  // ---- voice question (STT): MediaRecorder → /api/ai/transcribe → auto-ask --
  async function toggleMic() {
    if (!ready) return;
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
        const fd = new FormData();
        fd.append("file", blob, "question.webm");
        setTranscribing(true);
        try {
          const { text } = await endpoints.aiTranscribe(fd);
          if (text) { setQ(text); ask(text); }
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

  // ---- spoken answer (TTS): /api/ai/tts → blob → play -----------------------
  async function speak(idx, text) {
    if (audioRef.current && !audioRef.current.paused) {
      audioRef.current.pause();
      setSpeakingIdx(null);
      return;
    }
    setSpeakingIdx(idx);
    try {
      const blob = await endpoints.aiTts(text);
      audioRef.current = new Audio(URL.createObjectURL(blob));
      audioRef.current.onended = () => setSpeakingIdx(null);
      await audioRef.current.play();
    } catch (err) {
      setSpeakingIdx(null);
      setMsgs((m) => [...m, { role: "err", text: `🔊 ${err?.message || "Speech failed."}` }]);
    }
  }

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
  const badge = !status
    ? { tone: "wait", text: "Checking..." }
    : !status.enabled
      ? { tone: "bad", text: "Engine offline" }
      : !status.key_set
        ? { tone: "warn", text: "Key needed" }
        : { tone: "ok", text: status.model ? "Ready - " + status.model : "Ready" };

  return (
    <div className="ai-shell">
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

      {status && !status.enabled && (
        <div className="ai-banner ai-banner--danger" role="alert">
          <span className="ai-banner__mark" aria-hidden="true">!</span>
          <div className="ai-banner__body">
            <strong>AI engine not available.</strong>{" "}
            {status.reason || "The optional pos-ai package is missing."}{" "}
            Check that the optional <code>pos-ai</code> engine is installed next
            to the POS app and enabled, then restart the server.
          </div>
        </div>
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

      {usage?.totals && (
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
        {msgs.length === 0 && (
          <div className="ai-empty">
            <div className="ai-empty__title">Ask anything about your shop</div>
            <p className="ai-empty__text">
              Sales, stock, customers, expenses - in English, Urdu or Roman Urdu.
            </p>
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
              {m.text}
              {m.sql && (
                <details>
                  <summary>SQL used{m.meta ? " - " + m.meta : ""}</summary>
                  <pre>{m.sql}</pre>
                </details>
              )}
              {!m.sql && m.role === "ai" && m.meta && (
                <div className="ai-msg__meta">{m.meta}</div>
              )}
              {m.role === "ai" && (
                <button type="button" className="ai-speak" dir="ltr"
                  onClick={() => speak(i, m.text)}>
                  {speakingIdx === i ? "Stop" : "Sunao"}
                </button>
              )}
            </div>
          ),
        )}
      </div>

      <div className="ai-composer">
        <div className="ai-chips" aria-label="Sample questions">
          {SAMPLES.map((s) => (
            <button key={s} type="button" className="ai-chip" dir="auto"
              disabled={!ready || busy} onClick={() => ask(s)}>{s}</button>
          ))}
        </div>

        <form className="ai-form" onSubmit={(e) => { e.preventDefault(); ask(); }}>
          <textarea
            className="ai-input"
            value={q}
            placeholder={ready
              ? "Ask here... / یہاں پوچھیں...  (Enter to send)"
              : "AI unavailable - see the notice above"}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(); }
            }}
            dir="auto"
            rows={1}
            disabled={!ready}
          />
          <button type="button" className={"ai-mic" + (recording ? " ai-mic--rec" : "")}
            title="Voice question (Urdu/English)" aria-label="Ask by voice"
            onClick={toggleMic} disabled={!ready || busy || transcribing}>
            {transcribing ? "..." : recording ? "\u25A0" : "\uD83C\uDFA7"}
          </button>
          <Button variant="primary" onClick={() => ask()}
            disabled={!ready || busy || !q.trim()}>
            {busy ? <Spinner size={14} /> : "Ask"}
          </Button>
        </form>
      </div>
    </div>
  );
}

// Speech in and out. Two paths behind one interface:
//   - the server's speech services (when /api/me says they are configured): a recording is sent whole to /api/ask/voice, and
//     answers are played from /api/speech/synthesize, in the voice chosen for the language;
//   - the browser's built-in speech, which is the fallback whenever the server path is off, unsupported or fails.
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;

export const canListen = Boolean(Recognition);
export const canSpeak = "speechSynthesis" in window;

/* ---------- Server speech ---------- */

const server = { stt: false, tts: [], api: null };

/** Called once after sign-in with the `speech` block of /api/me and the API client. */
export function configureServerSpeech(speech, api) {
  server.stt = Boolean(speech?.stt?.available);
  server.tts = speech?.tts?.available ? speech.tts.languages ?? [] : [];
  server.api = api;
}

const recorderTypes = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4"];
export const canRecord = () => server.stt && Boolean(navigator.mediaDevices?.getUserMedia) && typeof MediaRecorder !== "undefined";
/** True when the server can speak this language aloud (otherwise the browser voice is used). */
export const canSpeakServer = (lang) => server.tts.includes(lang.split("-")[0]);
/** Listening is possible if either path works. */
export const canListenAny = () => canRecord() || canListen;

/**
 * Record from the microphone until stop() is called (or 60 seconds pass), then hand the audio to onDone as a Blob.
 * Returns synchronously, so the caller can show a cancel button at once; the microphone opens a moment later.
 */
export function recordAudio({ onDone, onError } = {}) {
  let inner = null;
  let cancelled = false;
  const handle = { stop: () => (inner ? inner.stop() : (cancelled = true)), abort: () => { cancelled = true; inner?.abort(); } };
  navigator.mediaDevices.getUserMedia({ audio: true }).then((stream) => {
    if (cancelled) { stream.getTracks().forEach((t) => t.stop()); return; }
    const type = recorderTypes.find((m) => MediaRecorder.isTypeSupported(m));
    const recorder = new MediaRecorder(stream, type ? { mimeType: type } : undefined);
    const chunks = [];
    let aborted = false;
    recorder.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
    recorder.onstop = () => {
      stream.getTracks().forEach((t) => t.stop());
      clearTimeout(limit);
      if (!aborted && chunks.length) onDone?.(new Blob(chunks, { type: (recorder.mimeType || type || "audio/webm").split(";")[0] }));
      else if (!aborted) onError?.("no-speech");
    };
    const limit = setTimeout(() => { if (recorder.state === "recording") recorder.stop(); }, 60_000);
    inner = { stop: () => { if (recorder.state === "recording") recorder.stop(); }, abort: () => { aborted = true; if (recorder.state !== "inactive") recorder.stop(); } };
    recorder.start();
  }, (error) => onError?.(error?.name === "NotAllowedError" ? "not-allowed" : "audio-capture"));
  return handle;
}

/* ---------- Browser speech (fallback) ---------- */

/** Start listening. Returns { stop, abort }. onResult gets the final text and its confidence (0 when the browser gives none). */
export function listen({ lang = "ur-PK", onInterim, onResult, onEnd, onError } = {}) {
  if (!Recognition) { onError?.("unsupported"); return { stop() {}, abort() {} }; }
  const rec = new Recognition();
  rec.lang = lang;
  rec.interimResults = true;
  rec.maxAlternatives = 1;
  let finalText = "";
  let confidence = 0;
  let parts = 0;
  rec.onresult = (event) => {
    let interim = "";
    for (let i = event.resultIndex; i < event.results.length; i++) {
      const text = event.results[i][0].transcript;
      if (event.results[i].isFinal) { finalText += text; confidence += event.results[i][0].confidence || 0; parts += 1; } else interim += text;
    }
    onInterim?.((finalText + interim).trim());
  };
  rec.onerror = (e) => onError?.(e.error);
  // Browsers often report 0 for "no confidence available"; that is passed on as 0, which the server reads as "unknown".
  rec.onend = () => { if (finalText.trim()) onResult?.(finalText.trim(), parts ? confidence / parts : 0); onEnd?.(); };
  try { rec.start(); } catch { onError?.("busy"); }
  return { stop: () => rec.stop(), abort: () => { finalText = ""; rec.abort(); } };
}

let audio = null;
let spokenToken = 0;

function browserSpeak(text, lang, onEnd) {
  if (!canSpeak) { onEnd?.(); return false; }
  speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = lang;
  const voices = speechSynthesis.getVoices();
  const prefix = lang.split("-")[0];
  utterance.voice = voices.find((v) => v.lang === lang) || voices.find((v) => v.lang.startsWith(prefix)) || null;
  utterance.rate = 0.95;
  utterance.onend = () => onEnd?.();
  utterance.onerror = () => onEnd?.();
  speechSynthesis.speak(utterance);
  return true;
}

/** Say something aloud: the server's voice for this language when there is one, otherwise the browser's. Returns whether anything will play. */
export function speak(text, lang = "en-IN", { onEnd, requestId } = {}) {
  if (!text) return false;
  stopSpeaking();
  if (server.api && canSpeakServer(lang)) {
    const mine = ++spokenToken;
    server.api.blob("/api/speech/synthesize", { text: text.slice(0, 2000), language: lang.split("-")[0], ...(requestId ? { request_id: requestId } : {}) }).then((blob) => {
      if (mine !== spokenToken) return;                       // something newer started, or the owner stopped it
      const url = URL.createObjectURL(blob);
      const el = new Audio(url);
      audio = el;
      el.onended = el.onerror = () => { URL.revokeObjectURL(url); onEnd?.(); };
      el.play().catch(() => browserSpeak(text, lang, onEnd));
    }, () => { if (mine === spokenToken) browserSpeak(text, lang, onEnd); });
    return true;
  }
  return browserSpeak(text, lang, onEnd);
}

export function stopSpeaking() {
  spokenToken += 1;
  if (audio) { audio.pause(); audio = null; }
  if (canSpeak) speechSynthesis.cancel();
}
export const isSpeaking = () => Boolean(audio && !audio.paused) || (canSpeak && speechSynthesis.speaking);

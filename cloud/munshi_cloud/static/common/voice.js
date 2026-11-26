// Speech in and out. Two paths behind one interface:
//   - the server's speech services (when /api/me says they are configured): a recording is sent whole to /api/ask/voice, and
//     answers are played from /api/speech/synthesize in the voice chosen for the language, a sentence at a time while they download;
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
const canSpeakServer = (lang) => server.tts.includes(lang.split("-")[0]);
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
    endOnSilence(stream, () => recorder.state === "recording", () => inner.stop(), () => inner.abort(), () => onError?.("no-speech"));
  }, (error) => onError?.(error?.name === "NotAllowedError" ? "not-allowed" : "audio-capture"));
  return handle;
}

/** Hands-free: stop the recording 1.2 s after the owner stops talking, or give up after 7 s of silence before any speech. */
function endOnSilence(stream, recording, stop, abort, nothingHeard) {
  const Ctx = window.AudioContext || window.webkitAudioContext;
  if (!Ctx) return;
  const ctx = new Ctx();
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 1024;
  ctx.createMediaStreamSource(stream).connect(analyser);
  const samples = new Uint8Array(analyser.fftSize);
  const started = performance.now();
  let heard = false, quietSince = performance.now();
  const tick = () => {
    if (!recording()) { ctx.close(); return; }
    analyser.getByteTimeDomainData(samples);
    let peak = 0;
    for (const v of samples) peak = Math.max(peak, Math.abs(v - 128));
    const now = performance.now();
    if (peak > 12) { heard = true; quietSince = now; }
    if (heard && now - quietSince > 1200) { ctx.close(); stop(); return; }
    if (!heard && now - started > 7000) { ctx.close(); abort(); nothingHeard(); return; }
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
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
let playback = null;      // the running server-voice playback: { cancel() }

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

/* ---------- Server voice: sentence by sentence, played while it downloads ---------- */

const MAX_PIECES = 6;
const canStreamAudio = () => Boolean(window.MediaSource && MediaSource.isTypeSupported("audio/mpeg"));

/**
 * Split a reply so the first sentence can start playing at once: the first piece is one short sentence, the rest is grouped into
 * a few longer pieces (each costs a request, and the server limits how many a minute).
 */
export function splitForSpeech(text) {
  const flat = text.replace(/\s+/g, " ").trim();
  const sentences = (flat.match(/[^.!?؟۔\n]+[.!?؟۔]*\s*/g) || [flat]).map((x) => x.trim()).filter(Boolean);
  const pieces = [];
  let rest = sentences;
  if (rest.length) {
    let first = rest[0];
    let used = 1;
    while (first.length < 24 && used < rest.length) first += " " + rest[used++];       // "Ji." alone is too short to be worth a request
    pieces.push(first);
    rest = rest.slice(used);
  }
  let group = "";
  for (const sentence of rest) {
    if (group && (group + " " + sentence).length > 220) { pieces.push(group); group = sentence; } else group = group ? group + " " + sentence : sentence;
  }
  if (group) pieces.push(group);
  while (pieces.length > MAX_PIECES) pieces.splice(pieces.length - 2, 2, pieces[pieces.length - 2] + " " + pieces[pieces.length - 1]);
  return pieces;
}

function startServerVoice(text, lang, { onEnd, requestId, onFallback }) {
  const language = lang.split("-")[0];
  const pieces = splitForSpeech(text.slice(0, 2000));
  const abort = new AbortController();
  const began = performance.now();
  let cancelled = false;
  let firstByteAt = 0;
  let playedSomething = false;
  let finished = false;
  const token = server.api?.token?.get?.();

  const fetchPiece = (i) => fetch("/api/speech/synthesize", {
    method: "POST", signal: abort.signal,
    headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: JSON.stringify({ text: pieces[i], language, ...(i === 0 && requestId ? { request_id: requestId } : {}) }),
  }).then((resp) => {
    if (!resp.ok) throw new Error(`voice ${resp.status}`);
    if (!firstByteAt) firstByteAt = performance.now();
    return resp;
  });
  // The first two pieces are asked for at once; each later piece is asked for while the one before it is being received.
  const asked = [];
  const ask = (i) => { if (i < pieces.length && !asked[i]) { asked[i] = fetchPiece(i); asked[i].catch(() => {}); } return asked[i]; };

  const done = (failed) => {
    if (finished) return;
    finished = true;
    if (cancelled) return;
    if (failed && !playedSomething) { onFallback(); return; }
    onEnd?.();
  };
  const reportTiming = () => {
    if (playedSomething) return;
    playedSomething = true;
    const detail = { first_audio_ms: Math.round(performance.now() - began), first_byte_ms: Math.round(firstByteAt - began), pieces: pieces.length, streaming: canStreamAudio() };
    window.dispatchEvent(new CustomEvent("munshi:tts-timing", { detail }));
    console.debug("[munshi] voice timing", detail);
  };

  const cleanup = [];
  const handle = { cancel() { cancelled = true; abort.abort(); cleanup.forEach((fn) => { try { fn(); } catch { /* already gone */ } }); } };

  ask(0); ask(1);
  if (canStreamAudio()) playStreaming(); else playWhole();
  return handle;

  /** One <audio> fed by one MediaSource: the bytes of each piece are appended as they arrive, so sound starts on the first chunk. */
  function playStreaming() {
    const media = new MediaSource();
    const url = URL.createObjectURL(media);
    const el = new Audio();
    audio = el;
    el.src = url;
    cleanup.push(() => { el.pause(); URL.revokeObjectURL(url); });
    el.addEventListener("playing", reportTiming, { once: true });
    el.addEventListener("ended", () => { URL.revokeObjectURL(url); done(false); });
    el.addEventListener("error", () => done(true));
    media.addEventListener("sourceopen", async () => {
      let buffer;
      try { buffer = media.addSourceBuffer("audio/mpeg"); buffer.mode = "sequence"; } catch { done(true); return; }
      const idle = () => (buffer.updating ? new Promise((r) => buffer.addEventListener("updateend", r, { once: true })) : Promise.resolve());
      el.play().catch(() => {});
      try {
        for (let i = 0; i < pieces.length && !cancelled; i++) {
          const resp = await ask(i);
          ask(i + 1); ask(i + 2);
          const reader = resp.body.getReader();
          for (;;) {
            const { value, done: end } = await reader.read();
            if (end || cancelled) break;
            await idle();
            if (cancelled) return;
            buffer.appendBuffer(value);
          }
        }
        await idle();
        if (!cancelled && media.readyState === "open") media.endOfStream();
        if (!playedSomething && !cancelled) done(true);           // nothing ever reached the speaker
      } catch { if (!cancelled) done(true); }
    }, { once: true });
  }

  /** Where MediaSource cannot play mp3 (older iOS): each piece is downloaded whole, the next one already being fetched meanwhile. */
  async function playWhole() {
    try {
      for (let i = 0; i < pieces.length && !cancelled; i++) {
        const blob = await (await ask(i)).blob();
        ask(i + 1);
        if (cancelled) return;
        const url = URL.createObjectURL(blob);
        const el = new Audio(url);
        audio = el;
        cleanup.push(() => { el.pause(); URL.revokeObjectURL(url); });
        await new Promise((resolve, reject) => {
          el.onplaying = reportTiming;
          el.onended = resolve;
          el.onerror = () => reject(new Error("audio"));
          el.play().catch(reject);
        });
        URL.revokeObjectURL(url);
      }
      done(false);
    } catch { if (!cancelled) done(true); }
  }
}

/** Say something aloud: the server's voice for this language when there is one, otherwise the browser's. Returns whether anything will play. */
export function speak(text, lang = "en-IN", { onEnd, requestId } = {}) {
  if (!text) return false;
  stopSpeaking();
  if (server.api && canSpeakServer(lang)) {
    const mine = spokenToken;
    playback = startServerVoice(text, lang, {
      onEnd: () => { if (mine === spokenToken) onEnd?.(); },
      requestId,
      onFallback: () => { if (mine === spokenToken) browserSpeak(text, lang, onEnd); },
    });
    return true;
  }
  return browserSpeak(text, lang, onEnd);
}

export function stopSpeaking() {
  spokenToken += 1;
  if (playback) { playback.cancel(); playback = null; }
  if (audio) { audio.pause(); audio = null; }
  if (canSpeak) speechSynthesis.cancel();
}

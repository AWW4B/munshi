// Browser speech in and out. The product's own Urdu ASR/TTS will replace this behind the same interface.
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;

export const canListen = Boolean(Recognition);
export const canSpeak = "speechSynthesis" in window;

/** Start listening. Returns { stop, abort }. onResult gets the final text; onInterim the running transcript. */
export function listen({ lang = "ur-PK", onInterim, onResult, onEnd, onError } = {}) {
  if (!Recognition) { onError?.("unsupported"); return { stop() {}, abort() {} }; }
  const rec = new Recognition();
  rec.lang = lang;
  rec.interimResults = true;
  rec.maxAlternatives = 1;
  let finalText = "";
  rec.onresult = (event) => {
    let interim = "";
    for (let i = event.resultIndex; i < event.results.length; i++) {
      const text = event.results[i][0].transcript;
      if (event.results[i].isFinal) finalText += text; else interim += text;
    }
    onInterim?.((finalText + interim).trim());
  };
  rec.onerror = (e) => onError?.(e.error);
  rec.onend = () => { if (finalText.trim()) onResult?.(finalText.trim()); onEnd?.(); };
  try { rec.start(); } catch { onError?.("busy"); }
  return { stop: () => rec.stop(), abort: () => { finalText = ""; rec.abort(); } };
}

let currentUtterance;
export function speak(text, lang = "en-IN", { onEnd } = {}) {
  if (!canSpeak || !text) return false;
  speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = lang;
  const voices = speechSynthesis.getVoices();
  const prefix = lang.split("-")[0];
  utterance.voice = voices.find((v) => v.lang === lang) || voices.find((v) => v.lang.startsWith(prefix)) || null;
  utterance.rate = 0.95;
  utterance.onend = () => onEnd?.();
  utterance.onerror = () => onEnd?.();
  currentUtterance = utterance;
  speechSynthesis.speak(utterance);
  return true;
}
export function stopSpeaking() { if (canSpeak) speechSynthesis.cancel(); currentUtterance = null; }
export const isSpeaking = () => canSpeak && speechSynthesis.speaking;

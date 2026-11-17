// The mobile experience: one screen to talk to Munshi. Ask by voice or text, hear the answer, confirm entries.
import { h, icon, brandMark, openDialog, toast, switchEl, seg, previewTag, skeleton, fmtMoney, ago } from "/common/lib.js";
import { t, getLang, setLang, speechLang } from "/common/i18n.js";
import { canListen, canListenAny, canRecord, canSpeak, listen, recordAudio, speak, stopSpeaking } from "/common/voice.js";
import { actionErrorText, cellText, label, spokenText, friendlyError } from "/common/answer.js";
import { resultToast } from "/common/data.js";

const pref = (key, fallback) => { try { const v = localStorage.getItem(`munshi.${key}`); return v === null ? fallback : v === "1"; } catch { return fallback; } };
const setPref = (key, value) => { try { localStorage.setItem(`munshi.${key}`, value ? "1" : "0"); } catch { /* ignore */ } };

export function startMobile(root, ctx) {
  const { me, data } = ctx;
  const shop = () => me.shops?.[0];
  const state = { listening: null, typing: false, busy: false, voiceReplies: pref("voiceReplies", true), asked: 0 };

  const statusBtn = h("button", { class: "mx-status", type: "button", onclick: () => openMenuSheet() });
  const thread = h("main", { class: "mx-thread", "aria-live": "polite", "aria-label": t("Conversation") });
  const dock = h("footer", { class: "mx-dock" });
  const page = h("div", { class: "mx" },
    h("header", { class: "mx-bar" },
      h("div", { class: "brand" }, brandMark(), h("span", null, "Munshi")),
      statusBtn,
      h("button", { class: "btn btn-quiet btn-icon", type: "button", "aria-label": t("Menu"), onclick: () => openMenuSheet() }, icon("menu", 24))),
    thread, dock);
  root.replaceChildren(page);

  const scrollDown = () => requestAnimationFrame(() => thread.scrollTo({ top: thread.scrollHeight }));

  function paintStatus() {
    const online = shop()?.online;
    statusBtn.replaceChildren(h("span", { class: `dot ${online ? "dot-ok" : "dot-warn"}` }), online ? t("Shop online") : t("Shop offline"));
  }

  /* ---------- Empty state ---------- */
  function hello() {
    const ideas = (me.examples?.length ? me.examples : ["Who owes me more than 50,000?", "aaj ki bikri", "Low stock"]).slice(0, 4);
    const name = me.username.split(/[._-]/)[0].replace(/^./, (c) => c.toUpperCase());
    return h("section", { class: "mx-hello", dataset: { empty: "1" } },
      h("h1", null, t("Assalam o alaikum, {name}", { name }), h("span", null, t("What would you like to know?"))),
      h("div", { class: "mx-ideas" }, ideas.map((q) => h("button", { class: "mx-idea", type: "button", onclick: () => submit(q) }, icon("speaker", 20), h("span", { dir: "auto" }, q), icon("arrow-right", 18)))));
  }

  /* ---------- Messages ---------- */
  function addUser(text) {
    thread.querySelector("[data-empty]")?.remove();
    thread.append(h("div", { class: "mx-q", dir: "auto" }, text));
    scrollDown();
  }

  function records(msg) {
    const [first, ...rest] = msg.columns;
    const titleIndex = msg.rows[0] && typeof msg.rows[0][0] === "string" ? 0 : -1;
    return h("div", { class: "mx-records" }, msg.rows.map((row) => h("div", { class: "mx-record" },
      titleIndex === 0 && h("div", { class: "mx-record-title", dir: "auto" }, row[0]),
      h("dl", null, row.map((v, i) => (i === 0 && titleIndex === 0 ? null : [h("dt", null, label(msg.columns[i])), h("dd", { class: "num" }, cellText(v, msg.column_types?.[i]))])).flat()))));
  }

  function answerBlock(msg, spoken) {
    const hasRows = msg.kind === "result" && msg.rows.length > 0;
    const listenBtn = canSpeak && h("button", { class: "btn btn-secondary", type: "button", onclick: () => speak(spokenText(msg), speechLang(), { requestId: msg.request_id }) }, icon("speaker", 20), t("Listen"));
    let open = false;
    let list = null;
    const toggle = hasRows ? h("button", { class: "btn btn-quiet", type: "button", "aria-expanded": "false" }, t("Show {n} records", { n: msg.rows.length }), icon("chevron-down", 18)) : null;
    toggle?.addEventListener("click", () => {
      open = !open;
      toggle.setAttribute("aria-expanded", String(open));
      toggle.replaceChildren(open ? t("Hide records") : t("Show {n} records", { n: msg.rows.length }), icon(open ? "chevron-up" : "chevron-down", 18));
      if (open) { list = records(msg); block.append(list); scrollDown(); } else list?.remove();
    });
    const block = h("section", { class: "mx-a" },
      h("p", { class: `answer${msg.kind === "message" ? " plain" : ""}`, dir: "auto" }, msg.answer),
      (listenBtn || toggle) && h("div", { class: "mx-actions" }, listenBtn, toggle),
      hasRows && h("p", { class: "mx-source" }, t("From your shop records"), msg.truncated ? ` · ${t("first {n} shown", { n: msg.rows.length })}` : ""));
    if ((spoken || state.voiceReplies) && msg.kind !== "message") speak(spokenText(msg), speechLang(), { requestId: msg.request_id });
    return block;
  }

  const show = (msg, spoken) => (msg.kind === "draft" ? draftBlock(msg) : msg.kind === "confirm" ? confirmBlock(msg) : answerBlock(msg, spoken));

  /** "Did you mean ...?" when Munshi is not sure what was said. Yes runs what it understood; Change lets the owner say it again. */
  function confirmBlock(msg) {
    const card = h("section", { class: "mx-draft" });
    card.append(
      h("h3", { dir: "auto" }, msg.answer),
      h("button", { class: "btn btn-quiet", type: "button", onclick: () => speak(msg.answer, speechLang(), { requestId: msg.request_id }) }, icon("speaker", 20), t("Hear it again")),
      h("div", { class: "mx-confirm", role: "group", "aria-label": t("Is this right?") },
        h("button", { class: "btn btn-primary", type: "button", onclick: async () => {
          card.querySelectorAll("button").forEach((b) => { b.disabled = true; });
          try { const next = await data.confirmAsk(msg.confirm_token, shop()?.id); card.replaceWith(show(next, true)); }
          catch (error) { card.replaceWith(problemBlock(error, () => { thread.append(confirmBlock(msg)); })); }
          scrollDown();
        } }, t("Yes")),
        h("button", { class: "btn btn-secondary", type: "button", onclick: () => { card.remove(); stopSpeaking(); startTyping(msg.heard); } }, t("Change"))));
    if (state.voiceReplies) speak(msg.answer, speechLang(), { requestId: msg.request_id });
    return card;
  }

  function problemBlock(error, retry) {
    const info = friendlyError(error);
    if (info.offline && shop()) { shop().online = false; paintStatus(); }
    return h("section", { class: "mx-problem", role: "alert" },
      h("h3", null, icon("alert", 20), info.title), h("p", null, info.body),
      info.retry && h("div", { class: "mx-actions" }, h("button", { class: "btn btn-secondary", type: "button", onclick: retry }, icon("refresh", 18), t("Try again"))));
  }

  function draftBlock(msg) {
    const draft = msg.draft;
    let finished = false;
    const card = h("section", { class: "mx-draft" });
    const paint = (outcome) => {
      if (outcome) {
        card.replaceChildren(h("header", null, h("span", null, draft.kind), msg.preview && previewTag(t("Sample draft. Nothing is saved yet."))),
          h("div", { class: "done" }, icon(outcome === "saved" ? "check" : "x", 22), outcome === "saved" ? t("Saved") : t("Cancelled")),
          outcome === "saved" && h("div", { class: "mx-actions" }, h("button", { class: "btn btn-quiet", type: "button", onclick: async () => { const r = await data.undoEntry(draft.id); resultToast(r, t("Undone"), t("Preview only: nothing was changed.")); paint("cancelled"); } }, icon("undo", 18), t("Undo"))));
        return;
      }
      card.replaceChildren(
        h("header", null, h("span", null, draft.kind), msg.preview && previewTag(t("Sample draft. Nothing is saved yet."))),
        h("h3", { dir: "auto" }, draft.party),
        h("ul", null, draft.lines.map((l) => h("li", { class: "num" }, `${l.quantity} ${l.unit} ${l.product} · ${fmtMoney(l.price)} ${t("each")}`))),
        h("div", { class: "total" }, h("span", null, t("Total")), h("span", { class: "num" }, fmtMoney(draft.total))),
        h("button", { class: "btn btn-quiet", type: "button", onclick: () => speak(draft.spoken, speechLang()) }, icon("speaker", 20), t("Hear it again")),
        h("div", { class: "mx-confirm", role: "group", "aria-label": t("Is this right?") },
          h("button", { class: "btn btn-primary", type: "button", onclick: async () => { if (finished) return; finished = true; try { const r = await data.confirmDraft(draft.id); resultToast(r, t("Saved"), t("Preview only: nothing was saved.")); paint("saved"); } catch (error) { finished = false; toast(actionErrorText(error), { tone: "error" }); } } }, t("Yes")),
          h("button", { class: "btn btn-secondary", type: "button", onclick: () => { finished = true; paint("cancelled"); startTyping(draft.heard); } }, t("Change")),
          h("button", { class: "btn btn-secondary", type: "button", onclick: () => { finished = true; stopSpeaking(); paint("cancelled"); } }, t("No"))));
    };
    paint();
    if (state.voiceReplies) speak(draft.spoken, speechLang());
    return card;
  }

  async function submit(question, { spoken = false, sttConfidence = 0 } = {}) {
    question = question.trim();
    if (!question || state.busy) return;
    state.busy = true;
    stopSpeaking();
    addUser(question);
    const thinking = h("div", { class: "mx-thinking" }, h("span", { class: "bars-live" }, [1, 2, 3, 4, 5].map(() => h("i"))), t("Checking your shop records…"));
    thread.append(thinking);
    scrollDown();
    try {
      const msg = await data.ask(question, shop()?.id, { sttConfidence });
      if (shop() && !shop().online) { shop().online = true; paintStatus(); }
      thinking.replaceWith(show(msg, spoken));
    } catch (error) {
      thinking.replaceWith(problemBlock(error, () => { state.busy = false; submit(question, { spoken }); }));
    }
    state.busy = false;
    state.asked += 1;
    scrollDown();
  }

  async function submitVoice(blob) {
    if (state.busy) return;
    state.busy = true;
    stopSpeaking();
    thread.querySelector("[data-empty]")?.remove();
    const bubble = h("div", { class: "mx-q", dir: "auto" }, "…");
    const thinking = h("div", { class: "mx-thinking" }, h("span", { class: "bars-live" }, [1, 2, 3, 4, 5].map(() => h("i"))), t("Checking your shop records…"));
    thread.append(bubble, thinking);
    scrollDown();
    try {
      const msg = await data.askVoice(blob, shop()?.id);
      if (shop() && !shop().online) { shop().online = true; paintStatus(); }
      bubble.textContent = msg.heard || "…";                        // what the recogniser heard, as the owner's side of the conversation
      thinking.replaceWith(show(msg, true));
    } catch (error) {
      thinking.replaceWith(problemBlock(error, () => { bubble.remove(); state.busy = false; submitVoice(blob); }));
    }
    state.busy = false;
    state.asked += 1;
    scrollDown();
  }

  /* ---------- Dock ---------- */
  function idleDock() {
    dock.replaceChildren(
      h("div", { class: "mx-dock-row" },
        h("button", { class: "side", type: "button", "aria-label": t("Type instead"), onclick: () => startTyping() }, icon("keyboard", 24)),
        h("button", { class: "mx-mic", type: "button", "aria-label": t("Tap to speak"), onclick: startListening }, icon("mic", 36)),
        h("button", { class: "side", type: "button", "aria-label": t("Photo of a bill"), onclick: pickPhoto }, icon("camera", 24))),
      h("p", { class: "mx-hint" }, canListenAny() ? t("Tap and speak") : t("Voice is not available in this browser. Type instead.")));
  }

  function startListening() {
    if (!canListenAny()) { startTyping(); return; }
    stopSpeaking();
    const transcript = h("div", { class: "mx-transcript", dir: "auto", "data-placeholder": t("Listening…") });
    let session;
    const done = () => { state.listening = null; idleDock(); };
    const onError = (code) => {
      done();
      if (code === "not-allowed" || code === "service-not-allowed") toast(t("Allow the microphone to speak to Munshi."), { tone: "error" });
      else if (code === "no-speech") toast(t("I did not hear anything. Try again."));
      else if (code !== "aborted") toast(t("Voice did not work. You can type instead."), { tone: "error" });
    };
    // The server's speech service when it has one (it keeps the recogniser's own confidence); the browser's otherwise.
    session = canRecord()
      ? recordAudio({ onDone: (blob) => { done(); submitVoice(blob); }, onError })
      : listen({
        lang: speechLang(),
        onInterim: (text) => { transcript.textContent = text; },
        onResult: (text, confidence) => { done(); submit(text, { spoken: true, sttConfidence: confidence }); },
        onEnd: () => { if (state.listening) done(); },
        onError,
      });
    state.listening = session;
    dock.replaceChildren(h("div", { class: "mx-listening" },
      h("span", { class: "bars-live" }, [1, 2, 3, 4, 5].map(() => h("i"))),
      transcript,
      h("div", { class: "mx-listen-actions" },
        h("button", { class: "btn btn-secondary btn-icon cancel", type: "button", "aria-label": t("Cancel"), onclick: () => { session.abort(); done(); } }, icon("x", 22)),
        h("button", { class: "mx-mic is-live", type: "button", "aria-label": t("Done speaking"), onclick: () => session.stop() }, icon("stop", 30))),
      h("p", { class: "mx-hint" }, t("Tap the square when you are done"))));
  }

  function startTyping(prefill = "") {
    const input = h("input", { class: "input", type: "text", dir: "auto", maxlength: 500, autocomplete: "off", enterkeyhint: "send", "aria-label": t("Your question"), placeholder: t("Type your question"), value: prefill });
    const send = () => { const q = input.value; if (q.trim()) { idleDock(); submit(q); } };
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") send(); });
    dock.replaceChildren(h("div", { class: "mx-type" },
      h("button", { class: "btn btn-secondary btn-icon", type: "button", "aria-label": t("Back to voice"), onclick: idleDock }, icon(canListen ? "mic" : "x", 22)),
      input,
      h("button", { class: "btn btn-primary btn-icon", type: "button", "aria-label": t("Send"), onclick: send }, icon("send", 22))));
    input.focus();
  }

  function pickPhoto() {
    const file = h("input", { type: "file", accept: "image/*", capture: "environment", hidden: true });
    file.addEventListener("change", async () => {
      if (!file.files[0]) return;
      addUser(t("Photo of a bill"));
      const thinking = h("div", { class: "mx-thinking" }, skeleton(1), t("Reading the page…"));
      thread.append(thinking);
      scrollDown();
      try {
        const r = await data.scanBill(file.files[0]);
        const rows = r.data.rows;
        const total = rows.reduce((a, x) => a + x.amount, 0);
        thinking.replaceWith(draftBlock({ preview: r.preview, draft: { id: r.data.draft_id ?? "scan", kind: t("From a photo"), party: r.data.page, lines: rows.map((x) => ({ product: x.party + ": " + x.detail, quantity: 1, unit: "", price: x.amount })), total, spoken: t("I found {n} entries on this page, {total} in all. Shall I save them?", { n: rows.length, total: fmtMoney(total) }), heard: "" } }));
      } catch (error) { thinking.replaceWith(problemBlock(error, pickPhoto)); }
      scrollDown();
    });
    document.body.append(file);
    file.click();
    setTimeout(() => file.remove(), 60000);
  }

  /* ---------- Menu ---------- */
  async function openMenuSheet() {
    const recent = h("div", { class: "mx-recent" });
    const langSeg = seg([{ id: "en", label: "English" }, { id: "ur", label: "اردو" }], getLang(), (id) => { setLang(id); sheet.close(); ctx.restart(); });
    const body = h("div", { class: "stack-lg" },
      h("div", { class: "spread" }, h("div", null, h("div", { class: "list-title" }, shop()?.name ?? "-"), h("div", { class: "list-sub" }, shop()?.online ? t("Your shop computer is connected") : t("Your shop computer is offline"))), h("span", { class: `dot ${shop()?.online ? "dot-ok" : "dot-warn"}` })),
      data.sampleOn() && h("div", { class: "banner banner-warn" }, icon("info", 18), h("p", null, t("You are viewing sample data."), " ", h("button", { class: "link-btn", type: "button", onclick: () => { data.setSample(false); sheet.close(); ctx.restart(); } }, t("Use real data")))),
      h("div", { class: "mx-sheet-section" }, h("h3", null, t("Language")), langSeg.el),
      h("div", { class: "spread" }, h("div", null, h("div", { class: "list-title" }, t("Speak the answers")), h("div", { class: "list-sub" }, t("Read replies aloud"))), switchEl({ checked: state.voiceReplies, label: t("Speak the answers"), onChange: (on) => { state.voiceReplies = on; setPref("voiceReplies", on); if (!on) stopSpeaking(); } })),
      h("button", { class: "btn btn-secondary btn-lg", type: "button", onclick: () => { sheet.close(); location.hash = "#/records"; } }, icon("list", 20), t("Records")),
      h("div", { class: "mx-sheet-section" }, h("h3", null, t("Recent questions")), recent),
      h("button", { class: "btn btn-secondary btn-lg", type: "button", onclick: () => ctx.logout() }, icon("logout", 20), t("Log out")));
    const sheet = openDialog({ variant: "sheet", title: t("Munshi"), body });
    try {
      const items = (await data.history()).slice(0, 6);
      recent.replaceChildren(...(items.length ? items.map((i) => h("button", { type: "button", onclick: () => { sheet.close(); submit(i.question); } }, icon("clock", 18), h("span", { class: "grow", dir: "auto" }, i.question), h("span", { class: "faint" }, ago(i.created_at)))) : [h("p", { class: "muted" }, t("Nothing yet. Your questions will appear here."))]));
    } catch { recent.replaceChildren(h("p", { class: "muted" }, t("Could not load your questions."))); }
  }

  paintStatus();
  thread.append(hello());
  idleDock();
  return () => { state.listening?.abort(); stopSpeaking(); };
}

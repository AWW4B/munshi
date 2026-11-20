// Ask: a conversation with the shop's records. Every figure comes from the rows shown under the answer.
import { h, icon, toast, fmtMoney, fmtNumber, ago, toCsv, downloadText } from "/common/lib.js";
import { t, speechLang, getLang } from "/common/i18n.js";
import { niceMax } from "/common/scale.js";
import { shortAmount } from "/common/format.js";
import { measure, money } from "/common/visual.js";
import { canListenAny, canRecord, canSpeak, listen, recordAudio, speak, stopSpeaking } from "/common/voice.js";
import { actionErrorText, cellText, label, spokenText, friendlyError } from "/common/answer.js";
import { resultToast } from "/common/data.js";
import { pageHead } from "../ui.js";

const ROWS_SHOWN = 8;

export default async function ask(page, route, ctx) {
  const { me, data } = ctx;
  const shop = me.shops?.[0];
  const thread = h("div", { class: "convo", "aria-live": "polite" });
  const recents = h("ul", { class: "list recents" });
  const newChatBtn = h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: () => startNewChat() }, icon("plus", 16), t("New chat"));
  let busy = false;
  let session = null;

  const input = h("input", { class: "ask-input", type: "text", dir: "auto", maxlength: 500, autocomplete: "off", "aria-label": t("Your question"), placeholder: t("Ask about customers, sales, stock or expiry") });
  const voiceWave = h("div", { class: "ask-wave", hidden: true, "aria-live": "polite" },
    h("span", { class: "bars-live", "aria-hidden": "true" }, [1, 2, 3, 4, 5].map(() => h("i"))),
    h("span", { class: "ask-wave-text" }, t("Listening…")));
  let listeningMode = "";
  const showListening = (label = t("Listening…")) => {
    listeningMode = label;
    voiceWave.querySelector(".ask-wave-text").textContent = label;
    voiceWave.hidden = false;
    input.hidden = true;
    hero.classList.add("is-listening");
    mic?.classList.add("is-live");
  };
  const hideListening = () => {
    voiceWave.hidden = true;
    input.hidden = false;
    hero.classList.remove("is-listening");
    mic?.classList.remove("is-live");
    listeningMode = "";
  };
  const onVoiceError = (code) => {
    session = null;
    hideListening();
    if (code === "not-allowed" || code === "service-not-allowed") toast(t("Allow the microphone to speak to Munshi."), { tone: "error" });
    else if (code === "no-speech") toast(t("I did not hear anything. Try again."));
    else if (code !== "aborted") toast(t("Voice did not work. You can type instead."), { tone: "error" });
  };
  const mic = canListenAny() && h("button", { class: "btn btn-quiet btn-icon", type: "button", "aria-label": t("Speak"), onclick: () => {
    if (session) { session.stop(); return; }
    stopSpeaking();
    showListening();
    session = canRecord()
      ? recordAudio({ onDone: (blob) => { showListening(t("Understanding…")); submitVoice(blob); }, onError: onVoiceError })
      : listen({
        lang: speechLang(),
        onInterim: () => {},
        onResult: (x, confidence) => {
          session = null;
          hideListening();
          input.value = x;
          setTimeout(() => submit(x, confidence), 450);
        },
        onEnd: () => { if (session) { session = null; hideListening(); } },
        onError: onVoiceError,
      });
  } }, icon("mic", 20));
  const sendBtn = h("button", { class: "btn btn-primary", type: "button", onclick: () => submit(input.value) }, t("Ask"), icon("arrow-right", 18));
  input.addEventListener("keydown", (e) => { if (e.key === "Enter") submit(input.value); });
  const hero = h("div", { class: "ask-hero" }, input, voiceWave, mic, sendBtn);

  const examples = (me.examples?.length ? me.examples : []).map((q) => h("button", { class: "chip", type: "button", dir: "auto", onclick: () => submit(q) }, q));
  const hello = h("div", { class: "convo-empty" }, h("h2", null, t("What would you like to know?")), h("p", { class: "muted" }, t("Ask in English, Urdu or Roman Urdu. Every answer shows the records behind it.")), h("div", { class: "row" }, examples));

  page.replaceChildren(
    pageHead({ title: t("Ask"), subtitle: t("Your shop's records, in plain words.") }),
    h("div", { class: "ask-layout" },
      h("div", { class: "ask-main" }, thread, h("div", { class: "composer" }, hero)),
      h("aside", { class: "ask-side" }, h("div", { class: "row" }, h("h2", { class: "grow" }, t("Chats")), newChatBtn), recents)));
  thread.append(hello);

  /* ---------- Chats: list, reopen, delete ---------- */
  const removeButton = (label, onClick) => h("button", { class: "btn btn-quiet btn-icon btn-sm", type: "button", title: label, "aria-label": label, onclick: onClick }, icon("trash", 16));

  async function loadChats() {
    try {
      const chats = await data.chats();
      recents.replaceChildren(...(chats.length ? chats.map((c) => h("li", { class: "row", "data-chat": c.id },
        h("button", { class: "recent-btn grow", type: "button", dir: "auto", "aria-current": c.id === data.currentChat() ? "true" : null, onclick: () => openChat(c.id) },
          h("span", null, c.title || t("New chat")), h("small", { class: "faint" }, ago(c.updated_at))),
        removeButton(t("Delete this chat"), async () => {
          if (!confirm(t("Delete this whole chat? This cannot be undone."))) return;
          try { await data.deleteChat(c.id); } catch (error) { toast(actionErrorText(error), { tone: "error" }); return; }
          if (c.id === data.currentChat()) startNewChat();
          loadChats();
        }))) : [h("li", { class: "recents-empty muted" }, t("Your chats will appear here."))]));
    } catch { /* the list is a convenience: asking still works */ }
  }

  function startNewChat() {
    data.newChat();
    thread.replaceChildren(hello);
    input.focus();
    loadChats();
  }

  /** A saved exchange: the question and the answer's sentence (the tables are looked up again by asking again). */
  function savedExchange(chatId, question, answer) {
    const box = h("section", { class: "exchange" });
    const del = removeButton(t("Delete this question and its answer"), async () => {
      try { await data.deleteMessage(chatId, question.id); } catch (error) { toast(actionErrorText(error), { tone: "error" }); return; }
      box.remove();
      if (!thread.querySelector(".exchange")) startNewChat(); else loadChats();
    });
    box.append(h("div", { class: "row" }, h("p", { class: "exchange-q grow", dir: "auto" }, question.content), del),
      answer && h("div", { class: "exchange-a" }, h("div", { class: "answer" }, h("p", { class: "answer-lead read", dir: "auto" }, answer.content))));
    return box;
  }

  async function openChat(id) {
    try {
      const chat = await data.chat(id);
      data.openChat(id);
      const boxes = [];
      for (let i = 0; i < chat.messages.length; i++) {
        const m = chat.messages[i];
        if (m.role !== "user") continue;
        const next = chat.messages[i + 1];
        boxes.push(savedExchange(id, m, next?.role === "assistant" ? next : null));
      }
      thread.replaceChildren(...(boxes.length ? boxes : [hello]));
      loadChats();
      input.focus();
    } catch (error) { toast(actionErrorText(error), { tone: "error" }); }
  }

  /** After a live answer: find its saved question, so it can be deleted without leaving the page. */
  async function allowDelete(exchange) {
    const chatId = data.currentChat();
    if (!chatId) return;
    try {
      const chat = await data.chat(chatId);
      const last = [...chat.messages].reverse().find((m) => m.role === "user");
      if (!last || exchange.querySelector(".exchange-del")) return;
      const del = removeButton(t("Delete this question and its answer"), async () => {
        try { await data.deleteMessage(chatId, last.id); } catch (error) { toast(actionErrorText(error), { tone: "error" }); return; }
        exchange.remove();
        if (!thread.querySelector(".exchange")) startNewChat(); else loadChats();
      });
      del.classList.add("exchange-del");
      exchange.querySelector(".exchange-q")?.after(del);
    } catch { /* deletion is offered only when the chat can be read */ }
  }

  /* ---------- Answer pieces ---------- */
  const numericIndex = (msg) => msg.rows[0]?.findIndex((v, i) => i > 0 && typeof v === "number") ?? -1;
  const chartable = (msg) => msg.kind === "result" && msg.rows.length >= 2 && msg.rows.length <= 12 && typeof msg.rows[0][0] === "string" && numericIndex(msg) > 0;

  function table(msg, all) {
    const rows = all ? msg.rows : msg.rows.slice(0, ROWS_SHOWN);
    return h("div", { class: "table-wrap" }, h("table", { class: "table" },
      h("thead", null, h("tr", null, msg.columns.map((c, i) => h("th", { class: typeof msg.rows[0][i] === "number" ? "num" : "" }, label(c))))),
      h("tbody", null, rows.map((r) => h("tr", null, r.map((v, i) => h("td", { class: typeof v === "number" ? "num" : i === 0 ? "cell-main" : "", dir: typeof v === "string" ? "auto" : null }, cellText(v, msg.column_types?.[i]))))))));
  }

  /** A ranked answer drawn to one scale: name, bar, exact figure. Negative values cannot be drawn this way, so they get no drawing. */
  function ranked(msg) {
    const k = numericIndex(msg);
    if (msg.rows.some((r) => r[k] < 0)) return null;
    const scale = niceMax(Math.max(...msg.rows.map((r) => r[k]), 1));
    const isMoney = msg.column_types?.[k] === "pkr";
    return h("div", { class: "stack" },
      h("div", { class: "ranked" }, msg.rows.map((r) => h("div", { class: "ranked-row" },
        h("span", { class: "ranked-name", dir: "auto", title: String(r[0]) }, r[0]),
        measure({ parts: [{ key: "v", value: r[k], pattern: "solid", tone: "ink" }], scale, compact: true, label: `${r[0]}: ${cellText(r[k], msg.column_types?.[k])}`, format: isMoney ? shortAmount : (n) => fmtNumber(n) }),
        isMoney ? money(r[k]) : h("span", { class: "figure" }, cellText(r[k], msg.column_types?.[k]))))),
      h("p", { class: "scale-note" }, h("span", { class: "scale-caption" }, t("Same scale for every row"), h("bdi", { dir: "ltr" }, `0 – ${isMoney ? shortAmount(scale, getLang()) : fmtNumber(scale)}`))));
  }

  function explainText(msg) {
    const k = numericIndex(msg);
    if (k < 0 || msg.rows.length < 2) return msg.answer;
    const total = msg.rows.reduce((a, r) => a + r[k], 0);
    const top = msg.rows.reduce((a, r) => (r[k] > a[k] ? r : a));
    const share = Math.round((top[k] / total) * 100);
    const money = msg.column_types?.[k] === "pkr";
    const fmt = (v) => (money ? fmtMoney(v) : fmtNumber(v));
    return t("{n} records, {total} in all. The biggest is {name} at {value}, which is {share}% of the total.", { n: msg.rows.length, total: fmt(total), name: top[0], value: fmt(top[k]), share });
  }

  function answerBlock(msg) {
    const hasRows = msg.kind === "result" && msg.rows.length > 0;
    const visual = hasRows && chartable(msg) ? ranked(msg) : null;
    const body = h("div", { class: "answer-body" });
    let showAll = false;
    let open = !visual;
    const toggle = visual && h("button", { class: "link-btn say-toggle", type: "button", "aria-expanded": "false", onclick: () => { open = !open; toggle.setAttribute("aria-expanded", String(open)); paint(); } });
    const paint = () => {
      if (toggle) toggle.replaceChildren(icon("table", 16), open ? t("Hide the records") : msg.rows.length === 1 ? t("Show 1 record") : t("Show {n} records", { n: msg.rows.length }));
      body.replaceChildren(open && table(msg, showAll),
        open && msg.rows.length > ROWS_SHOWN && h("button", { class: "link-btn", type: "button", onclick: () => { showAll = !showAll; paint(); } }, showAll ? t("Show fewer") : t("Show all {n}", { n: msg.rows.length })));
    };
    if (hasRows) paint();

    const explanation = h("div", { class: "explanation", hidden: true });
    const actions = h("div", { class: "answer-actions" },
      canSpeak && h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: () => speak(spokenText(msg), speechLang()) }, icon("speaker", 16), t("Listen")),
      hasRows && h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: async (e) => {
        const r = await data.explain("rows", explainText(msg));
        explanation.replaceChildren(icon("info", 16), h("p", null, r.data.text));
        explanation.hidden = false;
        speak(r.data.text, speechLang());
      } }, icon("info", 16), t("Explain")),
      hasRows && h("button", { class: "btn btn-quiet btn-sm", type: "button", onclick: () => downloadText("munshi-answer.csv", toCsv(msg.columns.map(label), msg.rows.map((r) => r.map((v, i) => cellText(v, msg.column_types?.[i]))))) }, icon("download", 16), t("Download")));

    return h("div", { class: "answer" },
      h("p", { class: "answer-lead read", dir: "auto" }, msg.answer),
      visual, toggle, body, explanation,
      hasRows && h("p", { class: "answer-source faint" }, t("From your shop records"), " · ", msg.route === "llm" ? t("AI-planned lookup") : t("standard lookup"), msg.truncated ? ` · ${t("first {n} shown", { n: msg.rows.length })}` : ""),
      actions);
  }

  function draftBlock(msg) {
    const d = msg.draft;
    const card = h("div", { class: "draft" });
    const paint = (outcome) => {
      if (outcome) { card.replaceChildren(h("div", { class: "draft-done" }, icon(outcome === "saved" ? "check" : "x", 20), outcome === "saved" ? (msg.preview ? t("Demo: nothing was saved.") : t("Saved")) : t("Cancelled"))); return; }
      card.replaceChildren(
        h("div", { class: "draft-head" }, h("b", null, d.kind), msg.preview && h("span", { class: "tag" }, t("Demo"))),
        h("h3", { dir: "auto" }, d.party),
        h("ul", { class: "list" }, d.lines.map((l) => h("li", null, h("span", { class: "grow", dir: "auto" }, `${l.quantity} ${l.unit} ${l.product}`), h("span", { class: "muted" }, money(l.price), ` ${t("each")}`)))),
        h("div", { class: "draft-total" }, h("span", null, t("Total")), h("b", null, money(d.total))),
        h("div", { class: "answer-actions" },
          h("button", { class: "btn btn-primary", type: "button", onclick: async () => { try { const r = await data.confirmDraft(d.id); resultToast(r, t("Saved")); paint("saved"); } catch (error) { toast(actionErrorText(error), { tone: "error" }); } } }, t("Confirm")),
          h("button", { class: "btn btn-secondary", type: "button", onclick: () => { paint("cancelled"); input.value = d.heard ?? ""; input.focus(); } }, t("Change")),
          h("button", { class: "btn btn-quiet", type: "button", onclick: () => paint("cancelled") }, t("Cancel")),
          canSpeak && h("button", { class: "btn btn-quiet", type: "button", onclick: () => speak(d.spoken, speechLang()) }, icon("speaker", 16), t("Read it back"))));
    };
    paint();
    return card;
  }

  /** "Did you mean ...?" shown when Munshi is not sure what was said. Yes runs what it understood; Change lets the owner say it again. */
  function confirmBlock(msg, slot) {
    return h("div", { class: "draft", role: "group", "aria-label": t("Is this right?") },
      h("p", { class: "answer-lead", dir: "auto" }, msg.answer),
      h("div", { class: "answer-actions" },
        h("button", { class: "btn btn-primary", type: "button", onclick: async (e) => {
          e.currentTarget.disabled = true;
          try { const next = await data.confirmAsk(msg.confirm_token, shop?.id); slot.replaceChildren(next.kind === "draft" ? draftBlock(next) : next.kind === "confirm" ? confirmBlock(next, slot) : answerBlock(next)); }
          catch (error) { slot.replaceChildren(problemBlock(error, () => slot.replaceChildren(confirmBlock(msg, slot)))); }
        } }, t("Yes")),
        h("button", { class: "btn btn-secondary", type: "button", onclick: () => { input.value = msg.heard ?? ""; input.focus(); } }, t("Change")),
        canSpeak && h("button", { class: "btn btn-quiet", type: "button", onclick: () => speak(msg.answer, speechLang()) }, icon("speaker", 16), t("Read it back"))));
  }

  function problemBlock(error, retry) {
    const info = friendlyError(error);
    return h("div", { class: "banner banner-warn", role: "alert" }, icon("alert", 18), h("div", null, h("b", null, info.title), h("p", null, info.body)), info.retry && h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: retry }, t("Try again")));
  }

  async function submit(question, sttConfidence = 0) {
    question = (question ?? "").trim();
    if (!question || busy) return;
    busy = true;
    stopSpeaking();
    hello.remove();
    input.value = "";
    const slot = h("div", { class: "exchange-a" }, h("span", { class: "sk sk-w-60" }), h("span", { class: "sk sk-w-30" }));
    const exchange = h("section", { class: "exchange" }, h("p", { class: "exchange-q", dir: "auto" }, question), slot);
    thread.append(exchange);
    exchange.scrollIntoView({ block: "nearest", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    try {
      const msg = await data.ask(question, shop?.id, { sttConfidence });
      slot.replaceChildren(msg.kind === "draft" ? draftBlock(msg) : msg.kind === "confirm" ? confirmBlock(msg, slot) : answerBlock(msg));
      allowDelete(exchange);
      loadChats();
    } catch (error) {
      slot.replaceChildren(problemBlock(error, () => { exchange.remove(); busy = false; submit(question); }));
    }
    busy = false;
    exchange.scrollIntoView({ block: "nearest", behavior: "auto" });
  }

  async function submitVoice(blob) {
    if (busy) { session = null; hideListening(); return; }
    busy = true;
    stopSpeaking();
    hello.remove();
    const slot = h("div", { class: "exchange-a" }, h("span", { class: "sk sk-w-60" }), h("span", { class: "sk sk-w-30" }));
    const exchange = h("section", { class: "exchange" }, h("p", { class: "exchange-q", dir: "auto" }, "…"), slot);
    thread.append(exchange);
    exchange.scrollIntoView({ block: "nearest", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    try {
      const msg = await data.askVoice(blob, shop?.id);
      const heard = msg.heard || "";
      input.value = heard;
      exchange.querySelector(".exchange-q").textContent = heard || "…";
      slot.replaceChildren(msg.kind === "draft" ? draftBlock(msg) : msg.kind === "confirm" ? confirmBlock(msg, slot) : answerBlock(msg));
      allowDelete(exchange);
      loadChats();
    } catch (error) {
      slot.replaceChildren(problemBlock(error, () => { exchange.remove(); busy = false; submitVoice(blob); }));
    }
    session = null;
    hideListening();
    busy = false;
    exchange.scrollIntoView({ block: "nearest", behavior: "auto" });
  }

  loadChats();

  if (route.query.q) submit(route.query.q); else input.focus();
  return () => { session?.abort(); stopSpeaking(); };
}

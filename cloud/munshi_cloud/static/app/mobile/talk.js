// The phone is the owner's counter tool. Five jobs: ask, record an entry, check a customer, approve waiting entries, see the connection.
import { h, icon, brandMark, openDialog, toast, seg, fmtMoney, fmtDate } from "/common/lib.js";
import { t, getLang, setLang, speechLang } from "/common/i18n.js";
import { getTheme, setTheme } from "/common/theme.js";
import { canListenAny, canRecord, listen, recordAudio, speak, stopSpeaking } from "/common/voice.js";
import { actionErrorText, cellText, label, spokenText, friendlyError } from "/common/answer.js";
import { polarity } from "/common/agentrules.js";
import { run as runOnApi } from "/common/agentphone.js";

const bars = () => h("span", { class: "bars-live" }, [1, 2, 3, 4, 5].map(() => h("i")));
const sheetOf = (title, ...kids) => openDialog({ variant: "sheet", title, body: h("div", { class: "mxs" }, kids) });

export function startMobile(root, ctx) {
  const { me, data } = ctx;
  const shop = () => me.shops?.[0];
  const isOwner = me.role === "owner";
  const state = { listening: null, busy: false, waiting: 0, micBlocked: false, conversing: false, yesNo: null };
  // Hands-free: after a spoken answer is read out, listen again, until the owner cancels or says nothing.
  const keepTalking = () => { if (state.conversing && !state.busy && !state.listening) startListening(); };

  const statusBtn = h("button", { class: "mx-status", type: "button", onclick: () => toast(shop()?.online ? t("Your shop computer is connected") : t("Your shop computer is offline")) });
  const notes = h("div", { class: "mx-notes" });
  const stage = h("div", { class: "mx-stage", "aria-live": "polite" });
  const main = h("main", { class: "mx-thread" }, notes, stage);
  const chips = h("div", { class: "mx-chips" });
  const input = h("input", { class: "mx-input", type: "text", dir: "auto", maxlength: 500, autocomplete: "off", enterkeyhint: "send", "aria-label": t("Your question"), placeholder: t("Type your question") });
  const sendBtn = h("button", { class: "mx-send", hidden: true, type: "button", "aria-label": t("Send"), onclick: () => send() }, icon("send", 22));
  const micBtn = h("button", { class: "mx-mic", type: "button", "aria-label": t("Tap to speak"), onclick: () => { state.conversing = true; startListening(); } }, icon("mic", 32));
  const dock = h("footer", { class: "mx-dock" });
  root.replaceChildren(h("div", { class: "mx" },
    h("header", { class: "mx-bar" }, h("div", { class: "brand" }, brandMark(), h("span", null, shop()?.name ?? "Munshi")), statusBtn,
      h("button", { class: "mx-icon", type: "button", "aria-label": t("Menu"), onclick: () => openMenu() }, icon("menu", 24))),
    main, dock));

  const scrollTop = () => main.scrollTo({ top: 0 });
  const online = () => shop()?.online !== false;

  /* ---------- Connection, banners, waiting count ---------- */
  function paintNotes() {
    statusBtn.replaceChildren(h("span", { class: `dot ${online() ? "dot-ok" : "dot-warn"}` }), online() ? t("Shop online") : t("Shop offline"));
    notes.replaceChildren(
      !online() && h("p", { class: "mx-note warn", role: "status" }, h("b", null, t("Your shop computer is offline")), " ", t("Switch it on and connect it to the internet. Entries cannot be saved until then.")),
      !canListenAny() && h("p", { class: "mx-note" }, t("Voice is not set up here. Type instead.")),
      canListenAny() && state.micBlocked && h("p", { class: "mx-note" }, t("Allow the microphone to speak to Munshi.")));
    paintChips();
  }
  async function poll() {
    try {
      const { data: s } = await data.status();
      if (shop()) shop().online = Boolean(s.shopComputer?.online);
      state.waiting = s.approvals ?? 0;
    } catch (e) { if (shop() && e.status === 0) shop().online = false; }
    paintNotes();
  }
  const timer = setInterval(poll, 25000);

  function paintChips() {
    chips.replaceChildren(
      h("button", { class: "mx-chip", type: "button", onclick: openCustomers }, icon("customers", 20), t("Customers")),
      h("button", { class: "mx-chip", type: "button", onclick: openEntry }, icon("plus", 20), t("Record")),
      isOwner && state.waiting > 0 && h("button", { class: "mx-chip alert", type: "button", onclick: openApprovals }, icon("bell", 20), `${t("Waiting")} ${state.waiting}`));
  }

  /* ---------- What the phone is showing, for "what does this mean" ---------- */
  const words = (el) => (el?.textContent ?? "").replace(/\s+/g, " ").trim();
  function snapshotPhone() {
    const sheet = document.querySelector("dialog[open] .mx-records");
    return {
      surface: "phone", route: "talk", page: "Talk", title: shop()?.name ?? "Munshi", headings: [],
      sentences: [words(stage.querySelector(".mx-q")), words(stage.querySelector(".answer, .mx-draft h3"))].filter(Boolean).slice(0, 4),
      kpis: [...stage.querySelectorAll(".mx-figures > div")].map((d) => ({ label: words(d.querySelector("dt")), value: words(d.querySelector("dd")) })).slice(0, 10),
      tables: sheet ? [{ caption: "Records", headers: [], rows: [...sheet.querySelectorAll(".mx-record")].slice(0, 8).map((r) => [...r.querySelectorAll("dt, dd, .mx-record-title")].map(words)) }] : [],
      charts: [], controls: [...chips.querySelectorAll("button")].map((b) => ({ kind: "button", label: words(b) })),
    };
  }
  async function sendScreen() {
    try { await ctx.api.post("/api/ask/screen", { screen: snapshotPhone() }); } catch { /* asking works without it */ }
  }

  /* ---------- The stage: one exchange at a time ---------- */
  function hello() {
    stage.replaceChildren(h("section", { class: "mx-hello" }, h("h1", null, t("What would you like to know?"))));
  }

  const thinking = (text) => h("div", { class: "mx-thinking" }, bars(), text ?? t("Checking your shop records…"));
  const showQuestion = (text) => stage.replaceChildren(h("div", { class: "mx-q", dir: "auto" }, text));

  function problem(error, retry) {
    const info = friendlyError(error);
    if (info.offline && shop()) { shop().online = false; paintNotes(); }
    return h("section", { class: "mx-problem", role: "alert" }, h("h3", null, icon("alert", 20), info.title), h("p", null, info.body),
      info.retry && h("button", { class: "btn btn-secondary btn-lg", type: "button", onclick: retry }, icon("refresh", 18), t("Try again")));
  }

  function recordsSheet(msg) {
    const named = typeof msg.rows[0]?.[0] === "string";
    sheetOf(t("Records"), h("div", { class: "mx-records" }, msg.rows.map((row) => h("div", { class: "mx-record" },
      named && h("div", { class: "mx-record-title", dir: "auto" }, row[0]),
      h("dl", null, row.flatMap((v, i) => (named && i === 0 ? [] : [h("dt", null, label(msg.columns[i])), h("dd", { class: "num" }, cellText(v, msg.column_types?.[i]))])))))),
      msg.truncated && h("p", { class: "mx-source" }, t("first {n} shown", { n: msg.rows.length })));
  }

  function answerCard(msg, spoken) {
    const rows = msg.kind === "result" ? msg.rows : [];
    const single = rows.length === 1 && rows[0].some((v) => v !== null);
    const card = h("section", { class: "mx-a" },
      single && h("dl", { class: "mx-figures" }, rows[0].flatMap((v, i) => [h("div", null, h("dt", null, label(msg.columns[i])), h("dd", { class: "num" }, cellText(v, msg.column_types?.[i])))])),
      h("p", { class: `answer${msg.kind === "message" || single ? " plain" : ""}`, dir: "auto" }, msg.answer),
      rows.length > 0 && h("button", { class: "btn btn-secondary btn-lg", type: "button", onclick: () => recordsSheet(msg) }, icon("list", 20), t("Show records")));
    if (spoken && !speak(spokenText(msg), speechLang(msg.language), { requestId: msg.request_id, onEnd: keepTalking })) setTimeout(keepTalking, 400);
    return card;
  }

  /** "Did you mean ...?" for a shaky voice question. */
  function confirmCard(msg) {
    const card = h("section", { class: "mx-draft" }, h("h3", { dir: "auto" }, msg.answer),
      h("div", { class: "mx-confirm" },
        h("button", { class: "btn btn-primary", type: "button", onclick: async () => {
          card.querySelectorAll("button").forEach((b) => { b.disabled = true; });
          try { card.replaceWith(render(await data.confirmAsk(msg.confirm_token, shop()?.id), true)); } catch (e) { card.replaceWith(problem(e, () => card.replaceWith(confirmCard(msg)))); }
        } }, t("Haan, yehi")),
        h("button", { class: "btn btn-secondary", type: "button", onclick: () => { stopSpeaking(); stage.replaceChildren(); change(msg.heard); } }, t("Badlein"))));
    speak(msg.answer, speechLang(msg.language), { requestId: msg.request_id, onEnd: keepTalking });       // then listens: "haan" answers it
    return card;
  }

  /** What the assistant decided to do. The phone has no pages to drive, so this is done through the API and the card says what changed. */
  function actionCard(msg, spoken) {
    const a = msg.action;
    const card = h("section", { class: "mx-draft" }, h("header", null, icon(a.guided ? "lock" : "check", 18), msg.answer));
    const rows = { Before: t("Before"), Now: t("Now"), Columns: t("Columns"), "New column": t("New column"), "Deleted row": t("Deleted row"), Archived: t("Archived"), Restored: t("Restored") };
    const problems = {
      no_product: (n) => t("I could not find the product \"{name}\" in your stock.", { name: n }), many: (n) => t("More than one matches: {name}. Say which one.", { name: n }),
      no_table: (n) => t("I could not find the table \"{name}\".", { name: n }), no_row: (n) => t("I could not find row {name} in that table.", { name: n }),
      no_column: (n) => t("That table has no column \"{name}\".", { name: n }), bad_number: () => t("That is not a number I can use."), missing: () => t("I need a little more detail to do that."),
      records_on_shop_computer: () => t("Records live on the shop computer. Open Munshi there."), failed: (n) => t("It could not be done: {name}", { name: n }),
    };
    const say = (text) => speak(text, speechLang(msg.language), { onEnd: keepTalking });
    if (a.guided) {                                       // security-related: pointed at on the shop computer, never done from here
      const note = a.steps.find((x) => x.op === "guide")?.note || t("This is a security setting.");
      card.append(h("p", { dir: "auto" }, note), h("p", { class: "mx-source" }, t("Press it yourself on the shop computer's screen. I do not touch security settings.")));
      if (spoken) say(note);
      return card;
    }
    const work = h("p", { class: "mx-source" }, t("Working…"));
    card.append(work);
    runOnApi(a.act, { api: ctx.api, data }).then((r) => {
      if (r.status === "done") {
        work.replaceWith(h("div", { class: "done" }, icon("check", 22), t("Done")), h("h3", { dir: "auto" }, r.title),
          h("dl", null, r.rows.flatMap(([k, v]) => [h("dt", null, rows[k] ?? k), h("dd", { dir: "auto" }, v)])));
        window.dispatchEvent(new CustomEvent("munshi:changed"));
        if (spoken) say(t("Done"));
      } else if (r.status === "desktop") {
        work.replaceWith(h("p", { dir: "auto" }, t("This one is done on the shop computer's screen. Open Munshi there and ask again.")));
        if (spoken) say(t("This one is done on the shop computer's screen."));
      } else {
        const text = (problems[r.code] ?? problems.failed)(r.name);
        work.replaceWith(h("p", { class: "mx-source", dir: "auto", role: "alert" }, text));
        if (spoken) say(text);
      }
    });
    return card;
  }

  function draftCard(msg) {
    const d = msg.draft;
    let done = false;
    const card = h("section", { class: "mx-draft" });
    const head = h("header", null, d.on_credit ? `${d.kind} · ${t("On credit (udhaar)")}` : d.kind);     // the owner sees it is udhaar before saying yes
    const finish = (text, undoable) => card.replaceChildren(head, h("div", { class: "done" }, icon("check", 22), text),
      undoable && h("button", { class: "btn btn-secondary btn-lg", type: "button", onclick: async (e) => {
        e.currentTarget.disabled = true;
        try { await data.undoEntry(d.id); card.replaceChildren(head, h("div", { class: "done" }, icon("undo", 22), t("Undone"))); toast(t("Undone")); }
        catch (error) { e.currentTarget.disabled = false; toast(actionErrorText(error), { tone: "error" }); }
      } }, icon("undo", 18), t("Undo")));
    const yes = h("button", { class: "btn btn-primary", type: "button", onclick: async (e) => {
      if (done) return;
      done = true; e.currentTarget.disabled = true; state.yesNo = null;
      try { const r = await data.confirmDraft(d.id); finish(r.data.status === "awaiting_approval" ? t("Sent to the owner for approval") : t("Saved"), r.data.status !== "awaiting_approval"); poll(); }
      catch (error) { done = false; e.currentTarget.disabled = false; toast(actionErrorText(error), { tone: "error" }); }
    } }, t("Haan, yehi"));
    const no = h("button", { class: "btn btn-secondary", type: "button", onclick: () => { done = true; state.yesNo = null; stopSpeaking(); stage.replaceChildren(); change(d.heard); } }, t("Badlein"));
    card.append(head, h("h3", { dir: "auto" }, d.party || d.kind),
      d.lines.length > 0 && h("ul", null, d.lines.map((l) => h("li", { class: "num" }, `${l.quantity} ${l.unit} ${l.product} · ${fmtMoney(l.price)} ${t("each")}`))),
      h("div", { class: "total" }, h("span", null, t("Total")), h("span", { class: "num" }, fmtMoney(d.total))),
      msg.notes?.includes("phone_not_stored") && h("p", { class: "mx-source" }, t("Phone numbers are not kept by Munshi yet: they come from your POS.")),
      h("div", { class: "mx-confirm" }, yes, no));
    state.yesNo = { yes: () => yes.click(), no: () => no.click() };                    // a spoken or typed "haan" / "nahin" answers this card
    speak(d.spoken, speechLang(d.language), { onEnd: keepTalking });
    return card;
  }

  const render = (msg, spoken) => (msg.kind === "draft" ? draftCard(msg) : msg.kind === "confirm" ? confirmCard(msg) : msg.kind === "action" ? actionCard(msg, spoken) : answerCard(msg, spoken));
  const change = (text = "") => { input.value = text; input.focus(); sendBtn.hidden = !text; };

  async function run(question, work, spoken) {
    if (state.busy) return;
    state.busy = true;
    stopSpeaking();
    const wait = thinking();
    const prior = [...stage.childNodes];
    stage.replaceChildren(h("div", { class: "mx-q", dir: "auto" }, question), wait);
    scrollTop();
    try {
      await sendScreen();
      const msg = await work();
      if (shop() && !shop().online) { shop().online = true; paintNotes(); }
      if (msg.ack && state.yesNo) {                  // a spoken "haan" / "nahin" for the entry card on screen: that card answers, nothing new is shown
        const w = state.yesNo;
        state.yesNo = null;
        stage.replaceChildren(...prior);
        state.busy = false;
        if (msg.ack === "yes") w.yes(); else w.no();
        return;
      }
      state.yesNo = null;
      if (msg.heard) stage.querySelector(".mx-q").textContent = msg.heard;
      wait.replaceWith(render(msg, spoken));
    } catch (e) { wait.replaceWith(problem(e, () => { state.busy = false; run(question, work, spoken); })); }
    state.busy = false;
  }
  const submit = (q, { spoken = false, conf = 0 } = {}) => {
    q = q.trim();
    if (!q) return;
    const answer = polarity(q);
    if (answer && state.yesNo) { const w = state.yesNo; state.yesNo = null; if (answer === "yes") w.yes(); else w.no(); return; }     // typed "haan" to the card on screen
    run(q, () => data.ask(q, shop()?.id, { sttConfidence: conf }), spoken);
  };
  const submitVoice = (blob) => run("…", () => data.askVoice(blob), true);
  function send() { const q = input.value; if (!q.trim()) return; input.value = ""; sendBtn.hidden = true; input.blur(); submit(q); }
  input.addEventListener("keydown", (e) => { if (e.key === "Enter") send(); });
  input.addEventListener("input", () => { sendBtn.hidden = !input.value.trim(); });

  /* ---------- Dock and listening ---------- */
  function idleDock() {
    dock.replaceChildren(chips, h("div", { class: "mx-dock-row" }, h("div", { class: "mx-pill" }, input, sendBtn), micBtn));
  }

  function startListening() {
    if (!canListenAny()) { input.focus(); toast(t("Voice is not set up here. Type instead.")); return; }
    stopSpeaking();
    const transcript = h("div", { class: "mx-transcript", dir: "auto", "data-placeholder": t("Listening…") });
    let session;
    const done = () => { state.listening = null; idleDock(); };
    const onError = (code) => {
      const looping = state.conversing && code === "no-speech";
      state.conversing = false;
      done();
      if (looping) return;                             // the owner went quiet: hands-free ends without a complaint
      if (code === "not-allowed" || code === "service-not-allowed") { state.micBlocked = true; paintNotes(); input.focus(); }
      else if (code === "no-speech") toast(t("I did not hear anything. Try again."));
      else if (code !== "aborted") toast(t("Voice did not work. You can type instead."), { tone: "error" });
    };
    session = canRecord()
      ? recordAudio({ onDone: (blob) => { done(); submitVoice(blob); }, onError })
      : listen({ lang: speechLang(), onInterim: (x) => { transcript.textContent = x; }, onResult: (x, c) => { done(); submit(x, { spoken: true, conf: c }); }, onEnd: () => { if (state.listening) done(); }, onError });
    state.listening = session;
    dock.replaceChildren(h("div", { class: "mx-listening" }, bars(), transcript,
      h("div", { class: "mx-listen-actions" },
        h("button", { class: "mx-icon", type: "button", "aria-label": t("Cancel"), onclick: () => { state.conversing = false; session.abort(); done(); } }, icon("x", 24)),
        h("button", { class: "mx-mic is-live", type: "button", "aria-label": t("Done speaking"), onclick: () => session.stop() }, icon("stop", 30)),
        h("span", { class: "mx-spacer" }))));
  }

  /* ---------- Record by hand (works without the AI) ---------- */
  function openEntry() {
    let type = "sale", credit = false;
    const party = h("input", { class: "mx-field", type: "text", dir: "auto", autocomplete: "off", "aria-label": t("Customer or supplier"), placeholder: t("Customer or supplier") });
    const amount = h("input", { class: "mx-field", type: "text", inputmode: "decimal", autocomplete: "off", "aria-label": t("Amount"), placeholder: t("Amount") });
    const kinds = seg([{ id: "sale", label: t("Sale") }, { id: "payment", label: t("Payment") }, { id: "expense", label: t("Expense") }, { id: "purchase", label: t("Purchase") }], type, (id) => { type = id; when.hidden = id !== "sale"; });
    const when = seg([{ id: "paid", label: t("Paid now") }, { id: "credit", label: t("On credit (udhaar)") }], "paid", (id) => { credit = id === "credit"; }).el;
    const go = h("button", { class: "btn btn-primary btn-lg", type: "button", onclick: async () => {
      const n = Number(amount.value.replace(/,/g, ""));
      if (!(n > 0)) { amount.focus(); toast(t("Add an amount."), { tone: "error" }); return; }
      go.disabled = true;
      try { const r = await data.draftEntry({ type, party: party.value, amount: n, on_credit: type === "sale" && credit }); sheet.close(); stage.replaceChildren(draftCard({ draft: r.data })); scrollTop(); }
      catch (e) { go.disabled = false; toast(actionErrorText(e), { tone: "error" }); }
    } }, t("Check the entry"));
    const sheet = sheetOf(t("Record"), kinds.el, when, party, amount, go);
  }

  /* ---------- Customers ---------- */
  async function openCustomers() {
    const list = h("div", { class: "mx-list" }, h("p", { class: "mx-source" }, t("Loading…")));
    const search = h("input", { class: "mx-field", type: "search", dir: "auto", autocomplete: "off", "aria-label": t("Search customers"), placeholder: t("Search customers") });
    const sheet = sheetOf(t("Customers"), search, list);
    let all = [];
    const paint = () => {
      const q = search.value.trim().toLowerCase();
      const shown = all.filter((c) => c.name.toLowerCase().includes(q)).slice(0, 40);
      list.replaceChildren(...(shown.length ? shown.map((c) => h("button", { class: "mx-row", type: "button", onclick: () => openLedger(c, sheet) }, h("span", { class: "grow", dir: "auto" }, c.name), h("span", { class: "num" }, fmtMoney(c.owed)))) : [h("p", { class: "mx-source" }, t("No customer found."))]));
    };
    search.addEventListener("input", paint);
    try { all = (await data.customers()).data.list; paint(); } catch (e) { list.replaceChildren(h("p", { class: "mx-source" }, actionErrorText(e))); }
  }

  async function openLedger(c, sheet) {
    const body = sheet.body.firstElementChild;
    body.replaceChildren(h("button", { class: "mx-back", type: "button", onclick: () => { sheet.close(); openCustomers(); } }, icon("chevron-left", 20), t("Customers")),
      h("h3", { class: "mx-name", dir: "auto" }, c.name), h("div", { class: "mx-balance" }, h("span", null, t("Owes")), h("b", { class: "num" }, fmtMoney(c.owed))), h("p", { class: "mx-source" }, t("Loading…")));
    try {
      const rows = (await data.customerLedger(c.id)).data.ledger.slice(0, 8);
      body.lastElementChild.replaceWith(h("div", { class: "mx-list" }, rows.length ? rows.map((r) => h("div", { class: "mx-entry" },
        h("div", null, h("div", null, t(r.kind)), h("div", { class: "mx-source" }, r.date ? fmtDate(r.date) : "")),
        h("div", { class: "num" }, r.credit > 0 ? `- ${fmtMoney(r.credit)}` : fmtMoney(r.debit)))) : [h("p", { class: "mx-source" }, t("No entries yet."))]));
    } catch (e) { body.lastElementChild.replaceWith(h("p", { class: "mx-source" }, actionErrorText(e))); }
  }

  /* ---------- Waiting entries (owner) ---------- */
  async function openApprovals() {
    const list = h("div", { class: "mx-list" }, h("p", { class: "mx-source" }, t("Loading…")));
    sheetOf(t("Waiting for you"), list);
    const paint = (items) => {
      state.waiting = items.length; paintChips();
      list.replaceChildren(...(items.length ? items.map((i) => {
        const card = h("div", { class: "mx-draft" }, h("header", null, i.by), h("h3", { dir: "auto" }, i.party || i.detail), h("div", { class: "total" }, h("span", { dir: "auto" }, i.detail), h("span", { class: "num" }, fmtMoney(i.amount))),
          h("div", { class: "mx-confirm" },
            ...[["approve", t("Approve"), "btn-primary"], ["reject", t("Deny"), "btn-secondary"]].map(([decision, text, cls]) => h("button", { class: `btn ${cls}`, type: "button", onclick: async () => {
              card.querySelectorAll("button").forEach((b) => { b.disabled = true; });
              try { await data.decide(i.id, decision); items = items.filter((x) => x !== i); paint(items); toast(decision === "approve" ? t("Approved") : t("Denied")); }
              catch (e) { card.querySelectorAll("button").forEach((b) => { b.disabled = false; }); toast(actionErrorText(e), { tone: "error" }); }
            } }, text))));
        return card;
      }) : [h("p", { class: "mx-source" }, t("Nothing is waiting."))]));
    };
    try { paint((await data.approvals()).data.items); } catch (e) { list.replaceChildren(h("p", { class: "mx-source" }, actionErrorText(e))); }
  }

  /* ---------- Menu: language, appearance, sign out ---------- */
  function openMenu() {
    const sheet = sheetOf(t("Menu"),
      h("div", { class: "mx-sheet-section" }, h("h3", null, t("Language")), seg([{ id: "ur", label: "اردو" }, { id: "en", label: "English" }], getLang(), (id) => { sheet.close(); setLang(id); ctx.restart(); }).el),
      h("div", { class: "mx-sheet-section" }, h("h3", null, t("Appearance")), seg([{ id: "system", label: t("Auto") }, { id: "light", label: t("Light") }, { id: "dark", label: t("Dark") }], getTheme(), setTheme).el),
      h("button", { class: "btn btn-secondary btn-lg", type: "button", onclick: () => ctx.logout() }, icon("logout", 20), t("Log out")));
  }

  hello();
  idleDock();
  paintNotes();
  poll();
  return () => { clearInterval(timer); state.listening?.abort(); stopSpeaking(); };
}

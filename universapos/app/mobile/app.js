// The phone's screen, served by the shop computer. Nothing is stored on the phone.
const $ = (id) => document.getElementById(id);
let currency = "Rs.";
let misses = 0;
// Only on a phone: the app's first screen, which finds the shop computer again.
const LAUNCHER = "https://localhost/#offline";

function state(text, ok) {
  $("state").textContent = text;
  $("state").dataset.ok = ok;
}

async function call(path, options) {
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    state(navigator.onLine ? "Reconnecting…" : "Phone is offline", false);
    if (++misses >= 3 && navigator.userAgent.includes("UniversaPOSMobile")) location.href = LAUNCHER;
    throw new Error("The shop computer cannot be reached. Nothing is confirmed: check before trying again.");
  }
  misses = 0;
  const data = await response.json().catch(() => ({}));
  if (response.status === 401) {
    state("Access removed", false);
    if (navigator.userAgent.includes("UniversaPOSMobile")) setTimeout(() => { location.href = LAUNCHER; }, 2500);
    throw new Error("Access was removed or paused on the shop computer.");
  }
  if (!response.ok) throw new Error(data.detail || "The request failed.");
  return data;
}

const post = (path, body) => call(path, {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
});

function element(tag, text, className) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (className) el.className = className;
  return el;
}

const money = (value) =>
  `${value < 0 ? "\u2212 " : ""}${currency} ${Math.abs(Number(value)).toLocaleString("en-US", { maximumFractionDigits: 2 })}`;
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const clock = (date) => date.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" }).toLowerCase();

function headline(label, value, note) {
  const box = element("div", undefined, "headline");
  box.append(element("span", label), element("b", value), element("span", note));
  return box;
}

// rows of [words, figure or note, tone]
function rows(list) {
  const out = element("ul", undefined, "rows");
  out.append(...list.map(([words, value, tone]) => {
    const row = element("li");
    row.append(element("span", words), element("span", value, tone));
    return row;
  }));
  return out;
}

const part = (id, ...children) => $(id).replaceChildren(...children.filter(Boolean));

async function refresh() {
  try {
    const s = await call("/api/mobile/summary");
    currency = s.currency || currency;
    $("shop").textContent = s.shop;
    const owner = s.profit_today !== undefined; // staff see their own drawer and sales
    const attention = s.low_stock.map((p) => [p.name, p.qty <= 0 ? "Out" : `${p.qty} left`, p.qty <= 0 ? "bad" : "warn"]);
    if (owner) {
      const profit = s.profit_30?.net_profit ?? 0;
      const line = element("p", `${profit < 0 ? "Loss" : "Profit"}, last 30 days: ${money(Math.abs(profit))}`,
        profit < 0 ? "profit bad" : "profit");
      const cause = element("p", s.profit_30 ? `Sales profit ${money(s.profit_30.gross_profit)}, expenses ${money(s.profit_30.expenses)}` : "", "quiet");
      part("head", headline("Sales today", money(s.sales_today), plural(s.count_today, "receipt")
        + (s.usual_day ? `. A usual day: ${money(s.usual_day.average)}` : "")), line, cause);
      part("money", element("h2", "Money"), rows([["Cash in drawer", money(s.expected_cash)],
        ["Customers owe you", money(s.receivables)], ["You owe suppliers", money(s.payables)]]));
    } else {
      part("head", headline("My drawer should hold", s.shift ? money(s.shift.expected) : "No open shift", ""));
      part("money", rows([["My sales today", money(s.sales_today)], ["My receipts", String(s.count_today)]]));
    }
    if (s.held_sales > 0) attention.unshift(["Held sales on the computer", String(s.held_sales)]);
    $("paper").hidden = !owner;
    if (owner) { // what analytics suggests reordering joins the same list
      const { items } = await call("/api/analytics/restock");
      items.slice(0, 5).forEach((r) => attention.push([r.name, `Order ${r.suggest}${r.basis === "rule" ? " (rough)" : ""}`]));
    }
    part("attention", element("h2", "Needs attention"), attention.length ? rows(attention) : element("p", "Nothing needs you right now.", "quiet"));
    const today = new Date().toLocaleDateString("en-CA");
    const bills = (s.recent_sales ?? []).filter((b) => b.created_at.startsWith(today));
    part("bills", bills.length ? element("h2", "Bills today") : null, bills.length ? rows(bills.map((b) =>
      [`${clock(new Date(b.created_at.replace(" ", "T")))} · ${b.customer || "Walk-in"}`, money(b.total)])) : null);
    state(`Updated ${clock(new Date())}`, true);
  } catch (error) {
    if ($("state").dataset.ok !== "false") state(error.message, false);
  }
}

function say(text, className = "") {
  const message = element("div", text, `msg ${className}`);
  message.dir = "auto";
  $("chat").append(message);
  message.scrollIntoView({ block: "nearest" });
  return message;
}

// A report: the rows the shop computer returned.
function table(columns, rows) {
  const box = element("div", undefined, "report");
  const grid = element("table");
  const line = (cells, tag) => {
    const tr = element("tr");
    tr.append(...cells.map((c) => element(tag, c === null ? "" : String(c))));
    return tr;
  };
  grid.append(line(columns, "th"), ...rows.slice(0, 200).map((r) => line(Array.isArray(r) ? r : columns.map((c) => r[c]), "td")));
  box.append(grid);
  if (rows.length > 200) box.append(element("p", `First 200 of ${rows.length} rows.`));
  return box;
}

function show(reply) {
  const message = say(reply.answer);
  if (reply.columns?.length && reply.rows?.length > 1) message.append(table(reply.columns, reply.rows));
  if (!reply.action_id) return;
  const buttons = element("div", undefined, "choices");
  for (const [label, accept, kind] of [["Cancel", false, "outlined"], ["Confirm", true, ""]]) {
    const button = element("button", label, kind);
    button.type = "button";
    button.onclick = async () => {
      buttons.remove(); // one proposal is sent once
      try {
        const answer = await post("/api/ai/confirm", { action_id: reply.action_id, accept });
        message.className = "msg folded"; // the question is settled: it shrinks to one line
        message.textContent = reply.answer.split("\n")[0];
        show(answer);
        refresh();
      } catch (error) {
        say(error.message, "error");
      }
    };
    buttons.append(button, " ");
  }
  message.append(buttons);
  message.scrollIntoView({ block: "end" });
}

// what the assistant is doing right now, so the person never wonders: listening, writing it down, thinking
function voice(text, mode = "") {
  const bar = $("voice");
  bar.hidden = !text;
  bar.textContent = text || "";
  bar.dataset.mode = mode;
}

async function ask(text) {
  say(text, "me");
  $("send").disabled = true;
  voice("Soch raha hoon…", "work");
  try {
    show(await post("/api/ai/ask", { question: text }));
  } catch (error) {
    say(error.message, "error");
  } finally {
    $("send").disabled = false;
    voice("");
  }
}

$("photo").addEventListener("change", async () => {
  const file = $("photo").files[0];
  if (!file) return;
  $("photo-state").textContent = "Sending the picture to the shop computer…";
  const form = new FormData();
  form.append("file", file, file.name || "page.jpg");
  try {
    const page = await call("/api/ledger/pages", { method: "POST", body: form });
    $("photo-state").textContent = `Saved. Check it on the shop computer. ${page.message}`;
  } catch (error) {
    $("photo-state").textContent = error.message;
  }
  $("photo").value = "";
});

$("ask").addEventListener("submit", (event) => {
  event.preventDefault();
  const text = $("text").value.trim();
  $("text").value = "";
  typed();
  if (text) ask(text);
});

// one box and a microphone; Send appears once something is typed
function typed() {
  const some = Boolean($("text").value.trim());
  $("send").hidden = !some;
  $("mic").hidden = some;
}
$("text").addEventListener("input", typed);
$("state").onclick = refresh;

// Listening on the shop computer reads 16 kHz mono WAV.
async function toWav(recording) {
  const context = new AudioContext();
  const decoded = await context.decodeAudioData(await recording.arrayBuffer());
  const offline = new OfflineAudioContext(1, Math.ceil(decoded.duration * 16000), 16000);
  const source = offline.createBufferSource();
  source.buffer = decoded;
  source.connect(offline.destination);
  source.start();
  const samples = (await offline.startRendering()).getChannelData(0);
  context.close();
  const view = new DataView(new ArrayBuffer(44 + samples.length * 2));
  const text = (at, value) => [...value].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
  text(0, "RIFF");
  view.setUint32(4, 36 + samples.length * 2, true);
  text(8, "WAVEfmt ");
  [[16, 16, 4], [20, 1, 2], [22, 1, 2], [24, 16000, 4], [28, 32000, 4], [32, 2, 2], [34, 16, 2]]
    .forEach(([at, value, size]) => view[size === 4 ? "setUint32" : "setUint16"](at, value, true));
  text(36, "data");
  view.setUint32(40, samples.length * 2, true);
  samples.forEach((s, i) => view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, s)) * 32767, true));
  return new Blob([view], { type: "audio/wav" });
}

let recorder = null;
$("mic").onclick = async () => {
  if (recorder?.state === "recording") {
    recorder.stop();
    return;
  }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const chunks = [];
    recorder = new MediaRecorder(stream);
    recorder.ondataavailable = (event) => chunks.push(event.data);
    recorder.onstop = async () => {
      stream.getTracks().forEach((track) => track.stop());
      $("mic").setAttribute("aria-pressed", "false");
      voice("Aap ki baat likh raha hoon…", "work");
      try {
        const recorded = new Blob(chunks, { type: recorder.mimeType });
        const { listen } = await call("/api/ai/status");
        const form = new FormData();
        if (listen === "free") form.append("file", await toWav(recorded), "request.wav");
        else form.append("file", recorded, "request.webm");
        const { text, confidence } = await call("/api/ai/transcribe", { method: "POST", body: form });
        if (!text) say("I did not catch that. Please say it again.", "error");
        else if (confidence !== null && confidence < 0.6) {
          $("text").value = text;
          typed();
          say(`I may have misheard: "${text}". Check it, then press Send.`);
        } else ask(text);
      } catch (error) {
        say(error.message, "error");
      } finally {
        if ($("voice").dataset.mode === "work" && !$("send").disabled) voice("");
      }
    };
    recorder.start();
    $("mic").setAttribute("aria-pressed", "true");
    voice("Sun raha hoon… bol kar mic dobara dabayein", "rec");
    navigator.vibrate?.(30);
  } catch {
    voice("");
    say("The microphone is not available.", "error");
  }
};

// the one chat, as the person left it on the computer or on this phone
call("/api/ai/chat").then(({ messages }) => {
  for (const m of messages.slice(-20)) say(m.text, m.role === "user" ? "me" : m.role === "err" ? "error" : "");
}).catch(() => {});

addEventListener("offline", () => state("Phone is offline", false));
addEventListener("online", refresh);
document.addEventListener("visibilitychange", () => document.hidden || refresh());
setInterval(() => document.hidden || refresh(), 15000);
refresh();

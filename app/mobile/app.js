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

const money = (value) => `${currency} ${Number(value).toLocaleString(undefined, { maximumFractionDigits: 2 })}`;

async function refresh() {
  try {
    const s = await call("/api/mobile/summary");
    currency = s.currency || currency;
    $("shop").textContent = s.shop;
    const count = String;
    const cards = [
      [s.profit_today === undefined ? "My sales today" : "Sales today", s.sales_today, money],
      [s.profit_today === undefined ? "My receipts" : "Receipts today", s.count_today, count],
      ["Profit today", s.profit_today, money],
      [s.profit_today === undefined ? "My drawer should hold" : "Cash in open drawers",
        s.profit_today === undefined ? (s.shift ? s.shift.expected : "No open shift") : s.expected_cash,
        (v) => (typeof v === "number" ? money(v) : v)],
      ["Customers owe", s.receivables, money], ["You owe suppliers", s.payables, money],
      ["Held sales", s.held_sales, count],
      ["AI cost (USD)", s.ai_cost, (v) => (v === null ? "Not available" : Number(v).toFixed(4))],
    ].filter(([, value]) => value !== undefined);
    $("cards").replaceChildren(...cards.map(([label, value, show]) => {
      const card = element("div", undefined, "card");
      card.append(element("span", label), element("b", show(value)));
      return card;
    }));
    const list = element("ul");
    list.append(...s.low_stock.map((p) => element("li", `${p.name}: ${p.qty}`)));
    $("paper").hidden = s.profit_today === undefined;
    if (s.profit_today !== undefined) {  // the Owner: what analytics suggests reordering
      const { items } = await call("/api/analytics/restock");
      const advice = element("ul");
      advice.append(...items.slice(0, 5).map((r) => element("li", `${r.name}: order ${r.suggest}${r.basis === "rule" ? " (rule)" : ""}`)));
      $("alerts").replaceChildren(element("h2", "Restock advice"), items.length ? advice : element("p", "Nothing needs reordering."));
    }
    $("low").replaceChildren(element("h2", "Low stock"), s.low_stock.length ? list : element("p", "Nothing is running low."));
    state(`Online · ${s.user}`, true);
  } catch (error) {
    if ($("state").dataset.ok !== "false") state(error.message, false);
    return;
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
  const buttons = element("div");
  for (const [label, accept, kind] of [["Confirm", true, ""], ["Cancel", false, "quiet"]]) {
    const button = element("button", label, kind);
    button.type = "button";
    button.onclick = async () => {
      buttons.remove(); // one proposal is sent once
      try {
        show(await post("/api/ai/confirm", { action_id: reply.action_id, accept }));
        refresh();
      } catch (error) {
        say(error.message, "error");
      }
    };
    buttons.append(button, " ");
  }
  message.append(element("br"), buttons);
}

async function ask(text) {
  say(text, "me");
  $("send").disabled = true;
  try {
    show(await post("/api/ai/ask", { question: text }));
  } catch (error) {
    say(error.message, "error");
  } finally {
    $("send").disabled = false;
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
    $("photo-state").textContent = `Saved. Check it on the shop computer under Customers, Paper ledger. ${page.message}`;
  } catch (error) {
    $("photo-state").textContent = error.message;
  }
  $("photo").value = "";
});

$("ask").addEventListener("submit", (event) => {
  event.preventDefault();
  const text = $("text").value.trim();
  $("text").value = "";
  if (text) ask(text);
});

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
      $("mic").textContent = "Speak";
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
          say(`I may have misheard: "${text}". Check it, then press Send.`);
        } else ask(text);
      } catch (error) {
        say(error.message, "error");
      }
    };
    recorder.start();
    $("mic").textContent = "Stop";
  } catch {
    say("The microphone is not available.", "error");
  }
};

addEventListener("offline", () => state("Phone is offline", false));
addEventListener("online", refresh);
document.addEventListener("visibilitychange", () => document.hidden || refresh());
setInterval(() => document.hidden || refresh(), 15000);
refresh();

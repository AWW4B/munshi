// Munshi phone app. Talks only to the Munshi cloud API; no shop data is stored on the phone.
import { createApi, el, tokenStore } from "/common/common.js";

const $ = (id) => document.getElementById(id);
const token = tokenStore(localStorage, "munshi.token");
const api = createApi(token, () => show("login"));

function show(view) {
  $("login-view").hidden = view !== "login";
  $("ask-view").hidden = view !== "ask";
  $("logout").hidden = view !== "ask";
  $("shop-status").hidden = view !== "ask";
}

// Mirrors answers.format_value on the server; units come from the response's column_types.
function formatCell(value, type) {
  if (value === null || value === undefined) return "-";
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (typeof value === "number") {
    const decimals = Number.isInteger(value) ? 0 : 2;
    const text = value.toLocaleString("en-PK", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
    return type === "pkr" ? `Rs ${text}` : text;
  }
  return String(value);
}

function speak(text) {
  speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = /[؀-ۿ]/.test(text) ? "ur-PK" : "en-IN";
  speechSynthesis.speak(utterance);
}

function renderAnswer(data) {
  const box = $("answer");
  box.replaceChildren(el("p", data.answer, { className: "summary" }));
  if ("speechSynthesis" in window) {
    const listen = el("button", "🔊 Listen", { type: "button", className: "link" });
    listen.addEventListener("click", () => speak(data.answer));
    box.append(listen);
  }
  if (data.kind !== "result" || !data.rows.length) return;
  const head = el("tr");
  data.columns.forEach((c) => head.append(el("th", c.replaceAll("_", " "))));
  const thead = el("thead");
  thead.append(head);
  const body = el("tbody");
  data.rows.forEach((row) => {
    const tr = el("tr");
    row.forEach((v, i) => tr.append(el("td", formatCell(v, data.column_types[i]), { className: typeof v === "number" ? "num" : "" })));
    body.append(tr);
  });
  const table = el("table");
  table.append(thead, body);
  const wrap = el("div", undefined, { className: "table-wrap" });
  wrap.append(table);
  const source = `Source: ${data.rows.length} rows from your shop records (${data.route === "llm" ? "AI-planned lookup" : "standard lookup"}).`;
  box.append(wrap, el("p", source, { className: "muted" }));
}

function historyItem(question) {
  const li = el("li");
  const button = el("button", question, { type: "button", className: "link" });
  button.addEventListener("click", () => { $("question").value = question; ask(question); });
  li.append(button);
  return li;
}

async function ask(question) {
  $("answer").replaceChildren(el("p", "Checking your shop records…", { className: "muted" }));
  try {
    renderAnswer(await api("/api/ask", { question }));
    $("history").prepend(historyItem(question));
  } catch (error) {
    $("answer").replaceChildren(el("p", error.message, { className: "error" }));
  }
}

async function start() {
  if (!token.get()) return show("login");
  try {
    const me = await api("/api/me");
    const shop = me.shops[0];
    $("shop-status").textContent = shop ? `${shop.name} · ${shop.online ? "online" : "offline"}` : "No shop";
    $("shop-status").className = `status ${shop && shop.online ? "ok" : "warn"}`;
    $("examples").replaceChildren(...me.examples.map((text) => {
      const chip = el("button", text, { type: "button", className: "chip" });
      chip.addEventListener("click", () => { $("question").value = text; ask(text); });
      return chip;
    }));
    show("ask");
    const items = await api("/api/history");
    $("history").replaceChildren(...items.map((item) => historyItem(item.question)));
  } catch {
    show("login");
  }
}

$("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.target);
  $("login-error").textContent = "";
  try {
    const data = await api("/api/auth/login", { username: form.get("username"), password: form.get("password") });
    token.set(data.token);
    event.target.reset();
    start();
  } catch (error) {
    $("login-error").textContent = error.message;
  }
});

$("ask-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const question = $("question").value.trim();
  if (question) ask(question);
});

$("logout").addEventListener("click", async () => {
  try { await api("/api/auth/logout", {}); } catch { /* already logged out */ }
  token.set(null);
  $("answer").replaceChildren();
  show("login");
});

const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
if (Recognition) {
  const mic = $("mic");
  mic.hidden = false;
  mic.addEventListener("click", () => {
    const recognition = new Recognition();
    recognition.lang = "ur-PK";
    recognition.interimResults = false;
    mic.classList.add("listening");
    recognition.onresult = (event) => {
      const text = event.results[0][0].transcript;
      $("question").value = text;
      ask(text);
    };
    recognition.onend = () => mic.classList.remove("listening");
    recognition.start();
  });
}

if ("serviceWorker" in navigator) navigator.serviceWorker.register("/app/sw.js", { scope: "/app/" }).catch(() => {});
start();

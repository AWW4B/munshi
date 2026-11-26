// What the owner sees right now, as a small description the assistant can read: the page, its headings and sentences, the key figures,
// the first rows of tables, the data points of charts, and the controls that can be pressed. Read from the page itself, so every figure
// in it is one the owner can see. The server cuts it to about 6 KB and treats it as data, never as instructions.

const text = (el) => (el?.textContent ?? "").replace(/\s+/g, " ").trim();
const visible = (el) => el.offsetParent !== null || el.getClientRects().length > 0;
const take = (list, n) => list.filter(Boolean).slice(0, n);
const clip = (s, n = 120) => String(s ?? "").slice(0, n);

function labelOf(el) {
  return text(el.closest(".field")?.querySelector("label")) || el.getAttribute("aria-label") || el.placeholder || el.name || text(el.closest(".setting-row")?.querySelector(".list-title")) || "";
}

/** The controls inside `root` that can be used now: buttons, tabs, links, fields. */
export function controlsIn(root) {
  const out = [];
  for (const el of root.querySelectorAll("button, a[href], [role=tab], [role=menuitem], input:not([type=hidden]), textarea, select, summary")) {
    if (!visible(el) || el.disabled) continue;
    const isField = el.matches("input, textarea, select");
    const label = isField ? labelOf(el) : (el.getAttribute("aria-label") || text(el));
    if (label) out.push({ kind: isField ? "field" : el.getAttribute("role") === "tab" ? "tab" : "button", label: clip(label, 80) });
  }
  const seen = new Set();
  return out.filter((c) => (seen.has(c.label) ? false : seen.add(c.label)));
}

function tablesIn(root) {
  return take([...root.querySelectorAll("table")], 3).map((table) => {
    const caption = text(table.querySelector("caption")) || table.getAttribute("aria-label") || text(table.closest("section, .panel")?.querySelector("h2, h3")) || "";
    const headers = [...table.querySelectorAll("thead th")].map((th) => text(th)).filter(Boolean);
    const rows = take([...table.querySelectorAll("tbody tr")], 8).map((tr) => [...tr.children].map((c) => clip(text(c), 60)));
    return { caption: clip(caption, 100), headers: take(headers, 10), rows };
  }).filter((t) => t.headers.length || t.rows.length);
}

function chartsIn(root) {
  const charts = [];
  const days = [...root.querySelectorAll(".day[title]")];
  if (days.length) {
    const title = text(days[0].closest("section, .stack")?.querySelector("h2, h3")) || "Daily figures";
    charts.push({ title: clip(title, 100), summary: "", points: days.map((d) => { const [label, ...rest] = d.title.split(": "); return { label, value: rest.join(": ") }; }) });
  }
  const bars = [...root.querySelectorAll('[role="img"][aria-label]')].filter((el) => !el.closest(".icon"));
  if (bars.length) {
    const section = bars[0].closest("section, .panel, .stack");
    charts.push({ title: clip(text(section?.querySelector("h2, h3")) || "Bars", 100), summary: "",
      points: bars.map((b) => ({ label: clip(text(b.closest("tr, .ranked-row, li, .who")?.querySelector(".cell-main, .ranked-name, .list-title")) || "", 60), value: clip(b.getAttribute("aria-label"), 120) })) });
  }
  return charts;
}

function kpisIn(root) {
  const out = [];
  for (const value of root.querySelectorAll(".stat-value, .detail-figure .figure, .figure-row .figure")) {
    const holder = value.parentElement;
    const label = text(holder?.querySelector(".stat-label, .muted, .label")) || text(holder?.previousElementSibling);
    if (text(value)) out.push({ label: clip(label, 80), value: clip(text(value), 60) });
  }
  return take(out, 14);
}

/** The whole page (or the open dialog, when there is one, as its own part). */
export function snapshotScreen() {
  const main = document.querySelector("main") ?? document.body;
  const dialogs = [...document.querySelectorAll("dialog[open]")];
  const dialog = dialogs[dialogs.length - 1];
  const out = {
    surface: "desktop",
    route: location.hash.replace(/^#\/?/, "").split("?")[0],
    page: clip(document.title.split(" · ")[0], 60),
    title: clip(text(main.querySelector("h1")), 100),
    headings: take([...main.querySelectorAll("h1, h2, h3")].filter(visible).map((h) => clip(text(h), 100)), 10),
    sentences: take([...main.querySelectorAll(".say-sentence, .answer-lead, .section-sub, .hint")].filter(visible).map((p) => clip(text(p), 220)), 6),
    kpis: kpisIn(main),
    tables: tablesIn(main),
    charts: chartsIn(main),
    controls: controlsIn(main).slice(0, 45),
  };
  if (dialog) out.dialog = { title: clip(text(dialog.querySelector("h2")), 100), controls: controlsIn(dialog).slice(0, 25) };
  return out;
}

/* ---------- The page the owner came from ---------- */
// Ask is a page of its own, so when a question is about "these numbers" the page that shows them has already been replaced. While the owner
// works on any other page its snapshot is kept fresh here; Ask reads the last one. Started once (shell.js, or Ask itself).
let last = null;
let started = false;
const onAskPage = () => /^#\/?ask(\/|\?|$)/.test(location.hash);
const capture = () => { if (!onAskPage()) last = { at: Date.now(), screen: snapshotScreen() }; };

export function trackScreens() {
  if (started) return;
  started = true;
  window.addEventListener("hashchange", () => setTimeout(capture, 1300));
  window.addEventListener("munshi:changed", () => setTimeout(capture, 900));
  document.addEventListener("click", () => setTimeout(capture, 500), true);
  setInterval(capture, 5000);
  setTimeout(capture, 1200);
}

/** What the assistant should be told is on screen: this page, or on Ask the page before it (up to 10 minutes old). */
export function currentScreen() {
  if (!onAskPage()) return snapshotScreen();
  return last && Date.now() - last.at < 600_000 ? last.screen : null;
}

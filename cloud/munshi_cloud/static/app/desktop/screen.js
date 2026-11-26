// Munshi using the app the way the owner would: it opens pages, presses buttons and types into fields on screen, each step lit up,
// so the owner sees every change happen. Ask hands it spoken or typed commands and the server's plans; entries it understood go through
// entry.js the same way.
//
// Typed shortcuts (no model needed):
//   open stock | go to customers | stock kholo           a page
//   click All products | press Save | dabao Save          a button or tab on the page, by its visible text
//   type 40 in Counted quantity | 40 likho ... mein       a field, by its label, placeholder or name
//   Panadol ka stock 40 | set stock of Panadol to 40      the stock count, through Stock > product > Correct the stock count
//   several steps: "open stock then click All products"  (then, phir, aur phir, and then)
//
// A plan from the server is a list of steps (see cloud/munshi_cloud/agent_actions.py):
//   go (page) | open (an item, or a row number) | click (a control) | type / select (a field) | add_to (add to the number in a field) | guide
//
// Security-related controls (team, roles, PIN, passwords, phones, deleting data, backups, the POS connection, limits, approvals, log out)
// are never pressed or typed into here. A "guide" step scrolls to the control, outlines it, says what it does, and waits for the owner.
import { go, h, icon } from "/common/lib.js";
import { t } from "/common/i18n.js";
import { SECURITY_LABELS, addToNumber, isSecurityText, matchTier, mustGuide, normalizeStep, norm, nthOf, routeIsSecurity, typingDelay } from "/common/agentrules.js";

const reduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
export const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const beat = (ms) => pause(reduced() ? Math.min(ms, 60) : ms);
const visible = (el) => el.offsetParent !== null || el.getClientRects().length > 0;
const topDialog = () => [...document.querySelectorAll("dialog[open]")].pop() ?? null;
const SPEED = 1;                                                  // 1 = the pace owners watch; tests may lower the pauses

/* ---------- The pointer, the status line, the callout ---------- */
const host = () => topDialog() ?? document.body;                  // above a modal dialog nothing else can be clicked, so these live inside it
let cursorEl = null;
let statusEl = null;
let calloutEl = null;

function cursor() {
  cursorEl ??= h("div", { class: "ai-cursor", "aria-hidden": "true" }, h("i"));
  if (cursorEl.parentElement !== host()) host().append(cursorEl);
  return cursorEl;
}

function moveCursor(el) {
  if (reduced() || !el) return;
  const c = cursor();
  const r = el.getBoundingClientRect();
  c.hidden = false;
  c.style.transform = `translate(${Math.round(r.left + Math.min(r.width / 2, 60))}px, ${Math.round(r.top + r.height / 2)}px)`;
}

export async function press(el) {
  if (!el) return false;
  el.scrollIntoView({ block: "center", behavior: reduced() ? "auto" : "smooth" });
  await beat(90);
  moveCursor(el);
  await beat(180 * SPEED);
  el.classList.add("ai-press");
  await beat(220 * SPEED);
  el.classList.remove("ai-press");
  return true;
}

/** Writes into a field one key at a time (or at once when the owner prefers reduced motion), then lets the page know. */
export async function typeInto(input, value) {
  if (!input || value === undefined || value === null || value === "") return false;
  input.scrollIntoView({ block: "center", behavior: reduced() ? "auto" : "smooth" });
  moveCursor(input);
  input.classList.add("ai-typing");
  input.focus();
  const text = String(value);
  if (input.tagName === "SELECT") {
    const ok = chooseOption(input, text);
    input.classList.remove("ai-typing");
    return ok;
  }
  const delay = typingDelay(text.length, reduced());
  if (!delay || ["date", "time", "month", "number", "range"].includes(input.type)) {
    input.value = text;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    await beat(200);
  } else {
    input.value = "";
    for (const ch of text) {
      input.value += ch;
      input.dispatchEvent(new Event("input", { bubbles: true }));
      await pause(delay);
    }
  }
  input.dispatchEvent(new Event("change", { bubbles: true }));
  input.classList.remove("ai-typing");
  return true;
}

function chooseOption(select, text) {
  const wanted = [text, t(text)];
  const options = [...select.options];
  const best = options.find((o) => matchTier(o.textContent, wanted) === 2) ?? options.find((o) => o.value === text) ?? options.find((o) => matchTier(o.textContent, wanted) === 1);
  if (!best) return false;
  select.value = best.value;
  select.dispatchEvent(new Event("input", { bubbles: true }));
  select.dispatchEvent(new Event("change", { bubbles: true }));
  return true;
}

export const buttonNamed = (root, label) => [...root.querySelectorAll("button")].find((b) => b.textContent.trim() === label);

/* ---------- Finding things on the screen ---------- */
// The top-most open dialog, else the page; an open menu too. What the owner can see and use right now.
const roots = () => [document.querySelector(".menu"), topDialog() ?? document.querySelector("main") ?? document.body].filter(Boolean);
const CONTROLS = "button, a[href], [role=tab], [role=button], [role=menuitem], summary, tr, li";
const ITEMS = "tr, .rec-card, li, [role=row], button, a[href]";

function within(text) {
  if (!text) return null;
  const want = norm(text);
  const hits = roots().flatMap((r) => [...r.querySelectorAll("li, tr, .rec-card, section, article, .setting-row, [role=row], .card")]).filter((el) => visible(el) && norm(el.textContent).includes(want));
  return hits.sort((a, b) => a.textContent.length - b.textContent.length)[0] ?? null;
}

const isControl = (el) => el.matches("button, a[href], [role=tab], [role=button], [role=menuitem], summary");

function findClickable(step) {
  const wanted = [step.target, t(step.target)];
  const pools = step.within ? [within(step.within)].filter(Boolean) : roots();
  const items = pools.flatMap((r) => [...r.querySelectorAll(CONTROLS)]).filter(visible);
  const tier = (el) => Math.max(matchTier(el.textContent, wanted), matchTier(el.getAttribute("aria-label"), wanted), matchTier(el.title, wanted));
  const scored = items.map((el) => ({ el, tier: tier(el) })).filter((x) => x.tier > 0);
  const best = Math.max(0, ...scored.map((x) => x.tier));
  const pick = scored.filter((x) => x.tier === best).sort((a, b) => Number(isControl(b.el)) - Number(isControl(a.el)) || a.el.textContent.length - b.el.textContent.length).map((x) => x.el);
  return nthOf(pick, step.nth);
}

/** An item in a list: a row number ("3" = the third row shown), or a row, card or button holding the name. */
function findItem(step) {
  const target = String(step.target ?? "").trim();
  const pools = roots();
  if (/^\d{1,3}$/.test(target) && (step.within === "rows" || !step.within)) {
    const rows = pools.flatMap((r) => [...r.querySelectorAll("tbody tr, .rec-card")]).filter((el) => visible(el) && !el.closest(".sr-only"));
    return rows[Number(target) - 1] ?? null;
  }
  const wanted = [target, t(target)];
  const hits = pools.flatMap((r) => [...r.querySelectorAll(ITEMS)]).filter(visible).filter((el) => matchTier(el.textContent, wanted) > 0);
  const exact = hits.filter((el) => matchTier(el.textContent, wanted) === 2 || el.querySelector(".cell-main, .rec-card-title, .list-title") && matchTier(el.querySelector(".cell-main, .rec-card-title, .list-title").textContent, wanted) === 2);
  const pool = exact.length ? exact : hits;
  return pool.sort((a, b) => Number(!a.matches("tr, .rec-card")) - Number(!b.matches("tr, .rec-card")) || a.textContent.length - b.textContent.length)[0] ?? null;
}

const FIELDS = "input:not([type=hidden]):not([type=checkbox]):not([type=radio]):not([type=file]), textarea, select";

function fieldLabels(el) {
  const own = el.closest(".field")?.querySelector("label")?.textContent ?? el.labels?.[0]?.textContent;
  const row = el.closest(".setting-row")?.querySelector(".list-title")?.textContent;
  return [el.getAttribute("aria-label"), el.placeholder, el.name, own, row];
}

function findField(step) {
  const wanted = [step.target, t(step.target)];
  const fields = roots().flatMap((r) => [...r.querySelectorAll(FIELDS)]).filter(visible);
  const scored = fields.map((el) => ({ el, tier: Math.max(0, ...fieldLabels(el).map((x) => matchTier(x, wanted))) })).filter((x) => x.tier > 0);
  const best = Math.max(0, ...scored.map((x) => x.tier));
  let pick = scored.filter((x) => x.tier === best).map((x) => x.el);
  if (step.match) pick = pick.filter((el) => norm(el.value) === norm(step.match) || norm(el.selectedOptions?.[0]?.textContent) === norm(step.match));
  return nthOf(pick, step.nth);
}

/** For pointing only: the control whose text holds the target's key words ("Change PIN" finds "Set a PIN"). */
function findByKeyword(target) {
  const keys = norm(target).split(" ").filter((w) => w.length >= 3 && !["the", "set", "change", "all", "my", "your", "new"].includes(w));
  if (!keys.length) return null;
  const items = roots().flatMap((r) => [...r.querySelectorAll("button, a[href], [role=tab], summary, input, select")]).filter(visible);
  return items.find((el) => keys.every((k) => norm([el.textContent, el.getAttribute("aria-label"), el.placeholder, ...(el.matches(FIELDS) ? fieldLabels(el) : [])].join(" ")).includes(k))) ?? null;
}

async function waitFor(find, ms = 3000) {
  for (let waited = 0; waited <= ms; waited += 120) {
    const el = find();
    if (el) return el;
    await pause(120);
  }
  return null;
}

/** After going to a page, wait until it has drawn (its placeholders are gone). */
async function settle(ms = 3500) {
  await beat(160);
  for (let waited = 0; waited < ms; waited += 100) {
    if (!document.querySelector("main .sk, main .skeleton, main [aria-busy=true]")) break;
    await pause(100);
  }
  await beat(120);
}

/* ---------- Security: never pressed by Munshi ---------- */
function inSecurityArea(el) {
  if (!el) return false;
  if (el.closest("[data-security]")) return true;
  const dialog = el.closest("dialog");
  if (dialog?.querySelector("input[type=password], input[autocomplete=one-time-code]")) return true;      // a PIN or password box
  if (routeIsSecurity(location.hash)) return true;
  const shown = [el.textContent, el.getAttribute("aria-label"), el.title, ...(el.matches(FIELDS) ? fieldLabels(el) : [])];
  if (shown.some((x) => isSecurityText(x))) return true;
  return SECURITY_LABELS.some((label) => shown.some((x) => matchTier(x, [t(label)]) === 2));
}

/** Points at a control and waits until the owner has pressed it (or says continue, or stops the plan). */
function guideOwner({ el, note, label, ctl }) {
  return new Promise((resolve) => {
    el?.classList.add("ai-guide");
    el?.scrollIntoView({ block: "center", behavior: reduced() ? "auto" : "smooth" });
    const done = (how) => { cleanup(); resolve(how); };
    const next = h("button", { class: "btn btn-primary btn-sm", type: "button", onclick: () => done("done") }, t("I did it, continue"));
    const stop = h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: () => { ctl.stopped = true; done("stopped"); } }, t("Stop"));
    const box = h("div", { class: "ai-callout", role: "status" },
      h("p", { class: "ai-callout-title" }, icon("lock", 16), t("Please press this yourself")),
      label ? h("p", { class: "ai-callout-name", dir: "auto" }, label) : null,
      h("p", { dir: "auto" }, note), h("div", { class: "ai-callout-actions" }, next, stop));
    calloutEl = box;
    host().append(box);
    const place = () => {
      if (box.parentElement !== host()) host().append(box);
      const r = el?.getBoundingClientRect();
      const width = Math.min(340, innerWidth - 24);
      box.style.width = `${width}px`;
      if (!r) { box.style.left = `${Math.max(12, (innerWidth - width) / 2)}px`; box.style.top = "84px"; return; }
      const below = r.bottom + 12 + box.offsetHeight < innerHeight;
      box.style.top = `${Math.max(12, below ? r.bottom + 12 : r.top - box.offsetHeight - 12)}px`;
      box.style.left = `${Math.max(12, Math.min(r.left, innerWidth - width - 12))}px`;
    };
    place();
    const timer = setInterval(place, 150);
    const pressed = () => setTimeout(() => done("done"), 600);
    el?.addEventListener("click", pressed, { capture: true, once: true });
    el?.addEventListener("change", pressed, { once: true });
    function cleanup() {
      clearInterval(timer);
      el?.classList.remove("ai-guide");
      el?.removeEventListener("click", pressed, { capture: true });
      el?.removeEventListener("change", pressed);
      box.remove();
      calloutEl = null;
    }
    ctl.cancelGuide = () => done("stopped");
  });
}

/* ---------- Running a plan ---------- */
const notFound = (name) => t("I could not find \"{name}\" on this screen.", { name });

function showStatus(ctl, summary) {
  const text = h("span", { class: "ai-status-text", dir: "auto" }, summary || t("Munshi is doing it…"));
  const stop = h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: () => { ctl.stopped = true; ctl.cancelGuide?.(); } }, icon("stop", 14), t("Stop"));
  const el = h("div", { class: "ai-status", role: "status", "aria-live": "polite" }, h("span", { class: "bars-live", "aria-hidden": "true" }, [1, 2, 3].map(() => h("i"))), text, stop);
  statusEl = el;
  host().append(el);
  const keep = setInterval(() => { if (el.parentElement !== host()) host().append(el); }, 200);
  return {
    set: (s) => { text.textContent = s; },
    end: (finalText) => {
      clearInterval(keep);
      if (finalText) { text.textContent = finalText; stop.remove(); setTimeout(() => el.remove(), 1400); } else el.remove();
      statusEl = null;
      if (cursorEl) cursorEl.hidden = true;
    },
  };
}

/**
 * Runs the steps in front of the owner. Returns { ok, problem, stopped, guided, wrote }: `problem` is a sentence for the owner when a
 * control was missing (nothing after it is done); `stopped` when the owner pressed Stop.
 */
export async function execute(steps, { summary = "" } = {}) {
  const ctl = { stopped: false };
  const status = showStatus(ctl, summary);
  const result = { ok: true, problem: "", stopped: false, guided: false, wrote: false };
  try {
    for (let i = 0; i < steps.length; i++) {
      if (ctl.stopped) break;
      const step = normalizeStep(steps[i]);
      status.set(`${summary || t("Munshi is doing it…")} (${i + 1}/${steps.length})`);
      const problem = await runStep(step, ctl, result);
      if (problem) { result.ok = false; result.problem = problem; break; }
    }
    result.stopped = ctl.stopped;
    if (ctl.stopped) result.ok = false;
    if (result.wrote && result.ok) window.dispatchEvent(new CustomEvent("munshi:changed"));         // the page under shows what changed
  } finally {
    status.end(result.ok ? t("Done") : "");
  }
  return result;
}

/** One step. Returns a sentence when it could not be done, else "". */
async function runStep(step, ctl, result) {
  if (step.op === "go") {
    for (const d of document.querySelectorAll("dialog[open]")) d.close();
    go(step.page);
    await settle();
    return "";
  }
  if (step.op === "guide") return guideStep(step, ctl, result);
  if (step.op === "click" || step.op === "open") {
    if (step.op === "click" && mustGuide(step, location.hash)) return guideStep(step, ctl, result);
    const find = () => (step.op === "open" ? findItem(step) : findClickable(step));
    const el = await waitFor(find, step.optional ? 800 : 3200);
    if (!el) return step.optional ? "" : notFound(step.target);
    if (step.op === "click" && inSecurityArea(el)) return guideStep(step, ctl, result, el);
    await press(el);
    if (step.op === "click" && /^(save|save changes|add|create table|delete|archive|restore|apply|hide|confirm)$/i.test(el.textContent.trim())) result.wrote = true;
    el.click();
    await beat(260);
    return "";
  }
  if (step.op === "type" || step.op === "select" || step.op === "add_to") {
    if (mustGuide(step, location.hash)) return guideStep(step, ctl, result);
    const input = await waitFor(() => findField(step));
    if (!input) return notFound(step.target);
    if (inSecurityArea(input)) return guideStep(step, ctl, result, input);
    let value = step.value;
    if (step.op === "add_to") {
      value = addToNumber(input.value, step.value);
      if (value === "") return notFound(step.target);
    }
    await press(input);
    if (!(await typeInto(input, value))) return notFound(`${step.target}: ${step.value}`);
    if (!/search/i.test(step.target)) result.wrote = true;
    await beat(/search/i.test(step.target) ? 500 : 160);
    return "";
  }
  return "";
}

async function guideStep(step, ctl, result, found = null) {
  result.guided = true;
  if (step.page && norm(location.hash.replace(/^#\/?/, "")) !== norm(step.page)) { for (const d of document.querySelectorAll("dialog[open]")) d.close(); go(step.page); await settle(); }
  const el = found ?? (step.target ? await waitFor(() => findClickable(step) ?? findField(step) ?? findByKeyword(step.target), 1500) : null);
  await guideOwner({ el, note: step.note || t("This is a security setting. Please press it yourself."), label: step.target, ctl });
  return "";
}

/** Runs steps and returns the sentence for what could not be done, or "" when everything was (kept for the typed shortcuts). */
export async function runPlan(steps) {
  return (await execute(steps)).problem;
}

/* ---------- Typed shortcuts ---------- */
const PAGES = { today: "today", daybook: "today", ask: "ask", customer: "customers", customers: "customers", grahak: "customers", money: "money", paise: "money",
  stock: "stock", maal: "stock", records: "records", record: "records", settings: "settings", setting: "settings", phones: "settings/team", phone: "settings/team",
  team: "settings/team", khata: "khata", data: "data" };

/** One command into steps, or null when it is not a command (then it is a question for the assistant). */
function stepsFor(command) {
  const c = command.trim().replace(/[.!؟?]+$/, "");
  let m;
  if ((m = c.match(/^(?:set|update|correct|change)\s+(?:the\s+)?stock(?:\s+count)?\s+(?:of|for)\s+(.+?)\s+(?:to|=)\s*(\d+(?:\.\d+)?)$/i))
      || (m = c.match(/^(.+?)\s+(?:ka|ki|ke)\s+stock\s+(\d+(?:\.\d+)?)(?:\s+(?:hai|karo|kar do|kardo))?$/i)))
    return [{ op: "go", page: "stock?tab=all" }, { op: "open", target: m[1] }, { op: "click", target: "Correct the stock count" },
      { op: "type", target: "Counted quantity", value: m[2] }, { op: "click", target: "Save" }];
  if ((m = c.match(/^(?:open|go to|goto|show|show me|take me to)\s+(?:the\s+)?(\w+)(?:\s+page)?$/i)) || (m = c.match(/^(\w+)\s+(?:kholo|dikhao|par jao|pe jao)$/i)))
    return PAGES[m[1].toLowerCase()] ? [{ op: "go", page: PAGES[m[1].toLowerCase()] }] : null;
  if ((m = c.match(/^(?:click|press|tap|select)\s+(?:on\s+)?(.+)$/i)) || (m = c.match(/^(.+?)\s+(?:dabao|daba do|par click karo)$/i))) return [{ op: "click", target: m[1] }];
  if ((m = c.match(/^(?:type|write|enter|fill)\s+(.+?)\s+(?:in|into)\s+(.+)$/i)) || (m = c.match(/^(.+?)\s+(.+?)\s+mein\s+likho$/i)))
    return /mein\s+likho$/i.test(c) ? [{ op: "type", target: m[1], value: m[2] }] : [{ op: "type", target: m[2], value: m[1] }];
  return null;
}

/** Steps for the whole request ("... then ..."), or null if any part is not a command. */
export function screenPlan(text) {
  const parts = String(text || "").split(/\s*(?:,?\s*and then|,?\s*then|,?\s*aur phir|,?\s*phir)\s+/i).filter(Boolean);
  const steps = parts.map(stepsFor);
  return steps.length && steps.every(Boolean) ? steps.flat() : null;
}

export { routeIsSecurity };

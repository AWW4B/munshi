// DOM helpers, formatters and the small set of UI primitives every Munshi surface shares.
// Text is only ever inserted with textContent, so API data cannot inject markup.
import { iconSvg, BRAND_MARK } from "/common/icons.js";
import { t } from "/common/i18n.js";

/* ---------- DOM ---------- */

// Conditional children like `cond && h("p")` evaluate to false or null. The built-in methods would print them
// as the text "false", so make them skip anything that is not a node or a string, and flatten arrays.
for (const method of ["replaceChildren", "append"]) {
  const native = Element.prototype[method];
  Element.prototype[method] = function (...kids) {
    return native.apply(this, kids.flat(Infinity).filter((kid) => kid != null && kid !== false && kid !== true));
  };
}

export function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  if (props) {
    for (const [key, value] of Object.entries(props)) {
      if (value == null || value === false) continue;
      if (key === "class") el.className = value;
      else if (key.startsWith("on") && typeof value === "function") el.addEventListener(key.slice(2).toLowerCase(), value);
      else if (key === "style" && typeof value === "object") Object.assign(el.style, value);
      else if (key === "dataset") Object.assign(el.dataset, value);
      else if (key in el && !key.includes("-") && typeof value !== "object") {
        try { el[key] = value; } catch { el.setAttribute(key, value); } // read-only properties such as input.list
      }
      else el.setAttribute(key, value === true ? "" : value);
    }
  }
  append(el, kids);
  return el;
}

export function append(parent, kids) {
  for (const kid of kids.flat(Infinity)) {
    if (kid == null || kid === false) continue;
    parent.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return parent;
}

export function icon(name, size = 20, cls = "") {
  const tpl = document.createElement("template");
  tpl.innerHTML = iconSvg(name, size, cls);
  return tpl.content.firstElementChild;
}

export function brandMark() {
  const tpl = document.createElement("template");
  tpl.innerHTML = BRAND_MARK;
  return tpl.content.firstElementChild;
}

export const $ = (selector, root = document) => root.querySelector(selector);
export const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
export const mount = (root, ...kids) => { root.replaceChildren(); append(root, kids); return root; };
export const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export function debounce(fn, ms = 200) {
  let timer;
  return (...args) => { clearTimeout(timer); timer = setTimeout(() => fn(...args), ms); };
}

/* ---------- Formatting ---------- */

const money0 = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
const money2 = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const plain = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });

export function fmtNumber(n) { return n == null ? "-" : plain.format(n); }
export function fmtAmount(n) {
  if (n == null || Number.isNaN(n)) return "-";
  return Number.isInteger(n) || Math.abs(n) >= 1e7 ? money0.format(n) : money2.format(n);
}
export function fmtMoney(n) { return n == null ? "-" : `Rs ${fmtAmount(n)}`; }
/** A money figure with a quiet currency prefix. */
export function moneyEl(n, cls = "") {
  return h("span", { class: `figure ${cls}` }, h("span", { class: "cur" }, "Rs"), fmtAmount(n));
}

export function fmtDate(value, withYear = false) {
  if (!value) return "-";
  const d = value instanceof Date ? value : new Date(String(value).length <= 10 ? value + "T00:00:00" : value);
  if (Number.isNaN(d.getTime())) return String(value);
  const sameYear = d.getFullYear() === new Date().getFullYear();
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", ...(withYear || !sameYear ? { year: "numeric" } : {}) });
}
export function fmtTime(value) {
  return new Date(value).toLocaleTimeString("en-GB", { hour: "numeric", minute: "2-digit", hour12: true });
}
export function ago(ts) {
  const seconds = Math.max(0, Date.now() / 1000 - ts);
  if (seconds < 60) return t("just now");
  if (seconds < 3600) return t("{n} min ago", { n: Math.round(seconds / 60) });
  if (seconds < 86400) return t("{n} h ago", { n: Math.round(seconds / 3600) });
  const days = Math.round(seconds / 86400);
  return days === 1 ? t("1 day ago") : t("{n} days ago", { n: days });
}
export function daysSince(iso) {
  return iso ? Math.max(0, Math.round((Date.now() - new Date(iso + "T00:00:00").getTime()) / 86400000)) : null;
}
export function initials(name = "") {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  return ((parts[0]?.[0] ?? "") + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase() || "?";
}
export function greeting() {
  const hour = new Date().getHours();
  return hour < 12 ? t("Good morning") : hour < 17 ? t("Good afternoon") : t("Good evening");
}
export const titleCase = (s = "") => s.replace(/(^|[\s_-])(\w)/g, (_, a, b) => (a === "_" || a === "-" ? " " : a) + b.toUpperCase());

/* ---------- Toasts ---------- */

let toastHost;
export function toast(message, { action, onAction, tone, duration = 4200 } = {}) {
  if (!toastHost) toastHost = document.body.appendChild(h("div", { class: "toasts", role: "status", "aria-live": "polite" }));
  const el = h("div", { class: `toast${tone === "error" ? " error" : ""}` }, h("span", null, message));
  let timer;
  const dismiss = () => {
    clearTimeout(timer);
    el.classList.remove("in");
    setTimeout(() => el.remove(), 220);
  };
  if (action) el.append(h("button", { type: "button", onclick: () => { onAction?.(); dismiss(); } }, action));
  toastHost.append(el);
  requestAnimationFrame(() => el.classList.add("in"));
  timer = setTimeout(dismiss, duration);
  return dismiss;
}

/* ---------- Dialogs, drawers and sheets ---------- */

/**
 * variant: "dialog" (centered), "drawer" (side panel), "sheet" (bottom sheet, for touch).
 * Returns { el, body, close }. Esc and backdrop click close it.
 */
export function openDialog({ title, subtitle, body, actions = [], variant = "dialog", wide = false, onClose, hideClose = false } = {}) {
  const closeBtn = h("button", { class: "btn btn-quiet btn-icon btn-sm", type: "button", "aria-label": t("Close"), onclick: () => dialog.close() }, icon("x", 18));
  const head = title ? h("div", { class: "dialog-head" }, h("div", null, h("h2", null, title), subtitle && h("p", null, subtitle)), !hideClose && closeBtn) : null;
  const bodyEl = h("div", { class: "dialog-body" }, body);
  const foot = actions.length ? h("div", { class: "dialog-foot" }, actions) : null;
  const dialog = h("dialog", { class: `dialog ${variant === "dialog" ? "" : variant}${wide ? " wide" : ""}` },
    variant === "sheet" && h("div", { class: "grab", "aria-hidden": "true" }), head, bodyEl, foot);
  let downOnBackdrop = false;
  dialog.addEventListener("pointerdown", (e) => { downOnBackdrop = e.target === dialog; });
  dialog.addEventListener("click", (e) => { if (e.target === dialog && downOnBackdrop) dialog.close(); });
  dialog.addEventListener("close", () => { dialog.remove(); onClose?.(); });
  document.body.append(dialog);
  dialog.showModal();
  return { el: dialog, body: bodyEl, close: () => dialog.close() };
}

export function confirmDialog({ title, message, confirmLabel = t("Confirm"), danger = false }) {
  return new Promise((resolve) => {
    let answer = false;
    const yes = h("button", { class: `btn ${danger ? "btn-danger" : "btn-primary"}`, type: "button", onclick: () => { answer = true; d.close(); } }, confirmLabel);
    const no = h("button", { class: "btn btn-secondary", type: "button", onclick: () => d.close() }, t("Cancel"));
    const d = openDialog({ title, body: h("p", { class: "muted" }, message), actions: [no, yes], hideClose: true, onClose: () => resolve(answer) });
  });
}

/** Spoken-PIN style check before sensitive actions. The real verification belongs to the server. */
export function askPin({ title = t("Enter your PIN"), message = t("This keeps important changes safe.") } = {}) {
  return new Promise((resolve) => {
    let result = null;
    const input = h("input", { class: "input num", type: "password", inputmode: "numeric", maxlength: 4, autocomplete: "one-time-code", "aria-label": t("PIN"), placeholder: "••••" });
    const error = h("p", { class: "field-error", hidden: true }, t("Enter the 4-digit PIN."));
    const submit = () => {
      if (!/^\d{4}$/.test(input.value)) { input.setAttribute("aria-invalid", "true"); error.hidden = false; input.focus(); return; }
      result = input.value; d.close();
    };
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") submit(); });
    const d = openDialog({
      title, subtitle: message, hideClose: true, body: h("div", { class: "field" }, input, error),
      actions: [h("button", { class: "btn btn-secondary", type: "button", onclick: () => d.close() }, t("Cancel")), h("button", { class: "btn btn-primary", type: "button", onclick: submit }, t("Continue"))],
      onClose: () => resolve(result),
    });
    setTimeout(() => input.focus(), 30);
  });
}

/* ---------- Menus ---------- */

export function openMenu(anchor, items, { align = "start" } = {}) {
  closeMenus();
  const menu = h("div", { class: "menu", role: "menu" });
  for (const item of items) {
    if (item.separator) { menu.append(h("div", { class: "menu-sep", role: "separator" })); continue; }
    if (item.heading) { menu.append(h("div", { class: "menu-label" }, item.heading)); continue; }
    menu.append(h("button", {
      class: `menu-item${item.danger ? " danger" : ""}`, type: "button", role: "menuitem",
      onclick: () => { closeMenus(); item.onClick?.(); },
    }, item.icon && icon(item.icon, 18), h("span", { class: "grow" }, item.label, item.hint && h("small", null, item.hint)), item.check && icon("check", 16)));
  }
  document.body.append(menu);
  const rect = anchor.getBoundingClientRect();
  const width = menu.offsetWidth, height = menu.offsetHeight;
  const rtl = document.documentElement.dir === "rtl";
  let left = (align === "end") !== rtl ? rect.right - width : rect.left;
  left = Math.max(8, Math.min(left, innerWidth - width - 8));
  let top = rect.bottom + 6;
  const flip = top + height > innerHeight - 8 && rect.top - height - 6 > 8;
  if (flip) top = rect.top - height - 6;
  menu.style.left = `${left}px`;
  menu.style.top = `${top}px`;
  menu.style.setProperty("--origin", `${flip ? "bottom" : "top"} ${left === rect.left ? "left" : "right"}`);
  const buttons = [...menu.querySelectorAll(".menu-item")];
  buttons[0]?.focus();
  const onKey = (e) => {
    if (e.key === "Escape") { closeMenus(); anchor.focus?.(); }
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const i = buttons.indexOf(document.activeElement);
      buttons[(i + (e.key === "ArrowDown" ? 1 : -1) + buttons.length) % buttons.length]?.focus();
    }
  };
  const onOutside = (e) => { if (!menu.contains(e.target) && !anchor.contains(e.target)) closeMenus(); };
  document.addEventListener("keydown", onKey);
  setTimeout(() => document.addEventListener("pointerdown", onOutside), 0);
  menu._cleanup = () => { document.removeEventListener("keydown", onKey); document.removeEventListener("pointerdown", onOutside); };
  return closeMenus;
}
export function closeMenus() {
  for (const m of document.querySelectorAll(".menu")) { m._cleanup?.(); m.remove(); }
}

/* ---------- Controls ---------- */

export function tabs(items, active, onChange) {
  const el = h("div", { class: "tabs", role: "tablist" });
  const buttons = new Map();
  const set = (id, silent) => {
    for (const [key, btn] of buttons) btn.setAttribute("aria-selected", String(key === id));
    if (!silent) onChange?.(id);
  };
  for (const item of items) {
    const btn = h("button", { class: "tab", type: "button", role: "tab", dataset: { id: item.id }, onclick: () => set(item.id) }, item.label, item.badge ? h("span", { class: "tag tag-warn" }, item.badge) : null);
    buttons.set(item.id, btn);
    el.append(btn);
  }
  el.addEventListener("keydown", (e) => {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    const ids = [...buttons.keys()];
    const next = ids[(ids.indexOf(document.activeElement?.dataset?.id ?? active) + (e.key === "ArrowRight" ? 1 : -1) + ids.length) % ids.length];
    buttons.get(next)?.focus();
  });
  set(active, true);
  return { el, set };
}

export function seg(items, value, onChange) {
  const el = h("div", { class: "seg", role: "group" });
  const buttons = new Map();
  const set = (id) => { for (const [key, btn] of buttons) btn.setAttribute("aria-pressed", String(key === id)); };
  for (const item of items) {
    const btn = h("button", { type: "button", onclick: () => { set(item.id); onChange?.(item.id); } }, item.label);
    buttons.set(item.id, btn);
    el.append(btn);
  }
  set(value);
  return { el, set };
}

export function switchEl({ checked = false, label, disabled = false, onChange }) {
  const input = h("input", { type: "checkbox", role: "switch", checked, disabled, "aria-label": label, onchange: (e) => onChange?.(e.target.checked) });
  return h("label", { class: "switch" }, input, h("span", { class: "switch-track" }));
}

export function field({ label, hint, error, control, id }) {
  const fieldId = id ?? `f${Math.random().toString(36).slice(2, 8)}`;
  if (control && !control.id) control.id = fieldId;
  return h("div", { class: "field" }, label && h("label", { for: control?.id ?? fieldId }, label), control, hint && h("p", { class: "hint" }, hint), error && h("p", { class: "field-error" }, error));
}

export function select({ options, value, onChange, label }) {
  const el = h("select", { class: "select", "aria-label": label, onchange: (e) => onChange?.(e.target.value) },
    options.map((o) => h("option", { value: o.value ?? o, selected: (o.value ?? o) === value }, o.label ?? o)));
  return h("div", { class: "select-wrap" }, el, icon("chevron-down", 16));
}

export function moneyInput({ value = "", label, placeholder = "0" }) {
  const input = h("input", { class: "input num", type: "number", inputmode: "decimal", min: "0", step: "any", value, placeholder, "aria-label": label });
  return { el: h("div", { class: "input-money" }, h("span", null, "Rs"), input), input };
}

/* ---------- States ---------- */

export function emptyState({ icon: name = "info", title, body, action }) {
  return h("div", { class: "empty" }, icon(name, 28), h("h3", null, title), body && h("p", null, body), action);
}

export function skeleton(lines = 3, tall = false) {
  const widths = ["sk-w-80", "sk-w-60", "sk-w-45", "sk-w-100", "sk-w-30"];
  return h("div", { "aria-busy": "true", "aria-label": t("Loading") }, Array.from({ length: lines }, (_, i) => h("span", { class: `sk ${widths[i % widths.length]}${tall ? " sk-tall" : ""}` })));
}

export function errorState({ title = t("Something went wrong"), body, onRetry, actionLabel = t("Try again") }) {
  return emptyState({
    icon: "alert", title, body,
    action: onRetry && h("button", { class: "btn btn-secondary", type: "button", onclick: onRetry }, icon("refresh", 16), actionLabel),
  });
}

export function previewTag(note) {
  return h("span", { class: "tag tag-preview", title: note ?? t("Sample data. This part is not connected yet.") }, t("Preview"));
}

export function setBusy(button, busy) {
  button.classList.toggle("is-loading", busy);
  button.disabled = busy;
}

/* ---------- Routing ---------- */

export function parseHash() {
  const raw = location.hash.replace(/^#\/?/, "");
  const [path, query = ""] = raw.split("?");
  return { segments: path.split("/").filter(Boolean).map(decodeURIComponent), query: Object.fromEntries(new URLSearchParams(query)) };
}
export function go(path, { replace = false } = {}) {
  const target = `#/${path.replace(/^\//, "")}`;
  if (replace) history.replaceState(null, "", target);
  else location.hash = target;
  if (replace) window.dispatchEvent(new HashChangeEvent("hashchange"));
}
export function onRoute(handler) {
  const run = () => handler(parseHash());
  window.addEventListener("hashchange", run);
  run();
  return () => window.removeEventListener("hashchange", run);
}

/* ---------- Misc ---------- */

export function copyText(text) {
  return navigator.clipboard?.writeText(text).then(() => toast(t("Copied")), () => toast(t("Could not copy"), { tone: "error" }));
}

export function downloadText(filename, text, type = "text/csv") {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = h("a", { href: url, download: filename });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function toCsv(columns, rows) {
  const esc = (v) => `"${String(v ?? "").replaceAll('"', '""')}"`;
  return [columns.map(esc).join(","), ...rows.map((r) => r.map(esc).join(","))].join("\n");
}

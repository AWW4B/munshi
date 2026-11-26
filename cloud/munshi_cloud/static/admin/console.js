// Shared shell for the staff console and the developer portal: sign-in, one sidebar, router, and the few building blocks both use.
// Text only reaches the page through h() and text nodes, never as markup.
import { h, icon, brandMark, onRoute, go, openMenu, closeMenus, initials, titleCase, setBusy, skeleton, errorState, fmtNumber } from "/common/lib.js";
import { getTheme, setTheme } from "/common/theme.js";

export { h, icon };
export const ms = (v) => (v == null ? "-" : v >= 1000 ? `${(v / 1000).toFixed(2)} s` : `${Math.round(v)} ms`);
export const pct = (v, digits = 1) => (v == null ? "-" : `${(v * 100).toFixed(digits)}%`);
export const usd = (v) => (v == null ? "-" : v === 0 ? "$0" : v < 1 ? `$${v.toFixed(4)}` : `$${v.toFixed(2)}`);
export const num = (v) => (v == null ? "-" : fmtNumber(v));
export const stamp = (t, seconds = false) => (t ? new Date(t * 1000).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", ...(seconds ? { second: "2-digit" } : {}) }) : "-");

/** Sign-in. login(username, password) throws an Error with .status on failure; done() runs after it succeeds. */
export function signIn(root, { title, note, login, done, messages = {} }) {
  const error = h("p", { class: "field-error", role: "alert", hidden: true });
  const user = h("input", { class: "input", id: "u", autocomplete: "username", required: true, maxlength: 64, autocapitalize: "none", spellcheck: false });
  const pass = h("input", { class: "input", id: "p", type: "password", autocomplete: "current-password", required: true, maxlength: 256 });
  const submit = h("button", { class: "btn btn-primary btn-lg", type: "submit" }, "Log in");
  const form = h("form", { onsubmit: async (e) => {
    e.preventDefault();
    error.hidden = true;
    setBusy(submit, true);
    try { await login(user.value.trim(), pass.value); done(); } catch (err) {
      error.textContent = messages[err.status] ?? (err.status === 401 ? "Wrong username or password." : err.status === 423 || err.status === 429 ? "Too many tries. Wait 15 minutes." : err.message || "Could not reach the server.");
      error.hidden = false;
      pass.value = "";
      pass.focus();
    } finally { setBusy(submit, false); }
  } },
    h("div", { class: "cx-brand" }, brandMark(), h("b", null, title)),
    note ? h("p", null, note) : null,
    h("div", { class: "field" }, h("label", { for: "u" }, "Username"), user),
    h("div", { class: "field" }, h("label", { for: "p" }, "Password"), pass), error, submit);
  root.replaceChildren(h("main", { class: "cx-login" }, form));
  user.focus();
}

/**
 * The shell: brand, at most four sidebar links, account menu (theme, log out), and a router that loads `${base}/${id}.js`.
 * A view's default export is (page, route, ctx) and may return a cleanup function.
 */
export function shell(root, { title, sub, nav, me, who, base, ctx, logout }) {
  const page = h("div", { class: "cx-page", id: "main", tabindex: "-1" });
  const links = new Map();
  const user = h("button", { class: "cx-user", type: "button", "aria-haspopup": "menu" }, h("span", { class: "cx-avatar" }, initials(me.username)),
    h("span", { class: "cx-who" }, titleCase(me.username), h("small", null, who)));
  user.addEventListener("click", () => openMenu(user, [
    ...["light", "dark", "system"].map((c) => ({ label: `${c[0].toUpperCase()}${c.slice(1)} theme${(getTheme() === c) ? " (current)" : ""}`, onClick: () => setTheme(c) })),
    { separator: true }, { label: "Log out", icon: "logout", onClick: logout }], { align: "start" }));
  root.replaceChildren(h("div", { class: "cx" },
    h("aside", { class: "cx-side" }, h("div", { class: "cx-brand" }, brandMark(), h("div", null, h("b", null, "Munshi"), h("small", null, sub))),
      h("nav", { class: "cx-nav", "aria-label": "Main" }, nav.map((n) => { const a = h("a", { class: "cx-link", href: `#/${n.id}` }, icon(n.icon, 18), n.label); links.set(n.id, a); return a; })),
      h("div", { class: "cx-foot" }, user)),
    h("main", { class: "cx-main" }, page)));
  let cleanup = null, routeId = 0;
  const stopRoute = onRoute(async (route) => {
    const id = ++routeId;
    closeMenus();
    cleanup?.(); cleanup = null;
    const name = nav.some((n) => n.id === route.segments[0]) ? route.segments[0] : nav[0].id;
    if (route.segments[0] !== name) return go(name, { replace: true });
    for (const [key, a] of links) { if (key === name) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); }
    document.title = `${nav.find((n) => n.id === name).label} - ${title}`;
    page.replaceChildren();
    scrollTo(0, 0);
    const view = await import(`${base}/${name}.js`);
    if (id !== routeId) return;
    const result = await view.default(page, route, ctx);
    if (id === routeId) cleanup = typeof result === "function" ? result : null; else if (typeof result === "function") result();
  });
  return () => { stopRoute(); cleanup?.(); closeMenus(); };
}

export const head = (title, subtitle, tools) => h("header", { class: "cx-head" }, h("div", null, h("h1", null, title), subtitle && h("p", null, subtitle)), tools && h("div", { class: "cx-tools" }, tools));
export const section = (title, body, hint) => h("section", { class: "cx-sec" }, h("h2", null, title, hint && h("small", null, hint)), body);
export const kpis = (items) => h("div", { class: "kpis" }, items.map(({ label, value, sub, bad }) => h("div", { class: `kpi${bad ? " bad" : ""}` }, h("span", null, label), h("b", null, value), sub && h("small", null, sub))));
export const st = (label, tone = "") => h("span", { class: `st ${tone}` }, label);
export const kv = (rows) => h("dl", { class: "kv" }, rows.filter(([, v]) => v != null && v !== "").flatMap(([k, v]) => [h("dt", null, k), h("dd", null, v)]));

/** Skeleton, then the render; a failure shows the server's sentence and a retry. */
export async function load(host, fetcher, render) {
  host.replaceChildren(skeleton(4));
  try { host.replaceChildren(render(await fetcher())); } catch (error) {
    host.replaceChildren(errorState({ title: "Could not load this", body: error.message, onRetry: () => load(host, fetcher, render), actionLabel: "Try again" }));
  }
}

/** columns: [{ label, key, num, mono, wrap, render(row) }]. The whole row is the target when onRow is given. */
export function table(columns, rows, { onRow, empty = "Nothing here yet." } = {}) {
  if (!rows.length) return h("p", { class: "tbl-empty" }, empty);
  return h("div", { class: "tbl-wrap" }, h("table", { class: "tbl" },
    h("thead", null, h("tr", null, columns.map((c) => h("th", { class: c.num ? "num" : "" }, c.label)))),
    h("tbody", null, rows.map((row) => h("tr", onRow ? { class: "pick", tabindex: 0, onclick: () => onRow(row), onkeydown: (e) => { if (e.key === "Enter") onRow(row); } } : null,
      columns.map((c) => h("td", { class: [c.num && "num", c.mono && "mono", c.wrap && "wrap"].filter(Boolean).join(" ") }, c.render ? c.render(row) : row[c.key] ?? "-")))))));
}

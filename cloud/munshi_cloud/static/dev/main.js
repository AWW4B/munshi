// Munshi developer portal. A separate application from the shop app and the staff console: its own sign-in, its own session
// (kept in sessionStorage under its own key), its own API (/api/dev/*), and role-based navigation.
import "/common/i18n.js";
import { createClient } from "/common/api.js";
import { h, icon, brandMark, onRoute, go, openMenu, closeMenus, initials, titleCase, setBusy } from "/common/lib.js";

document.documentElement.lang = "en";   // the portal is English only, whatever language the shop app was left in
document.documentElement.dir = "ltr";
const root = document.getElementById("root");
const api = createClient({ storage: sessionStorage, key: "munshi.dev.token" });
const RANK = { dev_viewer: 0, dev_analyst: 1, dev_admin: 2 };

const NAV = [
  { id: "overview", label: "Overview", icon: "pulse", min: 0 },
  { id: "requests", label: "Requests", icon: "list", min: 1 },
  { id: "usage", label: "Usage and cost", icon: "card", min: 0 },
  { id: "performance", label: "Performance", icon: "trend", min: 0 },
  { id: "quality", label: "Quality", icon: "shield", min: 0 },
  { id: "evals", label: "Evaluations", icon: "check", min: 0 },
  { id: "memory", label: "Memory", icon: "box", min: 0 },
  { id: "errors", label: "Errors", icon: "alert", min: 0 },
  { id: "admin", label: "Admin", icon: "key", min: 2 },
];

let stop = null;
let days = 7;

function showLogin(notice) {
  stop?.();
  const error = h("p", { class: "field-error", role: "alert", hidden: !notice }, notice ?? "");
  const username = h("input", { class: "input", id: "u", autocomplete: "username", required: true, maxlength: 64, autocapitalize: "none", spellcheck: false });
  const password = h("input", { class: "input", id: "p", type: "password", autocomplete: "current-password", required: true, maxlength: 256 });
  const submit = h("button", { class: "btn btn-primary btn-lg", type: "submit" }, "Log in");
  const form = h("form", { class: "login-form", onsubmit: async (e) => {
    e.preventDefault();
    error.hidden = true;
    setBusy(submit, true);
    try {
      // Not through the shared client: its 401 handling means "session ended", which a wrong password is not.
      const res = await fetch("/api/dev/auth/login", { method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" }, body: JSON.stringify({ username: username.value.trim(), password: password.value }) });
      const data = (res.headers.get("content-type") || "").includes("json") ? await res.json().catch(() => ({})) : {};
      if (!res.ok) throw Object.assign(new Error(data.error || `Sign-in failed (${res.status}).`), { status: res.status });
      api.token.set(data.token);
      boot();
    } catch (err) {
      error.textContent = err.status === 401 ? "That username or password is not right." : err.status === 429 || err.status === 423 ? "Too many tries. Wait 15 minutes." : err.status === 404 ? "This page is not available from your network." : err.message || "Could not reach the server.";
      error.hidden = false;
      password.value = "";
      password.focus();
    } finally { setBusy(submit, false); }
  } },
    h("div", { class: "field" }, h("label", { for: "u" }, "Username"), username), h("div", { class: "field" }, h("label", { for: "p" }, "Password"), password), error, submit);
  root.replaceChildren(h("div", { class: "login" },
    h("div", { class: "brand login-brand" }, brandMark(), h("span", null, "Munshi developer portal")),
    h("main", { class: "login-main" }, h("div", null, h("h1", null, "Developer sign-in"), h("p", { class: "muted" }, "For Munshi developers and administrators. Access is logged.")), form),
    h("footer", { class: "login-foot" }, h("p", { class: "faint" }, icon("lock", 14), "Separate from shop and staff accounts."))));
  username.focus();
}

async function logout() {
  stop?.();
  try { await api.post("/api/dev/auth/logout", {}); } catch { /* already gone */ }
  api.token.set(null);
  showLogin();
}

async function boot() {
  if (!api.token.get()) return showLogin();
  let me;
  try { me = await api.get("/api/dev/me"); } catch (err) { if (err.status !== 401) { api.token.set(null); showLogin(err.message); } return; }
  shell(me);
}

function shell(me) {
  const rank = RANK[me.role];
  const page = h("div", { class: "dev-page", id: "main", tabindex: "-1" });
  const links = new Map();
  const userBtn = h("button", { class: "dx-user", type: "button", "aria-haspopup": "menu" }, h("span", { class: "mono-tile neutral" }, initials(me.username)),
    h("span", { class: "dx-label dx-user-text" }, h("b", null, titleCase(me.username)), h("small", null, me.role.replace("dev_", "").replace(/^./, (c) => c.toUpperCase()))));
  userBtn.addEventListener("click", () => openMenu(userBtn, [{ label: "Log out", icon: "logout", onClick: logout }]));

  const side = h("aside", { class: "dx-side" },
    h("div", { class: "brand dx-brand" }, brandMark(), h("span", { class: "dx-label" }, "Munshi")),
    h("div", { class: "dx-shop" }, h("span", { class: "dot dot-ok" }), h("span", { class: "dx-label" }, h("b", null, "Developer portal"), h("small", null, "Monitoring"))),
    h("nav", { class: "dx-nav", "aria-label": "Main" }, NAV.filter((n) => rank >= n.min).map((n) => { const a = h("a", { class: "dx-link", href: `#/${n.id}` }, icon(n.icon, 20), h("span", { class: "dx-label" }, n.label)); links.set(n.id, a); return a; })),
    h("div", { class: "dx-foot" }, userBtn));
  root.replaceChildren(h("div", { class: "dx" }, side, h("main", { class: "dx-main" }, page)));

  const ctx = { api, me, rank, get days() { return days; }, setDays: (d) => { days = d; },
    from: () => Math.floor(Date.now() / 1000) - days * 86400,
    get: (path, params = {}) => {
      const q = new URLSearchParams({ from: String(Math.floor(Date.now() / 1000) - days * 86400), ...params });
      return api.get(`${path}${path.includes("?") ? "&" : "?"}${q}`);
    } };
  let cleanup = null;
  let routeId = 0;
  async function render(route) {
    const id = ++routeId;
    closeMenus();
    cleanup?.();
    cleanup = null;
    const allowed = NAV.filter((n) => rank >= n.min);
    const name = allowed.some((n) => n.id === route.segments[0]) ? route.segments[0] : "overview";
    if (route.segments[0] !== name) return go(name, { replace: true });   // empty or not permitted for this role: land on a page that is
    for (const [key, a] of links) { if (key === name) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); }
    document.title = `${NAV.find((n) => n.id === name).label} · Munshi developer portal`;
    page.replaceChildren();
    scrollTo(0, 0);
    const module = await import(`/dev/views/${name}.js`);
    if (id !== routeId) return;
    const result = await module.default(page, route, ctx);
    if (id === routeId) cleanup = typeof result === "function" ? result : null; else if (typeof result === "function") result();
  }
  const stopRoute = onRoute(render);
  stop = () => { stopRoute(); cleanup?.(); closeMenus(); };
}

window.addEventListener("munshi:unauthorized", () => showLogin("Your session ended. Please log in again."));
boot();

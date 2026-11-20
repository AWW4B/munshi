// Munshi staff console (Systoso). Same design system as the shop app, denser by design.
import { langReady } from "/common/i18n.js";
import { createClient } from "/common/api.js";
import { h, icon, brandMark, openMenu, closeMenus, onRoute, go, initials, titleCase } from "/common/lib.js";
import { renderLogin } from "/app/login.js";
import { createAdminData } from "/admin/data.js";

const OPERATOR_ROLES = ["staff", "admin"];
const root = document.getElementById("root");
const api = createClient({ storage: sessionStorage, key: "munshi.admin.token" });
const data = createAdminData(api);
let stop = null;

const NAV = [
  { id: "overview", label: "Overview", icon: "pulse" },
  { id: "customers", label: "Customers", icon: "customers" },
  { id: "agents", label: "Shop computers", icon: "monitor" },
  { id: "usage", label: "Usage and billing", icon: "card" },
  { id: "messaging", label: "Messaging", icon: "whatsapp" },
  { id: "requests", label: "AI requests", icon: "pulse" },
  { id: "quality", label: "AI quality", icon: "shield" },
  { id: "support", label: "Support", icon: "inbox" },
  { id: "audit", label: "Audit log", icon: "list" },
];

async function logout() {
  stop?.();
  await api.logout();
  showLogin();
}

function showLogin(notice) {
  stop?.();
  renderLogin(root, { api, title: "Munshi", console: true, allowedRoles: OPERATOR_ROLES, onSuccess: boot });
  if (notice) root.querySelector(".login-form").prepend(h("p", { class: "field-error", role: "alert" }, notice));
}

async function boot() {
  if (!api.token.get()) return showLogin();
  let me;
  try { me = await api.get("/api/me"); } catch { return showLogin(); }
  if (!OPERATOR_ROLES.includes(me.role)) { await api.logout(); return showLogin(); }      // a stale token of another kind of account: drop it, say nothing
  shell(me);
}

function shell(me) {
  const page = h("div", { class: "dx-page", id: "main", tabindex: "-1" });
  const links = new Map();
  const userBtn = h("button", { class: "dx-user", type: "button", "aria-haspopup": "menu" }, h("span", { class: "mono-tile neutral" }, initials(me.username)), h("span", { class: "dx-label dx-user-text" }, h("b", null, titleCase(me.username)), h("small", null, "Munshi staff")));
  userBtn.addEventListener("click", () => openMenu(userBtn, [{ label: "Log out", icon: "logout", onClick: logout }]));

  const side = h("aside", { class: "dx-side" },
    h("div", { class: "brand dx-brand" }, brandMark(), h("span", { class: "dx-label" }, "Munshi")),
    h("div", { class: "dx-shop" }, h("span", { class: "dot dot-ok" }), h("span", { class: "dx-label" }, h("b", null, "Staff console"), h("small", null, "Systoso"))),
    h("nav", { class: "dx-nav", "aria-label": "Main" }, NAV.map((n) => { const a = h("a", { class: "dx-link", href: `#/${n.id}` }, icon(n.icon, 20), h("span", { class: "dx-label" }, n.label)); links.set(n.id, a); return a; })),
    h("div", { class: "dx-foot" }, userBtn));
  root.replaceChildren(h("div", { class: "dx" }, side, h("main", { class: "dx-main" }, page)));

  let cleanup = null;
  let routeId = 0;
  const ctx = { api, data, me, restart: () => shell(me) };
  async function render(route) {
    const id = ++routeId;
    closeMenus();
    cleanup?.();
    cleanup = null;
    const name = NAV.some((n) => n.id === route.segments[0]) ? route.segments[0] : "overview";
    if (!route.segments.length) go("overview", { replace: true });
    for (const [key, a] of links) { if (key === name) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); }
    document.title = `${NAV.find((n) => n.id === name).label} · Munshi staff`;
    page.replaceChildren();
    scrollTo(0, 0);
    const module = await import(`/admin/views/${name}.js`);
    if (id !== routeId) return;
    const result = await module.default(page, { segments: route.segments.slice(1), query: route.query }, ctx);
    if (id === routeId) cleanup = typeof result === "function" ? result : null;
  }
  const stopRoute = onRoute(render);
  stop = () => { stopRoute(); cleanup?.(); closeMenus(); };
}

window.addEventListener("munshi:unauthorized", () => showLogin());
await langReady;
boot();

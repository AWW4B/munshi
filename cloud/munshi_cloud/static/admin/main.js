// Munshi staff console (Systoso). Its own session; staff and admin accounts only.
import { langReady } from "/common/i18n.js";
import { createClient } from "/common/api.js";
import { signIn, shell } from "/admin/console.js";

const OPERATOR_ROLES = ["staff", "admin"];
const NAV = [
  { id: "overview", label: "Overview", icon: "pulse" },
  { id: "shops", label: "Shops", icon: "customers" },
  { id: "ai", label: "AI requests", icon: "ask" },
  { id: "metrics", label: "AI metrics", icon: "trend" },
  { id: "access", label: "AI access", icon: "key" },
  { id: "support", label: "Support", icon: "inbox" },
  { id: "audit", label: "Audit", icon: "list" },
];
const root = document.getElementById("root");
const api = createClient({ storage: sessionStorage, key: "munshi.admin.token" });
let stop = null;

function showLogin() {
  stop?.();
  // A neutral sign-in: the page does not say whose console it is to someone who found the address.
  signIn(root, { title: "Munshi", login: (u, p) => api.login(u, p, { allowedRoles: OPERATOR_ROLES }), done: boot });
}

async function logout() {
  stop?.();
  await api.logout();
  showLogin();
}

async function boot() {
  if (!api.token.get()) return showLogin();
  let me;
  try { me = await api.get("/api/me"); } catch { return showLogin(); }
  if (!OPERATOR_ROLES.includes(me.role)) { await api.logout(); return showLogin(); }      // a stale token of another kind of account: drop it, say nothing
  stop = shell(root, { title: "Munshi staff console", sub: "Staff console", nav: NAV, me, who: me.role === "admin" ? "Admin" : "Staff", base: "/admin/views", ctx: { api, me }, logout });
}

window.addEventListener("munshi:unauthorized", () => showLogin());
await langReady;
boot();

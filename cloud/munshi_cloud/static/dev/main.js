// Munshi developer portal: its own sign-in, its own session (sessionStorage, own key) and its own API (/api/dev/*). Dark unless the person chose otherwise.
import "/common/i18n.js";
import { createClient } from "/common/api.js";
import { signIn, shell } from "/admin/console.js";

document.documentElement.lang = "en";
document.documentElement.dir = "ltr";
const root = document.getElementById("root");
const api = createClient({ storage: sessionStorage, key: "munshi.dev.token" });
const RANK = { dev_viewer: 0, dev_analyst: 1, dev_admin: 2 };
const NAV = [
  { id: "overview", label: "Overview", icon: "pulse", min: 0 },
  { id: "requests", label: "Requests", icon: "list", min: 1 },
  { id: "quality", label: "Quality", icon: "shield", min: 0 },
  { id: "admin", label: "Admin", icon: "key", min: 2 },
];
let stop = null;
let days = 7;

async function login(username, password) {
  // Not through the shared client: its 401 handling means "session ended", which a wrong password is not.
  const res = await fetch("/api/dev/auth/login", { method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" }, body: JSON.stringify({ username, password }) });
  const data = (res.headers.get("content-type") || "").includes("json") ? await res.json().catch(() => ({})) : {};
  if (!res.ok) throw Object.assign(new Error(data.error || `Sign-in failed (${res.status}).`), { status: res.status });
  api.token.set(data.token);
}

function showLogin(notice) {
  stop?.();
  signIn(root, { title: "Developer portal", note: notice ?? "For Munshi developers. Access is logged.", login, done: boot, messages: { 404: "This page is not available from your network." } });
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
  const rank = RANK[me.role];
  // get() adds the time range every view shares; a view's own params ride along.
  const get = (path, params = {}) => api.get(`${path}?${new URLSearchParams({ from: String(Math.floor(Date.now() / 1000) - days * 86400), ...params })}`);
  const ctx = { api, me, rank, get, get days() { return days; }, setDays: (d) => { days = d; } };
  stop = shell(root, { title: "Munshi developer portal", sub: "Developer portal", nav: NAV.filter((n) => rank >= n.min), me, who: me.role.replace("dev_", "").replace(/^./, (c) => c.toUpperCase()), base: "/dev/views", ctx, logout });
}

window.addEventListener("munshi:unauthorized", () => showLogin("Your session ended. Log in again."));
boot();

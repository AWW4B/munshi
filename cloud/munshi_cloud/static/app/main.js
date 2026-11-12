// Shop app entry. After sign-in it chooses between two deliberately different experiences:
// a phone-width screen gets the one-screen "talk" experience, anything wider gets the desktop console.
import "/common/i18n.js";
import { createClient } from "/common/api.js";
import { createData } from "/common/data.js";
import { h, brandMark } from "/common/lib.js";
import { renderLogin, renderStaffNotice } from "/app/login.js";

const root = document.getElementById("root");
const api = createClient({ storage: localStorage, key: "munshi.token" });
const phone = matchMedia("(max-width: 719px)");
let me = null;
let stop = null;
const data = createData(api, () => me);

function splash() {
  root.replaceChildren(h("div", { class: "splash" }, brandMark()));
}

function teardown() { stop?.(); stop = null; }

async function logout() {
  teardown();
  await api.logout();
  data.clearCache();
  me = null;
  showLogin();
}

function showLogin() {
  teardown();
  renderLogin(root, { api, onSuccess: boot });
}

async function start() {
  teardown();
  const ctx = {
    api, data, me, logout, restart: start,
    refreshMe: async () => { me = await api.get("/api/me"); ctx.me = me; return me; },
  };
  const useMobile = phone.matches;
  const module = await import(useMobile ? "/app/mobile/talk.js" : "/app/desktop/shell.js");
  stop = (useMobile ? module.startMobile : module.startDesktop)(root, ctx);
}

async function boot() {
  if (!api.token.get()) return showLogin();
  splash();
  try { me = await api.get("/api/me"); } catch { return showLogin(); }
  if (me.role === "staff") return renderStaffNotice(root, { onLogout: logout });
  await start();
}

phone.addEventListener("change", () => { if (me && me.role !== "staff") start(); });
window.addEventListener("munshi:unauthorized", () => { me = null; showLogin(); });
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/app/sw.js", { scope: "/app/" }).catch(() => {});
boot();

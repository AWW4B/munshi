// Shop app entry. After sign-in it chooses between two deliberately different experiences:
// a phone-width screen gets the one-screen "talk" experience, anything wider gets the desktop console.
import { t, langReady } from "/common/i18n.js";
import "/common/theme.js";
import { createClient } from "/common/api.js";
import { CONFIG, createData } from "/common/data.js";
import { configureServerSpeech } from "/common/voice.js";
import { h, brandMark } from "/common/lib.js";
import { renderLogin } from "/app/login.js";

const root = document.getElementById("root");
const api = createClient({ storage: localStorage, key: "munshi.token" });
const phone = matchMedia("(max-width: 719px)");
let me = null;
let stop = null;
const data = createData(api, () => me);

function splash() {
  root.replaceChildren(h("div", { class: "splash" }, brandMark()));
}

let stopEvents = null;

function teardown() { stop?.(); stop = null; stopEvents?.(); stopEvents = null; }

async function logout() {
  teardown();
  await api.logout();
  data.clearCache();
  me = null;
  showLogin();
}

function showLogin(notice) {
  teardown();
  renderLogin(root, { api, onSuccess: boot, notice });
}

async function start() {
  teardown();
  const ctx = {
    api, data, me, logout, restart: start,
    refreshMe: async () => { me = await api.get("/api/me"); ctx.me = me; return me; },
  };
  const isCloud = me.server_role === "cloud";
  const useMobile = !isCloud && phone.matches && !onRecords();
  const module = await import(useMobile ? "/app/mobile/talk.js" : "/app/desktop/shell.js");
  stop = (useMobile ? module.startMobile : module.startDesktop)(root, ctx);
  // When another device of this shop saves something, the open screen refreshes (see app/desktop/shell.js).
  stopEvents = api.events((event) => window.dispatchEvent(new CustomEvent("munshi:changed", { detail: event })));
}

async function boot() {
  if (!api.token.get()) return showLogin();
  splash();
  try { me = await api.get("/api/me"); } catch { return showLogin(); }
  if (me.role === "staff" || me.role === "admin") {   // this app is for shops: an operator account signs in at /admin/
    await api.logout(); data.clearCache(); me = null;
    return showLogin(t("That username or password is not right."));
  }
  configureServerSpeech(me.speech, api);
  await start();
}

function onRecords() { return location.hash.startsWith("#/records"); }
let wasRecords = onRecords();
window.addEventListener("hashchange", () => {
  const now = onRecords();
  if (me && me.role !== "staff" && phone.matches && now !== wasRecords) start();
  wasRecords = now;
});
phone.addEventListener("change", () => { if (me && me.role !== "staff") start(); });
window.addEventListener("munshi:unauthorized", () => { me = null; showLogin(); });
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/app/sw.js", { scope: "/app/" }).catch(() => {});
await langReady;
boot();

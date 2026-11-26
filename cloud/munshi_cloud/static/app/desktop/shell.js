// The desktop console: sidebar, an alert strip for what is urgent, one page at a time, and a calm status bar.
// Urgent states (shop computer offline, entries or phones waiting, demo mode) stay in the strip at the top until resolved;
// the status bar at the bottom only ever carries calm information, so nothing urgent can hide there.
import { h, icon, brandMark, openMenu, closeMenus, onRoute, go, initials, titleCase, may } from "/common/lib.js";
import { t, getLang, setLang } from "/common/i18n.js";
import { getTheme, setTheme } from "/common/theme.js";
import { timeText } from "/common/format.js";
import { shopLink, onShopPc } from "/common/shopstate.js";
import { bindPalette, openPalette } from "/app/desktop/palette.js";

const NAV = [
  { id: "today", label: "Today", icon: "book" },
  { id: "ask", label: "Ask", icon: "ask" },
  { id: "customers", label: "Customers", icon: "customers" },
  { id: "money", label: "Money", icon: "money" },
  { id: "stock", label: "Stock", icon: "stock" },
  { id: "records", label: "Records", icon: "list" },
  { id: "khata", label: "Khata scan", icon: "scan" },
  { id: "data", label: "Data setup", icon: "table" },
];
const SCREENS = [...NAV, { id: "settings", label: "Settings", icon: "settings" }];
// Which page module an address loads, and which sidebar item it lights up. Reports are the period tabs of Today; Import is part of Records.
const VIEWS = { today: "daybook", daybook: "daybook", reports: "daybook", ask: "ask", customers: "customers", money: "money", stock: "stock", records: "records", import: "records", settings: "settings", khata: "khata", data: "datasetup" };
const ACTIVE = { daybook: "today", reports: "today", import: "records", datasetup: "data" };
const TITLES = { daybook: "Today", ask: "Ask", customers: "Customers", money: "Money", stock: "Stock", settings: "Settings", records: "Records", khata: "Khata scan", datasetup: "Data setup" };
const STATUS_EVERY_MS = 30_000;

export function startDesktop(root, ctx) {
  const { me, data } = ctx;
  const isCloud = me.server_role === "cloud";
  import("/app/desktop/snapshot.js").then((m) => m.trackScreens());     // "what does this screen mean" needs the page the owner was on
  const canWrite = !isCloud && (me.role === "owner" || me.role === "accountant" || me.role === "salesman");   // who the server lets record entries
  const isOwner = me.role === "owner";
  // Data setup (which database Munshi reads, what the assistant may see) is the owner's; nobody else is shown it.
  const nav = NAV.filter((n) => isOwner || n.id !== "data");
  const screens = SCREENS.filter((n) => isOwner || n.id !== "data");
  const shop = me.shops?.[0];
  const page = h("div", { class: "dx-page", id: "main", tabindex: "-1" });
  const strip = h("div", { class: "dx-strip", role: "region", "aria-label": t("Needs attention") });
  const announcer = h("div", { class: "sr-only", role: "alert" });
  const statusBar = h("footer", { class: "dx-status", "aria-label": t("Status") });
  const sideHost = h("div", { class: "dx-side-host" });
  // Green only when the shop server has proved it is talking to the real Munshi server (see /api/server/check); red in every other case.
  const serverLight = h("span", { class: "dx-conn is-off", role: "img", "aria-label": t("Checking the connection to Munshi") });
  async function checkServer() {
    let ok = false, host = "";
    try { ({ connected: ok, host } = await data.serverCheck()); } catch { /* red */ }
    serverLight.classList.toggle("is-on", ok);
    serverLight.classList.toggle("is-off", !ok);
    const text = ok ? t("Connected to the real Munshi server ({host})", { host }) : t("Not connected to the real Munshi server");
    serverLight.title = text;
    serverLight.setAttribute("aria-label", text);
  }
  let status = { shopComputer: { online: Boolean(shop?.online) }, approvals: 0, phonesWaiting: null, checkedAt: null };
  // On the shop computer "online" means Munshi can read its POS; elsewhere it means the shop computer answers.
  const linked = () => (onShopPc() && status.pos ? status.pos.state === "ok" : status.shopComputer.online);
  let statusError = false;
  let current = null;
  let cleanup = null;
  let view = null;      // { name, onRoute } of the page on screen
  let routeId = 0;
  let stale = false;
  const links = new Map();

  /* ---------- Sidebar ---------- */

  function paintSide() {
    links.clear();
    const navLink = (item) => {
      const badge = h("span", { class: "dx-badge", hidden: true });
      const a = h("a", { class: "dx-link", href: `#/${item.id}` }, icon(item.icon, 20), h("span", { class: "dx-label" }, t(item.label)), badge);
      links.set(item.id, { a, badge });
      return a;
    };
    const addBtn = h("button", { class: "btn btn-primary dx-add", type: "button", disabled: !canWrite, "aria-haspopup": "menu", title: canWrite ? null : t("Your role cannot add entries") },
      icon("plus", 18), h("span", { class: "dx-label" }, t("Add")));
    addBtn.addEventListener("click", () => openMenu(addBtn, [
      { label: t("New sale, payment or expense"), hint: t("Say it or fill it in"), icon: "edit", onClick: async () => (await import("/app/desktop/entry.js")).openEntry(ctx) },
      may(me, "records.import") && { label: t("Bring in a file"), hint: t("Excel or CSV from your old records"), icon: "upload", onClick: () => go("import") },
      { label: t("Scan a bill"), hint: t("A photo of a bill or khata page"), icon: "scan", onClick: () => go("khata") },
    ].filter(Boolean)));
    const userBtn = h("button", { class: "dx-user", type: "button", "aria-haspopup": "menu" },
      h("span", { class: "mono-tile neutral" }, initials(me.username)),
      h("span", { class: "dx-label dx-user-text" }, h("b", null, titleCase(me.username)), h("small", null, t(titleCase(me.role)))), icon("more", 18, "dx-label"));
    userBtn.addEventListener("click", () => openMenu(userBtn, [
      { heading: t("Language") },
      { label: "اردو", check: getLang() === "ur", onClick: () => setLang("ur") },
      { label: "English", check: getLang() === "en", onClick: () => setLang("en") },
      { heading: t("Appearance") },
      { label: t("Same as this computer"), check: getTheme() === "system", onClick: () => setTheme("system") },
      { label: t("Light"), icon: "sun", check: getTheme() === "light", onClick: () => setTheme("light") },
      { label: t("Dark"), icon: "moon", check: getTheme() === "dark", onClick: () => setTheme("dark") },
      { separator: true },
      { label: t("Log out"), icon: "logout", onClick: () => ctx.logout() },
    ].filter(Boolean), { align: "start" }));

    if (isCloud) {
      const side = h("aside", { class: "dx-side" },
        h("div", { class: "brand dx-brand" }, brandMark(), h("span", { class: "dx-label" }, "Munshi")),
        h("div", { class: "dx-shop" },
          h("span", { class: "dx-shop-mark is-on", "aria-hidden": "true" }, icon("cloud", 16)),
          h("span", { class: "dx-label" }, h("b", { dir: "auto" }, me.tenant_name || shop?.name || "Munshi Cloud"), h("small", null, t("Cloud account")))),
        h("nav", { class: "dx-nav", "aria-label": t("Main") },
          navLink({ id: "settings", label: "Account & Settings", icon: "settings" })),
        h("div", { class: "dx-foot" }, userBtn));
      sideHost.replaceChildren(side);
      markCurrent();
      return;
    }

    const online = linked();
    const side = h("aside", { class: "dx-side" },
      h("div", { class: "brand dx-brand" }, brandMark(), h("span", { class: "dx-label" }, "Munshi"), serverLight),
      h("div", { class: "dx-shop" },
        h("span", { class: `dx-shop-mark ${online ? "is-on" : "is-off"}`, "aria-hidden": "true" }, icon(online ? "monitor" : "alert", 16)),
        h("span", { class: "dx-label" }, h("b", { dir: "auto", title: shop?.name ?? null }, shop?.name ?? "-"), h("small", null, shopLink.short(online)))),
      addBtn,
      h("button", { class: "dx-find", type: "button", onclick: () => openPalette(ctx, screens) }, icon("search", 18), h("span", { class: "dx-label grow" }, t("Ask or go to")), h("kbd", { class: "dx-label" }, "Ctrl K")),
      h("nav", { class: "dx-nav", "aria-label": t("Main") }, nav.map(navLink)),
      h("div", { class: "dx-foot" },
        (() => { const a = h("a", { class: "dx-link", href: "#/settings" }, icon("settings", 20), h("span", { class: "dx-label" }, t("Settings"))); links.set("settings", { a }); return a; })(),
        userBtn));
    sideHost.replaceChildren(side);
    markCurrent();
    paintBadges();
  }

  function markCurrent() {
    const first = current?.segments[0];
    const name = current ? ACTIVE[first] ?? first : null;
    for (const [key, { a }] of links) {
      if (key === name) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    }
  }

  function paintBadges() {
    const badge = links.get("money")?.badge;
    if (!badge) return;
    badge.textContent = String(status.approvals || "");
    badge.hidden = !status.approvals;
    badge.setAttribute("aria-label", t("{n} waiting", { n: status.approvals }));
  }

  /* ---------- Alert strip and status bar ---------- */

  let lastUrgent = "";
  function paintStrip() {
    const items = [];
    const pos = status.pos;
    if (!isCloud && onShopPc() && pos?.state === "error") {
      items.push({ key: "pos", tone: "owed", glyph: "alert", text: t("Munshi could not read your POS: {message}", { message: pos.message || "" }), action: [t("Check POS"), () => go("data")] });
    } else if (!isCloud && !linked()) {
      items.push({ key: "offline", tone: "owed", glyph: "alert", text: shopLink.banner(),
        action: onShopPc() ? [t("Connect POS"), () => go("data")] : [t("Check again"), () => checkStatus(true)] });
    }
    if (status.approvals) {
      items.push({ key: "approvals", tone: "alert", glyph: "pause", text: status.approvals === 1 ? t("1 entry is waiting for approval.") : t("{n} entries are waiting for approval.", { n: status.approvals }),
        action: [isOwner ? t("Review") : t("See them"), () => go("money/approvals")] });
    }
    if (status.phonesWaiting) {
      items.push({ key: "phones", tone: "alert", glyph: "phone", text: status.phonesWaiting === 1 ? t("A phone is waiting to be allowed.") : t("{n} phones are waiting to be allowed.", { n: status.phonesWaiting }),
        action: [t("Allow or deny"), () => go("settings/team")] });
    }
    if (statusError) items.push({ key: "status", tone: "alert", glyph: "info", text: t("Munshi could not check the shop's status just now."), action: [t("Check again"), () => checkStatus(true)] });

    strip.replaceChildren(...items.map((i) => h("div", { class: `dx-alert tone-${i.tone}`, dataset: { key: i.key } },
      icon(i.glyph, 18), h("p", null, i.text),
      i.action && h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: i.action[1] }, i.action[0]))));
    const urgent = items.map((i) => i.key).join(",");
    if (urgent !== lastUrgent && items.length) announcer.textContent = items.map((i) => i.text).join(" ");
    lastUrgent = urgent;
  }

  function paintStatusBar() {
    if (isCloud) {
      statusBar.replaceChildren(
        h("span", { class: "dx-status-item" }, icon("cloud", 14), t("Munshi Cloud")),
        h("span", { class: "grow" }),
        h("button", { class: "dx-status-btn", type: "button", onclick: () => setLang(getLang() === "ur" ? "en" : "ur") }, icon("globe", 14), getLang() === "ur" ? "English" : "اردو"));
      return;
    }
    const online = linked();
    statusBar.replaceChildren(
      h("span", { class: "dx-status-item" }, icon(online ? "monitor" : "alert", 14), shopLink.short(online)),
      status.checkedAt && h("span", { class: "dx-status-item" }, icon("clock", 14), t("Checked at {time}", { time: timeText(status.checkedAt, getLang()) })),
      h("span", { class: "grow" }),
      h("button", { class: "dx-status-btn", type: "button", onclick: () => setLang(getLang() === "ur" ? "en" : "ur") }, icon("globe", 14), getLang() === "ur" ? "English" : "اردو"),
      h("button", { class: "dx-status-btn", type: "button", onclick: () => openPalette(ctx, screens) }, h("kbd", null, "Ctrl K"), t("Ask or go to")));
  }

  async function checkStatus(announce = false) {
    if (isCloud) return;
    checkServer();
    try {
      const r = await data.status();
      const wasOnline = linked();
      status = r.data;
      statusError = false;
      if (wasOnline !== linked()) paintSide();
      else paintBadges();
    } catch (error) {
      if (error?.status === 401) return;
      statusError = true;
    }
    paintStrip();
    paintStatusBar();
    if (announce && !statusError && linked()) announcer.textContent = shopLink.short(true);
  }

  /* ---------- Pages ---------- */

  // quiet: a redraw of the page already on screen (refresh, language), so its drawings do not grow again.
  async function render(route, { quiet = false } = {}) {
    current = route;
    stale = false;
    strip.querySelector("[data-key=stale]")?.remove();
    const id = ++routeId;
    closeMenus();
    if (isCloud) {
      if (route.segments[0] !== "settings") {
        go("settings", { replace: true });
        return;
      }
    }
    const first = route.segments[0];
    if (!first) { go("today", { replace: true }); return; }
    if (first === "data" && !isOwner) { go("today", { replace: true }); return; }
    const name = VIEWS[first] ?? "daybook";
    markCurrent();
    const sub = { segments: route.segments.slice(1), query: route.query };
    if (view?.name === name && view.onRoute?.(sub) === true) return;      // the page handled its own detail change in place
    cleanup?.();
    cleanup = null;
    view = null;
    document.title = `${t(TITLES[name])} · Munshi`;
    page.replaceChildren();
    scrollTo(0, 0);
    const module = await import(`/app/desktop/views/${name}.js`);
    if (id !== routeId) return;
    page.classList.toggle("is-settled", quiet);
    const result = await module.default(page, sub, { ...ctx, canWrite, isOwner, status: () => status });
    if (id !== routeId) return;
    if (!quiet) setTimeout(() => { if (id === routeId) page.classList.add("is-settled"); }, 400);
    cleanup = typeof result === "function" ? result : result?.cleanup ?? null;
    view = { name, onRoute: result?.onRoute };
  }

  function refreshAll() {
    data.clearCache();
    paintSide();
    checkStatus();
    view = null;
    if (current) render(current);
  }

  // Another device saved something. Re-read the open page now, unless the owner is typing in it: then offer a refresh instead.
  function changedElsewhere() {
    checkStatus();
    if (!current) return;
    data.clearCache();
    const active = document.activeElement;
    const busy = active && page.contains(active) && active.matches("input, textarea, select, [contenteditable]");
    if (!busy && !document.querySelector("dialog[open]")) { view = null; render(current, { quiet: true }); return; }
    if (stale) return;
    stale = true;
    strip.prepend(h("div", { class: "dx-alert tone-ink", dataset: { key: "stale" } }, icon("refresh", 18), h("p", null, t("Something changed on another device.")),
      h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: () => { view = null; render(current, { quiet: true }); } }, t("Refresh"))));
  }

  // Language changes redraw in place: same route, no restart.
  function relabel() {
    paintSide();
    paintStrip();
    paintStatusBar();
    strip.setAttribute("aria-label", t("Needs attention"));
    view = null;
    if (current) render(current, { quiet: true });
  }

  root.replaceChildren(h("div", { class: "dx" },
    h("a", { class: "skip-link", href: "#main", onclick: (e) => { e.preventDefault(); page.focus(); } }, t("Skip to content")),
    sideHost,
    h("div", { class: "dx-main" }, strip, h("main", { class: "dx-content" }, page), statusBar),
    announcer));

  paintSide();
  paintStrip();
  paintStatusBar();
  checkStatus();
  const timer = isCloud ? null : setInterval(() => { if (document.visibilityState === "visible") checkStatus(); }, STATUS_EVERY_MS);
  const onVisible = () => { if (!isCloud && document.visibilityState === "visible") checkStatus(); };
  document.addEventListener("visibilitychange", onVisible);
  window.addEventListener("munshi:changed", changedElsewhere);
  const onPhones = () => checkStatus();
  window.addEventListener("munshi:lang", relabel);
  window.addEventListener("munshi:phones", onPhones);
  const unbindPalette = isCloud ? () => {} : bindPalette(ctx, screens);
  const stopRoute = onRoute(render);

  return () => {
    stopRoute(); cleanup?.(); closeMenus(); if (timer) clearInterval(timer); unbindPalette();
    document.removeEventListener("visibilitychange", onVisible);
    window.removeEventListener("munshi:changed", changedElsewhere);
    window.removeEventListener("munshi:lang", relabel);
    window.removeEventListener("munshi:phones", onPhones);
  };
}

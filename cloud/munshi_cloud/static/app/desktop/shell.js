// The desktop console: a calm six-item sidebar, an Add menu, and one page at a time.
import { h, icon, brandMark, openMenu, closeMenus, onRoute, go, initials, titleCase } from "/common/lib.js";
import { t, getLang, setLang } from "/common/i18n.js";

const NAV = [
  { id: "today", label: "Today", icon: "today" },
  { id: "ask", label: "Ask", icon: "ask" },
  { id: "customers", label: "Customers", icon: "customers" },
  { id: "money", label: "Money", icon: "money" },
  { id: "stock", label: "Stock", icon: "stock" },
  { id: "reports", label: "Reports", icon: "reports" },
  { id: "records", label: "Records", icon: "list" },
];
const VIEWS = { today: "today", ask: "ask", customers: "customers", money: "money", stock: "stock", reports: "reports", settings: "settings", import: "import", records: "records" };

export function startDesktop(root, ctx) {
  const { me, data } = ctx;
  const canWrite = me.role === "owner" || me.role === "accountant" || me.role === "salesman";   // the people the server lets record entries
  const shop = me.shops?.[0];
  const page = h("div", { class: "dx-page", id: "main", tabindex: "-1" });
  const banners = h("div", { class: "dx-banners" });
  const links = new Map();
  let cleanup = null;
  let routeId = 0;

  const navLink = (item) => {
    const badge = h("span", { class: "dx-badge", hidden: true });
    const a = h("a", { class: "dx-link", href: `#/${item.id}` }, icon(item.icon, 20), h("span", { class: "dx-label" }, t(item.label)), badge);
    links.set(item.id, { a, badge });
    return a;
  };

  const addBtn = h("button", { class: "btn btn-primary dx-add", type: "button", disabled: !canWrite, "aria-haspopup": "menu" }, icon("plus", 18), h("span", { class: "dx-label" }, t("Add")));
  addBtn.addEventListener("click", () => openMenu(addBtn, [
    { label: t("New entry"), hint: t("A sale, payment or expense"), icon: "edit", onClick: async () => (await import("/app/desktop/entry.js")).openEntry(ctx) },
    { label: t("Import a file"), hint: t("Excel or CSV from your old records"), icon: "upload", onClick: () => go("import") },
    { label: t("Scan a bill"), hint: t("A photo of a bill or khata page"), icon: "scan", onClick: () => go("import?mode=scan") },
  ]));

  const userBtn = h("button", { class: "dx-user", type: "button", "aria-haspopup": "menu" },
    h("span", { class: "mono-tile neutral" }, initials(me.username)),
    h("span", { class: "dx-label dx-user-text" }, h("b", null, titleCase(me.username)), h("small", null, t(titleCase(me.role)))),
  );
  userBtn.addEventListener("click", () => openMenu(userBtn, [
    { heading: t("Language") },
    { label: "English", check: getLang() === "en", onClick: () => { setLang("en"); ctx.restart(); } },
    { label: "اردو", check: getLang() === "ur", onClick: () => { setLang("ur"); ctx.restart(); } },
    { separator: true },
    ...(data.sampleOn() ? [{ label: t("Use real data"), icon: "refresh", onClick: () => { data.setSample(false); ctx.restart(); } }] : [{ label: t("Explore with sample data"), icon: "eye", onClick: () => { data.setSample(true); ctx.restart(); } }]),
    { label: t("Log out"), icon: "logout", onClick: () => ctx.logout() },
  ], { align: "start" }));

  const side = h("aside", { class: "dx-side" },
    h("div", { class: "brand dx-brand" }, brandMark(), h("span", { class: "dx-label" }, "Munshi")),
    h("div", { class: "dx-shop" }, h("span", { class: `dot ${shop?.online ? "dot-ok" : "dot-warn"}` }), h("span", { class: "dx-label" }, h("b", null, shop?.name ?? "-"), h("small", null, shop?.online ? t("Shop computer connected") : t("Shop computer offline")))),
    addBtn,
    h("nav", { class: "dx-nav", "aria-label": t("Main") }, NAV.map(navLink)),
    h("div", { class: "dx-foot" },
      (() => { const a = h("a", { class: "dx-link", href: "#/settings" }, icon("settings", 20), h("span", { class: "dx-label" }, t("Settings"))); links.set("settings", { a }); return a; })(),
      userBtn));

  root.replaceChildren(h("div", { class: "dx" }, h("a", { class: "skip-link", href: "#main", onclick: (e) => { e.preventDefault(); page.focus(); } }, t("Skip to content")), side, h("main", { class: "dx-main" }, banners, page)));

  function paintBanners() {
    const items = [];
    if (data.sampleOn()) {
      items.push(h("div", { class: "banner banner-warn" }, icon("info", 18), h("p", null, t("You are viewing sample data. Nothing here comes from your shop.")), h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: () => { data.setSample(false); ctx.restart(); } }, t("Use real data"))));
    } else if (shop && !shop.online) {
      items.push(h("div", { class: "banner banner-warn" }, icon("alert", 18), h("p", null, t("Your shop computer is offline, so figures may be a few minutes old.")), h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: async () => { await ctx.refreshMe(); ctx.restart(); } }, t("Check again"))));
    }
    banners.replaceChildren(...items);
  }

  let current = null;
  let stale = false;

  // Another device saved something. Re-read the open page now, unless the owner is typing in it: then offer a refresh instead.
  function changedElsewhere() {
    if (!current) return;
    data.clearCache();
    const active = document.activeElement;
    const busy = active && page.contains(active) && active.matches("input, textarea, select, [contenteditable]");
    if (!busy && !document.querySelector("dialog[open], .dialog-backdrop")) { render(current); return; }
    if (stale) return;
    stale = true;
    banners.prepend(h("div", { class: "banner", role: "status", "data-stale": "" }, icon("info", 18), h("p", null, t("Something changed on another device.")),
      h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: () => render(current) }, t("Refresh"))));
  }
  window.addEventListener("munshi:changed", changedElsewhere);

  async function render(route) {
    current = route;
    stale = false;
    banners.querySelector("[data-stale]")?.remove();
    const id = ++routeId;
    closeMenus();
    cleanup?.();
    cleanup = null;
    const name = VIEWS[route.segments[0] ?? "today"] ?? "today";
    if (!route.segments.length) go("today", { replace: true });
    for (const [key, { a }] of links) {
      if (key === name) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    }
    document.title = `${t(name[0].toUpperCase() + name.slice(1))} · Munshi`;
    page.replaceChildren();
    page.scrollTop = 0;
    scrollTo(0, 0);
    const module = await import(`/app/desktop/views/${name}.js`);
    if (id !== routeId) return;
    const result = await module.default(page, { segments: route.segments.slice(1), query: route.query }, { ...ctx, canWrite });
    if (id === routeId) cleanup = typeof result === "function" ? result : null;
  }

  paintBanners();
  const stopRoute = onRoute(render);
  data.approvals().then((r) => {
    const n = r.data.items.length;
    const badge = links.get("money")?.badge;
    if (badge && n) { badge.textContent = String(n); badge.hidden = false; }
  }).catch(() => {});

  return () => { stopRoute(); cleanup?.(); closeMenus(); window.removeEventListener("munshi:changed", changedElsewhere); };
}

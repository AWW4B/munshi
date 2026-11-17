// "Ask or go to": one box for jumping to a screen or customer, or asking the books. Ctrl+K or "/" opens it.
// Opened many times a day from the keyboard, so it appears instantly: no animation.
import { h, icon, go } from "/common/lib.js";
import { t } from "/common/i18n.js";
import { money } from "/common/visual.js";

export function openPalette(ctx, screens) {
  if (document.querySelector("dialog.palette")) return;
  let customers = null;
  let items = [];
  let active = 0;
  const input = h("input", { class: "palette-input", type: "text", dir: "auto", autocomplete: "off", spellcheck: false, role: "combobox", "aria-expanded": "true",
    "aria-controls": "palette-list", "aria-autocomplete": "list", "aria-label": t("Ask or go to"), placeholder: t("Ask a question, or type a screen or customer name") });
  const list = h("ul", { class: "palette-list", id: "palette-list", role: "listbox", "aria-label": t("Results") });
  const dialog = h("dialog", { class: "palette", "aria-label": t("Ask or go to") },
    h("div", { class: "palette-field" }, icon("search", 18), input, h("kbd", null, "Esc")), list);

  const close = () => dialog.close();
  const choose = (item) => { close(); item?.run(); };

  function paint() {
    const q = input.value.trim().toLowerCase();
    const screenHits = screens.filter((s) => !q || t(s.label).toLowerCase().includes(q) || s.label.toLowerCase().includes(q))
      .map((s) => ({ id: `s-${s.id}`, icon: s.icon, label: t(s.label), hint: t("Screen"), run: () => go(s.id) }));
    const customerHits = q && customers ? customers.filter((c) => c.name.toLowerCase().includes(q)).slice(0, 6)
      .map((c) => ({ id: `c-${c.id}`, icon: "user", label: c.name, figure: c.owed, hint: t("Customer"), run: () => go(`customers/${encodeURIComponent(c.id)}`) })) : [];
    const askItem = q ? [{ id: "ask", icon: "ask", label: input.value.trim(), hint: t("Ask Munshi"), run: () => go(`ask?q=${encodeURIComponent(input.value.trim())}`) }] : [];
    items = [...customerHits, ...screenHits, ...askItem];
    if (q && !customerHits.length && !screenHits.length) items = askItem;
    active = Math.min(active, Math.max(0, items.length - 1));
    list.replaceChildren(...items.map((item, i) => h("li", {
      class: "palette-item", id: `pi-${i}`, role: "option", "aria-selected": String(i === active),
      onpointerdown: (e) => { e.preventDefault(); choose(item); },
    }, icon(item.icon, 18), h("span", { class: "grow", dir: "auto" }, item.label), item.figure != null && money(item.figure), h("small", null, item.hint))));
    input.setAttribute("aria-activedescendant", items.length ? `pi-${active}` : "");
  }

  input.addEventListener("input", () => { active = 0; paint(); });
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (!items.length) return;
      active = (active + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
      paint();
      list.children[active]?.scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter") {
      e.preventDefault();
      choose(items[active]);
    }
  });
  dialog.addEventListener("click", (e) => { if (e.target === dialog) close(); });
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
  input.focus();
  paint();
  ctx.data.customers().then((r) => { customers = r.data.list; if (dialog.open) paint(); }).catch(() => { customers = []; });
}

/** Ctrl+K anywhere, or "/" when not typing in a field. Returns a function that removes the shortcut. */
export function bindPalette(ctx, screens) {
  const onKey = (e) => {
    const typing = e.target instanceof HTMLElement && e.target.matches("input, textarea, select, [contenteditable]");
    if ((e.key === "k" || e.key === "K") && (e.ctrlKey || e.metaKey)) { e.preventDefault(); openPalette(ctx, screens); }
    else if (e.key === "/" && !typing && !e.ctrlKey && !e.metaKey && !e.altKey && !document.querySelector("dialog[open]")) { e.preventDefault(); openPalette(ctx, screens); }
  };
  document.addEventListener("keydown", onKey);
  return () => document.removeEventListener("keydown", onKey);
}

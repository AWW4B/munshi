// Today: the shop at a glance, one big place to ask, and only what needs attention.
import { h, icon, go, greeting, moneyEl, fmtMoney, fmtNumber, titleCase, previewTag, toast } from "/common/lib.js";
import { t, speechLang, isRtl } from "/common/i18n.js";
import { canListen, listen } from "/common/voice.js";
import { loadInto, sectionHead, meter } from "../ui.js";

export default async function today(page, route, ctx) {
  const { me, data } = ctx;
  const shop = me.shops?.[0];
  const name = titleCase(me.username.split(/[._-]/)[0]);
  const date = new Date().toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });

  const input = h("input", { class: "ask-input", type: "text", dir: "auto", maxlength: 500, autocomplete: "off", "aria-label": t("Ask about your shop"), placeholder: t("Ask about your shop, in English or Urdu") });
  const send = () => { const q = input.value.trim(); if (q) go(`ask?q=${encodeURIComponent(q)}`); };
  input.addEventListener("keydown", (e) => { if (e.key === "Enter") send(); });
  let session = null;
  const mic = canListen && h("button", { class: "btn btn-quiet btn-icon", type: "button", "aria-label": t("Speak"), onclick: () => {
    if (session) { session.stop(); return; }
    mic.classList.add("is-live");
    session = listen({ lang: speechLang(), onInterim: (x) => { input.value = x; }, onResult: (x) => { input.value = x; send(); }, onEnd: () => { session = null; mic.classList.remove("is-live"); }, onError: (c) => { if (c === "not-allowed") toast(t("Allow the microphone to speak to Munshi."), { tone: "error" }); } });
  } }, icon("mic", 20));

  const examples = (me.examples ?? []).slice(0, 4).map((q) => h("button", { class: "chip", type: "button", dir: "auto", onclick: () => go(`ask?q=${encodeURIComponent(q)}`) }, q));

  const body = h("div");
  page.replaceChildren(
    h("header", { class: "today-head" }, h("h1", null, `${greeting()}${isRtl() ? "،" : ","} ${name}`), h("p", { class: "muted" }, `${shop?.name ?? ""} · ${date}`)),
    h("div", { class: "ask-hero" }, input, mic, h("button", { class: "btn btn-primary", type: "button", onclick: send }, t("Ask"), icon("arrow-right", 18))),
    h("div", { class: "row today-chips" }, examples),
    body);

  await loadInto(body, ctx, () => data.today(), ({ data: d, preview }) => {
    const figure = (label, value, note, route, extra) => h("button", { class: "stat-btn", type: "button", onclick: () => go(route) },
      h("div", { class: "stat-label" }, label, extra),
      h("div", { class: "stat-value" }, value),
      h("div", { class: "stat-note" }, note));

    const attention = [];
    if (d.approvals.items.length) attention.push({ icon: "inbox", text: t("{n} entries are waiting for your approval", { n: d.approvals.items.length }), route: "money?tab=approvals", preview: d.approvals.preview });
    for (const c of [...d.customers].filter((c) => c.due_over_60 > 0).sort((a, b) => b.due_over_60 - a.due_over_60).slice(0, 3))
      attention.push({ icon: "clock", text: t("{name} owes {amount} for more than 60 days", { name: c.name, amount: fmtMoney(c.due_over_60) }), route: `customers/${encodeURIComponent(c.id)}` });
    if (d.lowStock.count) attention.push({ icon: "box", text: t("{n} products are running low", { n: d.lowStock.count }), route: "stock" });
    if (d.expiring.count) attention.push({ icon: "alert", text: t("{n} items expire within 30 days", { n: d.expiring.count }), route: "stock?tab=expiring" });

    const steps = d.setup.steps;
    const left = steps.filter((s) => !s.done);

    return h("div", null,
      h("section", { class: "section" }, h("div", { class: "figure-row" },
        figure(t("Sales today"), moneyEl(d.sales.total), t("{n} sales, {amount} on credit", { n: d.sales.count, amount: fmtMoney(d.sales.credit) }), "reports"),
        figure(t("To collect"), moneyEl(d.receivable.total), d.receivable.over60 ? t("{amount} is over 60 days old", { amount: fmtMoney(d.receivable.over60) }) : t("Nothing is over 60 days old"), "customers"),
        figure(t("Running low"), h("span", { class: "figure" }, fmtNumber(d.lowStock.count)), d.lowStock.count ? t("products to reorder") : t("Everything is stocked"), "stock"),
        figure(t("Expiring soon"), h("span", { class: "figure" }, fmtNumber(d.expiring.count)), t("within 30 days"), "stock?tab=expiring"))),

      h("section", { class: "section" },
        sectionHead(t("Needs your attention")),
        attention.length
          ? h("ul", { class: "list attention" }, attention.map((a) => h("li", null, h("button", { class: "attention-row", type: "button", onclick: () => go(a.route) }, h("span", { class: "attention-icon" }, icon(a.icon, 18)), h("span", { class: "grow" }, a.text, a.preview && " ", a.preview && previewTag()), icon("chevron-right", 18)))))
          : h("p", { class: "muted" }, t("Nothing needs your attention right now."))),

      left.length > 0 && h("section", { class: "section" },
        sectionHead(t("Finish setting up"), { preview: d.setup.preview }),
        h("div", { class: "setup" },
          h("div", { class: "setup-progress" }, h("span", { class: "muted" }, t("{done} of {total} done", { done: steps.length - left.length, total: steps.length })), meter((steps.length - left.length) / steps.length)),
          h("ul", { class: "list" }, steps.map((s) => h("li", null,
            h("span", { class: `check ${s.done ? "done" : ""}`, "aria-hidden": "true" }, s.done && icon("check", 14)),
            h("span", { class: `grow ${s.done ? "muted" : ""}` }, t(s.label)),
            !s.done && h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: () => go(s.route) }, t("Set up"), icon("arrow-right", 14))))))),
    );
  }, { lines: 4 });
}

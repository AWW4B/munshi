// Settings: everything that is set once and left alone. One section at a time.
import { h, icon, seg, switchEl, field, moneyInput, select, openDialog, askPin, toast, previewTag, ago, fmtMoney, fmtNumber, toCsv, downloadText, emptyState } from "/common/lib.js";
import { t, getLang, setLang } from "/common/i18n.js";
import { resultToast } from "/common/data.js";
import { pageHead, loadInto, mono, statusTag, meter, actionButton } from "../ui.js";

const SECTIONS = [
  { id: "shop", label: "Your shop", icon: "shop" },
  { id: "team", label: "Team and permissions", icon: "customers" },
  { id: "reminders", label: "Reminders and alerts", icon: "bell" },
  { id: "connections", label: "Connections", icon: "link" },
  { id: "privacy", label: "Privacy and data", icon: "shield" },
  { id: "plan", label: "Plan and usage", icon: "card" },
  { id: "activity", label: "Activity log", icon: "list" },
];

export default async function settings(page, route, ctx) {
  const { data } = ctx;
  const active = SECTIONS.some((s) => s.id === route.segments[0]) ? route.segments[0] : "shop";
  const host = h("div", { class: "settings-body" });
  const nav = h("nav", { class: "subnav", "aria-label": t("Settings") }, SECTIONS.map((s) => h("a", { href: `#/settings/${s.id}`, "aria-current": s.id === active ? "page" : null }, icon(s.icon, 18), t(s.label))));
  page.replaceChildren(pageHead({ title: t("Settings") }), h("div", { class: "settings" }, nav, host));

  const saveBtn = (patch, label = t("Save changes")) => actionButton(label, null, async () => { const r = await data.saveSettings(typeof patch === "function" ? patch() : patch); resultToast(r, t("Saved")); }, { variant: "primary" });
  const block = (title, body, { preview } = {}) => h("section", { class: "settings-block" }, h("div", { class: "settings-title" }, h("h2", null, title, preview && previewTag())), h("div", { class: "stack" }, body));
  const row = (label, hint, control) => h("div", { class: "setting-row" }, h("div", null, h("div", { class: "list-title" }, label), hint && h("div", { class: "list-sub" }, hint)), control);

  /* ---------- Your shop ---------- */
  function shop(s, preview) {
    const f = { shopName: s.shopName, city: s.city, businessType: s.businessType, trackExpiry: s.trackExpiry };
    const name = h("input", { class: "input", value: f.shopName, dir: "auto", oninput: (e) => { f.shopName = e.target.value; } });
    const city = h("input", { class: "input", value: f.city, dir: "auto", oninput: (e) => { f.city = e.target.value; } });
    const nicknames = s.nicknames ?? [];
    const nickList = h("ul", { class: "list" }, nicknames.map((n) => h("li", null, h("span", { class: "grow", dir: "auto" }, n.name), icon("arrow-right", 14), h("b", { dir: "auto" }, n.nick))));
    const units = h("div", { class: "row" }, (s.units ?? []).map((u) => h("span", { class: "chip" }, u)));
    return h("div", { class: "stack-lg" },
      block(t("Your shop"), [
        h("div", { class: "field-row" }, field({ label: t("Shop name"), control: name }), field({ label: t("City"), control: city })),
        field({ label: t("Type of business"), control: select({ options: [{ value: "pharmacy", label: t("Pharmacy") }, { value: "wholesale", label: t("Wholesale or distribution") }, { value: "retail", label: t("General store") }], value: f.businessType, onChange: (v) => { f.businessType = v; } }) }),
        row(t("Track expiry dates"), t("Recommended for medicines. Munshi will tell you what to sell first."), switchEl({ checked: f.trackExpiry, label: t("Track expiry dates"), onChange: (v) => { f.trackExpiry = v; } })),
        h("div", null, saveBtn(() => f))], { preview }),
      block(t("Language"), row(t("Screen language"), t("You can change this any time."), seg([{ id: "en", label: "English" }, { id: "ur", label: "اردو" }], getLang(), (id) => { setLang(id); ctx.restart(); }).el)),
      block(t("Units you sell in"), [units, h("p", { class: "hint" }, t("Used to understand things like \"20 carton\" when you speak."))], { preview }),
      block(t("Say it your way"), [h("p", { class: "muted" }, t("Nicknames help Munshi recognise names you use out loud.")), nicknames.length ? nickList : h("p", { class: "muted" }, t("No nicknames yet."))], { preview }));
  }

  /* ---------- Team ---------- */
  function team(s, preview) {
    const approval = moneyInput({ value: s.approvalLimit, label: t("Approval limit") });
    const body = h("div");
    loadInto(body, ctx, () => data.team(), ({ data: d, preview: p }) => h("div", { class: "stack" }, p && h("div", null, previewTag()),
      h("div", { class: "table-wrap" }, h("table", { class: "table" },
        h("thead", null, h("tr", null, h("th", null, t("Name")), h("th", null, t("Role")), h("th", null, t("Last active")), h("th", null, t("Status")))),
        h("tbody", null, d.items.map((m) => h("tr", null, h("td", null, h("div", { class: "who" }, mono(m.name), h("div", null, h("div", { class: "cell-main" }, m.name), h("div", { class: "cell-sub num" }, m.phone)))), h("td", null, t(m.role)), h("td", { class: "muted" }, m.last_active ? ago(m.last_active) : "-"), h("td", null, statusTag(m.status))))))),
      ctx.me.role === "owner" && h("div", null, h("button", { class: "btn btn-secondary", type: "button", onclick: invite }, icon("plus", 18), t("Invite someone")))), { lines: 3 });
    return h("div", { class: "stack-lg" },
      block(t("People who can use Munshi"), body),
      block(t("Approval limit"), [h("p", { class: "muted" }, t("When a salesman records something above this amount, it waits for you to approve.")), h("div", { class: "row" }, approval.el, saveBtn(() => ({ approvalLimit: Number(approval.input.value) || 0 })))], { preview }),
      block(t("Spoken PIN"), row(s.pinSet ? t("A PIN is set") : t("No PIN yet"), t("Asked before deleting data or changing a credit limit."), h("button", { class: "btn btn-secondary", type: "button", onclick: () => setPin(s.pinSet) }, icon("key", 18), s.pinSet ? t("Change PIN") : t("Set a PIN"))), { preview }),
      h("details", { class: "roles" }, h("summary", null, t("What can each role do?")),
        h("dl", { class: "facts" }, h("dt", null, t("Owner")), h("dd", null, t("Everything, including approvals, PIN and billing.")), h("dt", null, t("Accountant")), h("dd", null, t("Reviews and corrects entries, exports reports. Cannot change the PIN or plan.")), h("dt", null, t("Salesman")), h("dd", null, t("Records sales and collections. Large entries wait for approval.")), h("dt", null, t("Read-only")), h("dd", null, t("Can look and ask questions. Cannot record or change anything.")))));
  }

  function invite() {
    const phone = h("input", { class: "input num", type: "tel", placeholder: "+92 3xx xxxxxxx", autocomplete: "off" });
    let role = "Salesman";
    const dlg = openDialog({ title: t("Invite someone"), subtitle: t("They get a message with a link to join."),
      body: h("div", { class: "stack" }, field({ label: t("Phone number"), control: phone }), field({ label: t("Role"), control: select({ options: [{ value: "Salesman", label: t("Salesman") }, { value: "Accountant", label: t("Accountant") }, { value: "Read-only", label: t("Read-only") }], value: role, onChange: (v) => { role = v; } }) })),
      actions: [h("button", { class: "btn btn-secondary", type: "button", onclick: () => dlg.close() }, t("Cancel")), actionButton(t("Send invitation"), "whatsapp", async () => { if (!phone.value.trim()) { toast(t("Enter a phone number."), { tone: "error" }); return; } const r = await data.invite(phone.value, role); dlg.close(); if (r.data?.code) showInviteCode(r.data.code); else resultToast(r, t("Invitation sent"), `${t("Preview only")}: ${t("no invitation was sent.")}`); }, { variant: "primary" })] });
    setTimeout(() => phone.focus(), 30);
  }

  function showInviteCode(code) {
    const dlg = openDialog({ title: t("Invitation code"), subtitle: t("Give this one-time code to your team member. It works for 7 days."),
      body: h("div", { class: "stack" }, h("p", { class: "stat-value num", dir: "ltr" }, code), h("p", { class: "hint" }, t("They enter it when they join. WhatsApp could not send it for you."))),
      actions: [h("button", { class: "btn btn-primary", type: "button", onclick: () => dlg.close() }, t("Done"))] });
  }

  function setPin(hasPin) {
    const input = () => h("input", { class: "input num", type: "password", inputmode: "numeric", maxlength: 4, autocomplete: "new-password" });
    const current = hasPin ? input() : null;
    const a = input();
    const dlg = openDialog({ title: hasPin ? t("Change PIN") : t("Set a PIN"), subtitle: t("Four digits. You will say or type it before sensitive changes."),
      body: h("div", { class: "stack" }, current && field({ label: t("Current PIN"), control: current }), field({ label: t("New PIN"), control: a })),
      actions: [h("button", { class: "btn btn-secondary", type: "button", onclick: () => dlg.close() }, t("Cancel")),
        actionButton(t("Save PIN"), null, async () => {
          if (!/^\d{4}$/.test(a.value) || (current && !/^\d{4}$/.test(current.value))) { toast(t("Enter 4 digits."), { tone: "error" }); return; }
          const r = await data.setPin(a.value, current?.value);
          resultToast(r, t("PIN saved"));
          dlg.close();
          ctx.restart();   // so "No PIN yet" becomes "A PIN is set" and the button offers to change it
        }, { variant: "primary" })] });
    setTimeout(() => (current ?? a).focus(), 30);
  }

  /* ---------- Reminders and alerts ---------- */
  function reminders(s, preview) {
    const r = { ...s.reminders }, b = { ...s.briefing }, al = { ...s.alerts };
    const template = h("textarea", { class: "textarea", dir: "auto", rows: 3, oninput: (e) => { r.template = e.target.value; } }, r.template);
    const time = (value, on) => h("input", { class: "input num time", type: "time", value, oninput: (e) => on(e.target.value) });
    return h("div", { class: "stack-lg" },
      block(t("Payment reminders"), [
        field({ label: t("What customers receive"), control: template, hint: t("{name}, {amount} and {shop} are filled in for each customer.") }),
        h("div", { class: "field-row" }, field({ label: t("Do not send from"), control: time(r.quietFrom, (v) => { r.quietFrom = v; }) }), field({ label: t("Until"), control: time(r.quietTo, (v) => { r.quietTo = v; }) })),
        row(t("Remind overdue customers every week"), t("Never more than {n} reminders a week to the same customer.", { n: r.maxPerWeek }), switchEl({ checked: r.autoWeekly, label: t("Weekly reminders"), onChange: (v) => { r.autoWeekly = v; } })),
        h("p", { class: "hint" }, t("Customers who ask to stop are never messaged again.")),
        h("div", null, saveBtn(() => ({ reminders: r })))], { preview }),
      block(t("Daily briefing"), [
        row(t("Send me a morning summary"), t("Sales, collections and low stock, read out loud."), switchEl({ checked: b.enabled, label: t("Daily briefing"), onChange: (v) => { b.enabled = v; } })),
        field({ label: t("Time"), control: time(b.time, (v) => { b.time = v; }) }),
        h("div", null, saveBtn(() => ({ briefing: b })))], { preview }),
      block(t("Tell me when"), [
        ...[["lowStock", t("A product is running low")], ["creditLimit", t("A customer goes over their credit limit")], ["overdue", t("A payment is overdue")], ["expiry", t("Medicines are about to expire")]].map(([key, label]) => row(label, null, switchEl({ checked: al[key], label, onChange: (v) => { al[key] = v; } }))),
        h("div", null, saveBtn(() => ({ alerts: al })))], { preview }));
  }

  /* ---------- Connections ---------- */
  function connections(s, preview) {
    const body = h("div");
    loadInto(body, ctx, () => data.connections(), (c) => h("div", { class: "stack-lg" },
      block(t("Shop computer"), [
        row(c.shopComputer.name, c.shopComputer.online ? t("Connected. Questions are answered from this computer.") : t("Not connected. Make sure it is on and online."), h("span", { class: `tag ${c.shopComputer.online ? "tag-ok" : "tag-warn"}` }, c.shopComputer.online ? t("Online") : t("Offline"))),
        h("p", { class: "hint" }, t("Your records stay on this computer. Munshi asks it questions and never keeps a copy."))]),
      block(t("WhatsApp"), [
        row(c.whatsapp.linked ? c.whatsapp.number : t("Not connected"), t("Reminders and voice notes are sent from this number."), h("span", { class: `tag ${c.whatsapp.linked ? "tag-ok" : "tag-warn"}` }, c.whatsapp.linked ? t("Connected") : t("Not connected"))),
        h("table", { class: "table" }, h("thead", null, h("tr", null, h("th", null, t("Message")), h("th", null, t("Approval")))), h("tbody", null, c.whatsapp.templates.map((m) => h("tr", null, h("td", null, t(m.name)), h("td", null, statusTag(m.status)))))),
        h("p", { class: "hint" }, t("WhatsApp must approve each kind of message before it can be sent to customers."))], { preview: c.preview }),
      block(t("Voice"), [
        row(t("Reply with a voice note"), t("Answers come back as speech as well as text."), switchEl({ checked: c.voice.replyWithVoice, label: t("Reply with a voice note"), onChange: (v) => data.saveSettings({ replyWithVoice: v }) })),
        row(t("Language you speak"), null, select({ options: [{ value: "ur-PK", label: "اردو / Roman Urdu" }, { value: "en-IN", label: "English" }, { value: "pa-PK", label: "پنجابی (soon)" }], value: c.voice.language, onChange: (v) => data.saveSettings({ voiceLanguage: v }) }))], { preview: c.preview })), { lines: 4 });
    return body;
  }

  /* ---------- Privacy and data ---------- */
  function privacy(s, preview) {
    const retention = seg([{ id: "none", label: t("Delete right away") }, { id: "7days", label: t("7 days") }, { id: "keep", label: t("Keep them") }], s.retention, (id) => data.saveSettings({ retention: id }).then((r) => resultToast(r, t("Saved"))));
    return h("div", { class: "stack-lg" },
      block(t("Voice recordings"), [h("p", { class: "muted" }, t("Recordings are deleted after Munshi has understood them, unless you choose to keep them.")), retention.el], { preview }),
      block(t("Your data"), [
        row(t("Download everything"), t("Customers, products, entries and the activity log."), actionButton(t("Request export"), "download", async () => { const r = await data.exportData(); resultToast(r, t("Your export has been downloaded."), `${t("Preview only")}: ${t("no export was started.")}`); })),
        row(t("Delete everything"), t("Removes your records from Munshi. This cannot be undone."), h("button", { class: "btn btn-danger", type: "button", onclick: wipe }, icon("trash", 18), t("Delete all my data")))], { preview }),
      h("p", { class: "hint" }, t("Munshi never states a number that did not come from your records. Customer details are removed from questions before they reach an AI service where possible.")));
  }

  async function wipe() {
    const pin = await askPin({ title: t("Enter your PIN to delete everything"), message: t("This removes your records from Munshi and cannot be undone.") });
    if (!pin) return;
    const name = ctx.me.shops?.[0]?.name ?? "DELETE";
    const input = h("input", { class: "input", autocomplete: "off", "aria-label": t("Type the shop name") });
    const dlg = openDialog({ title: t("Delete all data?"), subtitle: t("Type {name} to confirm.", { name }), body: field({ label: t("Shop name"), control: input }),
      actions: [h("button", { class: "btn btn-secondary", type: "button", onclick: () => dlg.close() }, t("Keep my data")), actionButton(t("Delete everything"), "trash", async () => { if (input.value.trim() !== name) { toast(t("The name does not match."), { tone: "error" }); return; } const r = await data.deleteData(pin); resultToast(r, t("Your data is being deleted."), `${t("Preview only")}: ${t("nothing was deleted.")}`); dlg.close(); }, { variant: "primary" })] });
    setTimeout(() => input.focus(), 30);
  }

  /* ---------- Plan and usage ---------- */
  function plan() {
    const body = h("div");
    const usd = (v) => `$${Number(v || 0).toFixed(6)}`;
    const tokens = (u = {}) => Number(u.input_tokens || 0) + Number(u.output_tokens || 0);
    const usageTile = (label, value, note) => h("div", null, h("div", { class: "stat-label" }, label), h("div", { class: "stat-value num" }, value), note && h("div", { class: "stat-note" }, note));
    const routeLabel = (r) => r.route === "catalogue" ? t("Standard lookup") : (r.model || r.provider || tokens(r) || r.cost_usd ? t("AI lookup") : t("Standard lookup"));
    loadInto(body, ctx, () => data.plan(), ({ data: p, preview: pv }) => {
      const usage = p.ai_usage ?? {};
      const mine = usage.mine ?? {};
      const shop = usage.shop ?? {};
      const recent = usage.recent ?? [];
      return h("div", { class: "stack-lg" },
        block(t("Your plan"), [row(p.name, p.price, h("span", { class: "tag tag-ok" }, t("Current"))), h("div", { class: "stack" }, h("div", { class: "spread" }, h("span", { class: "muted" }, t("Questions this month")), h("b", { class: "num" }, `${p.used} / ${p.quota}`)), meter(p.used / p.quota, p.used / p.quota > 0.85 ? "warn" : "")), h("p", { class: "hint" }, t("Renews on {date}.", { date: p.renews }))], { preview: pv }),
        block(t("AI usage"), [
          h("div", { class: "figure-row" },
            usageTile(t("Your AI calls"), fmtNumber(mine.model_requests || 0), `${fmtNumber(tokens(mine))} ${t("tokens")}`),
            usageTile(t("Your AI cost"), usd(mine.cost_usd), t("Estimated provider cost")),
            usageTile(t("Shop AI calls"), fmtNumber(shop.model_requests || 0), `${fmtNumber(tokens(shop))} ${t("tokens")}`)),
          h("dl", { class: "facts" },
            h("dt", null, t("Your total questions")), h("dd", { class: "num" }, fmtNumber(mine.requests || 0)),
            h("dt", null, t("Standard lookups")), h("dd", { class: "num" }, fmtNumber(mine.catalogue_requests || 0)),
            h("dt", null, t("Average response time")), h("dd", { class: "num" }, mine.avg_ms ? `${fmtNumber(mine.avg_ms)} ms` : "-")),
          h("p", { class: "hint" }, t("AI usage shows paid model calls separately from standard database lookups."))], { preview: pv }),
        block(t("Recent AI activity"), recent.length ? h("div", { class: "table-wrap" }, h("table", { class: "table" },
          h("thead", null, h("tr", null, h("th", null, t("Question")), h("th", null, t("Type")), h("th", { class: "num" }, t("Tokens")), h("th", { class: "num" }, t("Cost")))),
          h("tbody", null, recent.map((r) => h("tr", null,
            h("td", { dir: "auto" }, r.question || t("Question text not stored")),
            h("td", null, h("span", { class: r.route === "catalogue" ? "tag" : "tag tag-ok" }, routeLabel(r))),
            h("td", { class: "num" }, fmtNumber(tokens(r))),
            h("td", { class: "num" }, usd(r.cost_usd))))))) : emptyState({ icon: "list", title: t("No AI usage yet"), body: t("Ask a question with AI and it will appear here.") }), { preview: pv }),
        block(t("Invoices"), h("table", { class: "table" }, h("thead", null, h("tr", null, h("th", null, t("Invoice")), h("th", null, t("Period")), h("th", { class: "num" }, t("Amount")), h("th", null, t("Status")))), h("tbody", null, p.invoices.map((i) => h("tr", null, h("td", null, i.id), h("td", null, i.period), h("td", { class: "num" }, fmtMoney(i.amount)), h("td", null, h("span", { class: "tag" }, t(i.status))))))), { preview: pv }));
    }, { lines: 3 });
    return body;
  }

  /* ---------- Activity log ---------- */
  function activity() {
    const body = h("div");
    let filter = "all";
    let items = [];
    let partial = false;
    const paint = () => {
      const rows = items.filter((i) => filter === "all" || (filter === "questions" && i.kind === "question") || (filter === "entries" && ["entry", "undo", "import", "command"].includes(i.kind)) || (filter === "security" && i.kind === "security"));
      table.replaceChildren(rows.length ? h("div", { class: "table-wrap" }, h("table", { class: "table" },
        h("thead", null, h("tr", null, h("th", null, t("When")), h("th", null, t("Who")), h("th", null, t("What happened")), h("th", null, t("Confirmed by")))),
        h("tbody", null, rows.map((a) => h("tr", null, h("td", { class: "muted nowrap" }, ago(a.at)), h("td", null, a.who), h("td", { dir: "auto" }, a.text), h("td", { class: "muted" }, a.confirmed === "-" ? "-" : t(a.confirmed))))))) : emptyState({ icon: "list", title: t("Nothing here yet"), body: t("Every question, entry and change is recorded here.") }));
    };
    const table = h("div");
    loadInto(body, ctx, () => data.activity(), ({ data: d, preview: pv }) => {
      items = d.items; partial = Boolean(d.partial);
      paint();
      return h("div", { class: "stack" },
        h("div", { class: "toolbar" }, seg([{ id: "all", label: t("Everything") }, { id: "questions", label: t("Questions") }, { id: "entries", label: t("Entries") }, { id: "security", label: t("Security") }], "all", (id) => { filter = id; paint(); }).el,
          h("div", { class: "row" }, pv && previewTag(), h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: () => downloadText("munshi-activity.csv", toCsv([t("When"), t("Who"), t("What happened")], items.map((i) => [new Date(i.at * 1000).toISOString(), i.who, i.text]))) }, icon("download", 16), t("Export")))),
        table,
        h("p", { class: "hint" }, icon("shield", 14), partial ? t("Showing your questions. Entries and changes will appear here when voice entry is connected.") : t("This log cannot be edited or deleted, so you can always see what happened.")));
    });
    return body;
  }

  const sections = { shop, team, reminders, connections, privacy, plan, activity };
  await loadInto(host, ctx, async () => ({ state: await data.settings() }), ({ state }) => sections[active](state.data, state.preview), { lines: 6 });
}

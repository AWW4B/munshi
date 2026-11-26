// Settings: what is set once and left alone, one section at a time. Every control here changes something the server uses;
// settings nothing reads are not shown. Usage is shown as questions against the plan, never as tokens or provider costs.
import { h, icon, seg, switchEl, field, select, openDialog, askPin, toast, toCsv, downloadText, go } from "/common/lib.js";
import { t, getLang, setLang } from "/common/i18n.js";
import { getTheme, setTheme } from "/common/theme.js";
import { resultToast } from "/common/data.js";
import { parseAmount, timeText, dateText, numberText, toWesternDigits } from "/common/format.js";
import { money, fig, measure, stateBlock, phrase } from "/common/visual.js";
import { pageHead, loadInto, mono, actionButton } from "../ui.js";
import { dataTable } from "../table.js";
import { qrSvg } from "/common/qr.js";
import { phonesSection } from "../phones.js";

const HUB_SECTIONS = [
  { id: "shop", label: "Shop", icon: "shop" },
  { id: "team", label: "Team & phones", icon: "customers" },
  { id: "data", label: "Data", icon: "database" },
  { id: "plan", label: "Plan & activity", icon: "card" },
];

const CLOUD_SECTIONS = [HUB_SECTIONS[1], HUB_SECTIONS[3]];

// Addresses from before the tabs were merged still land on the right tab.
const LEGACY = { pos: "data", privacy: "data", reminders: "plan", connections: "plan", activity: "plan" };

export default async function settings(page, route, ctx) {
  const { data } = ctx;
  const lang = getLang();
  const owner = ctx.isOwner;
  const isCloud = ctx.me.server_role === "cloud";
  const sectionsList = isCloud ? CLOUD_SECTIONS : HUB_SECTIONS;
  const defaultSection = sectionsList[0].id;
  const asked = LEGACY[route.segments[0]] ?? route.segments[0];
  const active = sectionsList.some((s) => s.id === asked) ? asked : defaultSection;
  const host = h("div", { class: "settings-body" });
  const nav = h("nav", { class: "settings-tabs", "aria-label": t("Settings") }, sectionsList.map((s) => h("a", { href: `#/settings/${s.id}`, "aria-current": s.id === active ? "page" : null }, t(s.label))));
  page.replaceChildren(pageHead({ title: isCloud ? t("Account & Settings") : t("Settings") }), nav, host);

  const saveBtn = (patch, label = t("Save")) => owner
    ? actionButton(label, null, async () => { const r = await data.saveSettings(typeof patch === "function" ? patch() : patch); resultToast(r, t("Saved")); }, { variant: "primary" })
    : h("p", { class: "hint" }, t("Only the owner can change this."));
  const block = (title, body, sub) => h("section", { class: "settings-block" }, h("div", { class: "settings-title" }, h("h2", null, title), sub && h("p", { class: "section-sub" }, sub)), h("div", { class: "stack" }, body));
  const row = (label, hint, control) => h("div", { class: "setting-row" }, h("div", null, h("div", { class: "list-title" }, label), hint && h("div", { class: "list-sub" }, hint)), control);

  /* ---------- Your shop ---------- */
  function shop(s) {
    const f = { shopName: s.shopName, city: s.city, units: [...(s.units ?? [])], nicknames: [...(s.nicknames ?? [])] };
    const name = h("input", { class: "input", value: f.shopName, dir: "auto", disabled: !owner, oninput: (e) => { f.shopName = e.target.value; } });
    const city = h("input", { class: "input", value: f.city, dir: "auto", disabled: !owner, oninput: (e) => { f.city = e.target.value; } });

    const unitsHost = h("div", { class: "row" });
    const paintUnits = () => unitsHost.replaceChildren(...f.units.map((u, i) => h("span", { class: "chip" }, h("bdi", null, u),
      owner && h("button", { class: "chip-x", type: "button", "aria-label": t("Remove {unit}", { unit: u }), onclick: () => { f.units.splice(i, 1); paintUnits(); } }, icon("x", 14)))));
    paintUnits();
    const newUnit = h("input", { class: "input", dir: "auto", placeholder: t("carton, box, strip…"), "aria-label": t("New unit") });
    const addUnit = () => { const u = newUnit.value.trim(); if (u && !f.units.includes(u)) { f.units.push(u); paintUnits(); } newUnit.value = ""; newUnit.focus(); };
    newUnit.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); addUnit(); } });

    const nickHost = h("ul", { class: "list" });
    const paintNicks = () => nickHost.replaceChildren(...(f.nicknames.length ? f.nicknames.map((n, i) => h("li", null,
      h("span", { class: "grow", dir: "auto" }, h("b", null, n.nick), " ", h("span", { class: "muted" }, t("means")), " ", n.name),
      owner && h("button", { class: "btn btn-quiet btn-icon btn-sm", type: "button", "aria-label": t("Remove"), onclick: () => { f.nicknames.splice(i, 1); paintNicks(); } }, icon("x", 16))))
      : [h("li", { class: "muted" }, t("No nicknames yet."))]));
    paintNicks();
    const nick = h("input", { class: "input", dir: "auto", placeholder: t("What you say, e.g. Bilal bhai") });
    const full = h("input", { class: "input", dir: "auto", placeholder: t("Who or what it means, e.g. Bilal Medical") });

    return h("div", { class: "stack-lg" },
      block(t("Your shop"), [h("div", { class: "field-row" }, field({ label: t("Shop name"), control: name }), field({ label: t("City"), control: city })), h("div", null, saveBtn(() => ({ shopName: f.shopName, city: f.city })))]),
      block(t("Screen"), [
        row(t("Language"), t("Changes straight away. You stay on this page."), seg([{ id: "ur", label: "اردو" }, { id: "en", label: "English" }], lang, (id) => setLang(id)).el),
        row(t("Appearance"), t("Kept for this computer only."), seg([{ id: "system", label: t("Same as this computer") }, { id: "light", label: t("Light") }, { id: "dark", label: t("Dark") }], getTheme(), (id) => setTheme(id)).el)]),
      block(t("Units you sell in"), [unitsHost,
        owner && h("div", { class: "row" }, newUnit, h("button", { class: "btn btn-secondary", type: "button", onclick: addUnit }, icon("plus", 16), t("Add"))),
        h("div", null, saveBtn(() => ({ units: f.units })))], t("Used to understand things like \"20 carton\" when you speak.")),
      block(t("Say it your way"), [nickHost,
        owner && h("div", { class: "field-row" }, field({ label: t("Nickname"), control: nick }), field({ label: t("Means"), control: full })),
        owner && h("div", null, h("button", { class: "btn btn-secondary", type: "button", onclick: () => {
          if (!nick.value.trim() || !full.value.trim()) { toast(t("Write both the nickname and what it means."), { tone: "error" }); return; }
          f.nicknames.push({ nick: nick.value.trim(), name: full.value.trim() }); nick.value = ""; full.value = ""; paintNicks();
        } }, icon("plus", 16), t("Add nickname"))),
        h("div", null, saveBtn(() => ({ nicknames: f.nicknames })))], t("Names you use out loud, so Munshi knows who you mean.")));
  }

  /* ---------- Team ---------- */
  function team(s) {
    const approval = h("input", { class: "input num", type: "text", inputmode: "decimal", value: String(s.approvalLimit), disabled: !owner, "aria-label": t("Approval limit") });
    const undo = h("input", { class: "input num", type: "text", inputmode: "numeric", value: String(s.undoMinutes), disabled: !owner, "aria-label": t("Minutes to undo") });
    const body = h("div");
    const loadTeam = () => loadInto(body, ctx, () => data.team(), ({ data: d }) => h("div", { class: "stack" },
      dataTable({ caption: t("People who can use Munshi"), rows: d.items, rowKey: (m) => m.id, sort: { key: "name", dir: "asc" }, columns: [
        { key: "name", label: t("Name"), sort: (m) => m.name.toLowerCase(), cell: (m) => h("div", { class: "who" }, mono(m.name), h("div", null, h("div", { class: "cell-main", dir: "auto" }, m.name), m.phone && h("div", { class: "cell-sub" }, h("bdi", { dir: "ltr" }, m.phone)))) },
        { key: "role", label: t("Role"), sort: (m) => m.role, cell: (m) => t(m.role) },
        { key: "last", label: t("Last active"), sort: (m) => m.last_active, cell: (m) => (m.last_active ? `${dateText(m.last_active, lang)} ${timeText(m.last_active, lang)}` : h("span", { class: "faint" }, "-")) },
        { key: "status", label: t("Status"), cell: (m) => h("span", { class: "tag" }, t(m.status)) },
      ] }).el), { lines: 3 });
    loadTeam();
    const numberPatch = () => {
      const limit = parseAmount(approval.value);
      const minutes = parseAmount(undo.value);
      if (limit == null || minutes == null) { toast(t("Write the amounts as numbers."), { tone: "error" }); throw Object.assign(new Error(t("Write the amounts as numbers.")), { status: 400 }); }
      return { approvalLimit: limit, undoMinutes: Math.round(minutes) };
    };
    return h("div", { class: "stack-lg" },
      block(t("People who can use Munshi"), [body, owner && invite(loadTeam)]),
      owner && !isCloud && block(t("Phones"), phonesSection(ctx), t("Phones on the shop's Wi-Fi that can use Munshi.")),
      !isCloud && block(t("Approval limit"), [h("p", { class: "muted" }, t("When anyone but the owner records something above this amount, it waits for the owner to approve.")),
        h("div", { class: "field-row" }, field({ label: t("Approval limit (Rs)"), control: approval }), field({ label: t("Minutes to undo a saved entry"), control: undo })),
        h("div", null, saveBtn(numberPatch))]),
      owner && !isCloud && block(t("Owner PIN"), row(s.pinSet ? t("A PIN is set") : t("No PIN yet"), t("Asked before changing a credit limit or deleting data."),
        h("button", { class: "btn btn-secondary", type: "button", onclick: () => setPin(s.pinSet) }, icon("key", 18), s.pinSet ? t("Change PIN") : t("Set a PIN")))),
      h("details", { class: "roles" }, h("summary", null, t("What can each role do?")),
        h("dl", { class: "facts" }, h("dt", null, t("Owner")), h("dd", null, t("Everything, including approvals, the PIN and the team.")), h("dt", null, t("Accountant")), h("dd", null, t("Records and checks entries, designs and imports Records tables.")),
          h("dt", null, t("Salesman")), h("dd", null, t("Records sales and payments. Large entries wait for approval.")), h("dt", null, t("Read-only")), h("dd", null, t("Can look and ask questions. Cannot record or change anything.")))));
  }

  function invite(reload) {
    const role = select({ options: ["Salesman", "Accountant", "Read-only"].map((r) => ({ value: r, label: t(r) })), value: "Salesman" });
    const phone = h("input", { class: "input", type: "tel", dir: "ltr", placeholder: "0300 1234567", autocomplete: "off", "aria-label": t("Mobile number") });
    return h("div", { class: "stack" }, h("div", { class: "field-row" }, field({ label: t("Role"), control: role }), field({ label: t("Mobile number"), control: phone })),
      h("div", null, actionButton(t("Invite"), "plus", async () => {
        const r = await data.invite(role.querySelector("select").value, phone.value.trim());
        phone.value = "";
        reload();
        if (!r.data.code) { toast(t("Invitation sent.")); return; }
        const dlg = openDialog({ title: t("Give this code to your team member"), subtitle: r.data.hint,
          body: h("p", { class: "invite-code", dir: "ltr" }, r.data.code), actions: [h("button", { class: "btn btn-primary", type: "button", onclick: () => dlg.close() }, t("Done"))] });
      }, { variant: "secondary" })));
  }

  function setPin(hasPin) {
    const input = () => h("input", { class: "input num", type: "password", inputmode: "numeric", maxlength: 4, autocomplete: "new-password" });
    const current = hasPin ? input() : null;
    const a = input();
    const dlg = openDialog({ title: hasPin ? t("Change PIN") : t("Set a PIN"), subtitle: t("Four digits. You type it before sensitive changes."),
      body: h("div", { class: "stack" }, current && field({ label: t("Current PIN"), control: current }), field({ label: t("New PIN"), control: a })),
      actions: [h("button", { class: "btn btn-secondary", type: "button", onclick: () => dlg.close() }, t("Cancel")),
        actionButton(t("Save"), null, async () => {
          const pin = toWesternDigits(a.value);
          const now = current ? toWesternDigits(current.value) : undefined;
          if (!/^\d{4}$/.test(pin) || (current && !/^\d{4}$/.test(now))) { toast(t("Enter 4 digits."), { tone: "error" }); return; }
          const r = await data.setPin(pin, now);
          resultToast(r, t("PIN saved"));
          dlg.close();
          go("settings/team", { replace: true });
        }, { variant: "primary" })] });
    setTimeout(() => (current ?? a).focus(), 30);
  }

  /* ---------- Reminders ---------- */
  function reminders(s) {
    const r = { ...s.reminders };
    const template = h("textarea", { class: "textarea", dir: "auto", rows: 3, disabled: !owner, oninput: (e) => { r.template = e.target.value; } }, r.template);
    const time = (value, on) => h("input", { class: "input num time", type: "time", value, disabled: !owner, oninput: (e) => on(e.target.value) });
    return h("div", { class: "stack-lg" },
      block(t("Payment reminders"), [
        field({ label: t("What customers receive"), control: template, hint: t("{name}, {amount} and {shop} are filled in for each customer.") }),
        h("div", { class: "field-row" }, field({ label: t("Do not send from"), control: time(r.quietFrom, (v) => { r.quietFrom = v; }) }), field({ label: t("Until"), control: time(r.quietTo, (v) => { r.quietTo = v; }) })),
        row(t("Remind overdue customers every week"), t("Never more than {n} reminders a week to the same customer.", { n: r.maxPerWeek }), switchEl({ checked: r.autoWeekly, disabled: !owner, label: t("Weekly reminders"), onChange: (v) => { r.autoWeekly = v; } })),
        h("p", { class: "hint" }, t("Customers who ask to stop are never messaged again.")),
        h("div", null, saveBtn(() => ({ reminders: r })))]));
  }

  /* ---------- Quick login: a QR code that signs a phone in as this account ---------- */
  async function showPhoneLogin() {
    const picture = h("div", { class: "qr-box" });
    const note = h("p", { class: "hint", role: "status" });
    let timer = null;
    let expiresAt = 0;
    const tick = () => {
      if (!picture.isConnected) { clearInterval(timer); return; }
      const left = Math.max(0, Math.round(expiresAt - Date.now() / 1000));
      picture.classList.toggle("expired", left === 0);
      note.textContent = left > 0 ? t("Expires in {time}.", { time: `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}` }) : t("This code has expired. Press New code.");
    };
    async function fresh() {
      try {
        const res = await data.createLoginLink();
        const code = res?.code || res?.data?.code;
        picture.replaceChildren(await qrSvg(`${location.origin}/app/#/q/${code}`));
        expiresAt = Date.now() / 1000 + (res?.expires_in || res?.data?.expires_in || 300);
        clearInterval(timer);
        timer = setInterval(tick, 1000);
        tick();
      } catch (error) {
        note.textContent = t("Could not make a code. Try again.");
      }
    }
    const dlg = openDialog({
      title: t("Log in on your phone"),
      subtitle: t("Scan this with the Munshi app on your phone. It works once, for 5 minutes."),
      body: h("div", { class: "stack" }, picture, note),
      actions: [h("button", { class: "btn btn-secondary", type: "button", onclick: fresh }, t("New code")),
        h("button", { class: "btn btn-primary", type: "button", onclick: () => dlg.close() }, t("Done"))],
      onClose: () => clearInterval(timer),
    });
    await fresh();
  }

  /* ---------- Connections ---------- */
  function connections() {
    const body = h("div");
    if (isCloud) {
      const codeBlock = block(t("Shop computer link"), [
        row(
          t("Link a shop computer"),
          t("Munshi Desktop runs locally on your shop computer. Generate a one-time code here to link it to this account."),
          owner && actionButton(t("Generate link code"), "key", async () => {
            try {
              const res = await data.createAgentCode();
              const code = res?.code || res?.data?.code;
              const dlg = openDialog({
                title: t("Shop Computer Link Code"),
                subtitle: t("Valid for 24 hours. Enter this on your shop computer."),
                body: h("div", { class: "stack" },
                  h("p", { class: "invite-code", dir: "ltr", style: "font-size: 28px; font-weight: bold; text-align: center; letter-spacing: 2px;" }, code),
                  h("p", { class: "hint" }, t("On your shop computer, open Munshi Desktop, then Settings > Data, and enter this code to connect."))
                ),
                actions: [h("button", { class: "btn btn-primary", type: "button", onclick: () => dlg.close() }, t("Done"))]
              });
            } catch (e) {
              toast(e.message || t("Could not generate code."), { tone: "error" });
            }
          }, { variant: "primary" })
        ),
        h("p", { class: "hint" }, t("Your POS records stay entirely on your shop computer. Munshi Cloud only proxies queries and never keeps a copy of your records."))
      ]);
      const phoneBlock = block(t("Log in on your phone"), [
        row(t("Quick login"), t("Show a code, then scan it with the Munshi app on your phone. It works once, for 5 minutes."),
          actionButton(t("Show QR code"), "key", () => showPhoneLogin(), { variant: "primary" }))]);
      body.replaceChildren(phoneBlock, codeBlock);
      return body;
    }

    const online = ctx.status().shopComputer.online;
    loadInto(body, ctx, () => data.connections(), ({ data: c }) => h("div", { class: "stack-lg" },
      block(t("Shop computer"), [
        row(h("bdi", null, ctx.me.shops?.[0]?.name ?? "-"), online ? t("Connected. Questions are answered from this computer.") : t("Not connected. Make sure it is on and online."),
          h("span", { class: "row-tight" }, icon(online ? "monitor" : "alert", 16), online ? t("Online") : t("Offline"))),
        h("p", { class: "hint" }, t("Your records stay on this computer. Munshi asks it questions and never keeps a copy."))]),
      block(t("WhatsApp"), [
        row(c.whatsapp.linked ? h("bdi", { dir: "ltr" }, c.whatsapp.number) : t("Not connected"), t("Reminders are sent from this number."), h("span", { class: "tag" }, c.whatsapp.linked ? t("Connected") : t("Not connected"))),
        c.whatsapp.templates?.length > 0 && dataTable({ caption: t("Messages WhatsApp has approved"), rows: c.whatsapp.templates, rowKey: (m) => m.name, columns: [
          { key: "name", label: t("Message"), cell: (m) => t(m.name) }, { key: "status", label: t("Approval"), cell: (m) => h("span", { class: "tag" }, t(m.status)) }] }).el,
        h("p", { class: "hint" }, t("WhatsApp must approve each kind of message before it can be sent to customers."))]),
      block(t("Voice"), [
        row(t("Reply with a voice note"), t("Answers come back as speech as well as text."), switchEl({ checked: c.voice.replyWithVoice, disabled: !owner, label: t("Reply with a voice note"), onChange: async (v) => resultToast(await data.saveSettings({ replyWithVoice: v }), t("Saved")) })),
        row(t("Language you speak"), null, select({ options: [{ value: "ur-PK", label: "اردو / Roman Urdu" }, { value: "en-IN", label: "English" }], value: c.voice.language, onChange: async (v) => resultToast(await data.saveSettings({ voiceLanguage: v }), t("Saved")) }))])), { lines: 4 });
    return body;
  }

  /* ---------- Shop data & POS (Hub only) ---------- */
  function pos() {
    const body = h("div", { class: "stack-lg" });

    async function loadPos() {
      body.replaceChildren(h("p", { class: "muted" }, t("Loading POS settings…")));
      try {
        const [linkRes, mapRes] = await Promise.all([
          data.posLinkStatus().catch(() => ({ linked: false })),
          data.posMapping().catch(() => ({ connected: false })),
        ]);
        paintPos(linkRes, mapRes);
      } catch (err) {
        body.replaceChildren(h("div", { class: "note tone-alert" }, icon("alert", 18), h("p", null, t("Could not load POS settings: {err}", { err: err.message || err }))));
      }
    }

    function paintPos(linkStatus, mapping) {
      const isLinked = Boolean(linkStatus?.linked);
      const isConnected = Boolean(mapping?.connected);
      const source = mapping?.source || {};
      const concepts = mapping?.concepts || {};
      const tables = mapping?.tables || [];
      const allowedTables = new Set(mapping?.allowed_tables || []);
      const edits = {};

      // 1. Link this computer to Munshi Cloud
      const linkCard = (() => {
        if (isLinked) {
          return block(t("Munshi Cloud link"), [
            row(
              h("b", null, t("Linked to Munshi Cloud")),
              linkStatus.shop_name ? t("Shop: {name} · {url}", { name: linkStatus.shop_name, url: linkStatus.cloud_url || "" }) : (linkStatus.cloud_url || ""),
              owner && h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: async () => {
                if (!confirm(t("Are you sure you want to unlink this shop computer from Munshi Cloud?"))) return;
                await data.posUnlink();
                toast(t("Unlinked from Munshi Cloud"));
                loadPos();
              } }, icon("logout", 14), t("Unlink computer"))
            ),
            h("p", { class: "hint" }, t("Natural language queries and model calls go through the Munshi Cloud AI proxy. No secrets are stored on this PC."))
          ]);
        }
        const codeInput = h("input", { class: "input num", placeholder: "e.g. 123-456-789", autocomplete: "off", dir: "ltr" });
        return block(t("Link this computer to your Munshi account"), [
          h("p", { class: "muted" }, t("To use Munshi's AI features, link this shop computer to your Munshi Cloud account using a one-time code from the Cloud Portal (Settings -> Shop computer link).")),
          h("div", { class: "field-row" }, field({ label: t("Link code"), control: codeInput })),
          owner && h("div", null, actionButton(t("Link computer"), "link", async () => {
            const code = codeInput.value.trim();
            if (!code) { toast(t("Enter the link code from your cloud account."), { tone: "error" }); return; }
            try {
              await data.posLink(code);
              toast(t("Shop computer linked successfully!"));
              loadPos();
            } catch (e) {
              toast(e.message || t("Could not link computer. Please check the code."), { tone: "error" });
            }
          }, { variant: "primary" }))
        ]);
      })();

      // 2. Database source selection
      const sourceCard = (() => {
        const customPathInput = h("input", { class: "input", placeholder: "e.g. C:\\NexoPOS\\pos.sqlite", dir: "ltr" });
        const sourceLabel = !isConnected
          ? t("No database selected")
          : source.kind === "shop"
            ? t("Using Munshi's built-in shop database")
            : t("Using POS database: {path}", { path: source.path || "" });

        // A shop has one POS. Searching the computer is only done when the owner asks, and choosing a file replaces the current one.
        const found = h("div", { class: "stack", style: "margin: 12px 0;" });
        const search = async (btn) => {
          const { candidates = [] } = await data.posCandidates();
          const files = candidates.filter((c) => c.path);
          found.replaceChildren(files.length
            ? h("ul", { class: "list" }, files.map((c) => h("li", null,
              h("span", { class: "grow", dir: "ltr" }, c.path),
              h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: async () => {
                try { await data.posSource("file", c.path); toast(t("Connected to {path}", { path: c.path })); loadPos(); } catch (e) { toast(e.message, { tone: "error" }); }
              } }, t("Use this file"))))) 
            : h("p", { class: "muted" }, t("No other POS database was found on this computer.")));
        };

        return block(t("Shop database source"), [
          row(
            h("b", null, sourceLabel),
            t("Choose whether Munshi answers from its own built-in shop records or reads your existing POS database file directly."),
            h("span", { class: "tag" }, isConnected ? t("Active") : t("Not configured"))
          ),
          owner && h("div", { class: "row", style: "margin: 8px 0;" },
            source.kind === "file" && actionButton(t("Disconnect this POS"), "logout", async () => {
              if (!confirm(t("Stop reading this POS database and go back to Munshi's own records?"))) return;
              await data.posSource("shop", null);
              toast(t("Back to Munshi's own records"));
              loadPos();
            }, { variant: "secondary" }),
            actionButton(t("Look for a POS on this computer"), "search", search, { variant: "secondary" })
          ),
          found,
          owner && h("div", { class: "stack" },
            h("div", { class: "field-row" }, field({ label: t("Or connect SQLite / POS database by file path"), control: customPathInput })),
            h("div", null, actionButton(t("Connect file"), "database", async () => {
              const p = customPathInput.value.trim();
              if (!p) { toast(t("Enter a database file path."), { tone: "error" }); return; }
              try { await data.posSource("file", p); } catch (e) { toast(e.message, { tone: "error" }); return; }
              toast(t("Connected to {path}", { path: p }));
              loadPos();
            }, { variant: "secondary" }))
          )
        ]);
      })();

      // 3. Mapping Review Screen
      const mappingCard = (() => {
        if (!isConnected) {
          return block(t("POS Mapping Review"), h("p", { class: "muted" }, t("Choose a database source above first to review and configure table mappings.")));
        }

        const conceptEntries = Object.entries(concepts);
        const conceptCards = conceptEntries.map(([cName, cInfo]) => {
          const statusTone = cInfo.status === "ready" ? "is-on" : (cInfo.status === "needs_review" ? "owed" : "alert");
          const statusText = cInfo.status === "ready" ? t("Ready") : (cInfo.status === "needs_review" ? t("Needs review") : t("Unmapped"));

          const fieldEntries = Object.entries(cInfo.fields || {});
          const fieldRows = fieldEntries.map(([fName, fInfo]) => {
            const conf = fInfo.confidence != null ? Math.round(fInfo.confidence * 100) : null;
            const confBadge = conf != null
              ? h("span", { class: `tag ${conf >= 80 ? "tone-ok" : (conf >= 50 ? "tone-alert" : "tone-owed")}` }, `${conf}%`)
              : h("span", { class: "tag faint" }, "-");

            const colInput = h("input", {
              class: "input input-sm",
              value: fInfo.source || "",
              placeholder: t("column name"),
              dir: "ltr",
              disabled: !owner,
              oninput: (e) => {
                edits[cName] = edits[cName] || { fields: {} };
                edits[cName].fields = edits[cName].fields || {};
                edits[cName].fields[fName] = e.target.value.trim() || null;
              }
            });

            return h("tr", null,
              h("td", null, h("b", null, fInfo.label || fName), fInfo.required ? h("span", { class: "faint", style: "color: var(--color-danger, #d32f2f); margin-left: 4px;" }, "*") : null),
              h("td", null, colInput),
              h("td", null, confBadge),
              h("td", { class: "muted" }, fInfo.reason || (fInfo.source ? "" : t("Missing")))
            );
          });

          return h("div", { class: "mapping-concept-card stack", style: "border: 1px solid var(--border-subtle, #e0e0e0); border-radius: 8px; padding: 16px; margin-bottom: 12px;" },
            h("div", { class: "row", style: "justify-content: space-between; align-items: baseline;" },
              h("div", null,
                h("h3", { style: "margin: 0;" }, cInfo.label || cName),
                h("p", { class: "section-sub", style: "margin: 4px 0;" }, cInfo.description || "")
              ),
              h("span", { class: `tag tone-${statusTone}` }, statusText)
            ),
            h("div", { class: "muted", style: "margin-bottom: 8px;" }, t("Table: {table}", { table: cInfo.table || t("Not mapped") })),
            h("table", { class: "table table-sm" },
              h("thead", null, h("tr", null, h("th", null, t("Field")), h("th", null, t("Source column")), h("th", null, t("Confidence")), h("th", null, t("Notes")))),
              h("tbody", null, fieldRows)
            )
          );
        });

        const datasets = mapping.datasets || [];
        const unavailable = mapping.unavailable || {};
        const datasetOverview = h("div", { class: "stack", style: "margin-top: 16px;" },
          h("h4", null, t("Working screens and datasets:")),
          h("ul", { class: "list" },
            datasets.map((d) => h("li", null, h("span", { class: "tag tone-ok" }, t("Ready")), h("span", null, d))),
            Object.entries(unavailable).map(([d, reason]) => h("li", null, h("span", { class: "tag tone-alert" }, t("Disabled")), h("span", null, h("b", null, d), ": ", reason)))
          )
        );

        return block(t("Concept & Field Mapping Review"), [
          mapping.stale && h("div", { class: "note tone-alert", style: "margin-bottom: 12px;" }, icon("alert", 18), h("p", null, t("The database schema has changed since the last review. Please verify the mappings below."))),
          h("p", { class: "muted" }, t("Template: {tpl} · Revision: {rev} · {conf}", {
            tpl: mapping.template || t("Custom / Generic"),
            rev: mapping.revision || 1,
            conf: mapping.confirmed_at ? t("Confirmed at {time}", { time: dateText(mapping.confirmed_at, lang) }) : t("Unconfirmed")
          })),
          h("div", { class: "stack" }, conceptCards),
          datasetOverview,
          owner && h("div", { style: "margin-top: 16px;" },
            actionButton(t("Confirm Mapping"), "check", async () => {
              await data.confirmPosMapping(edits);
              toast(t("Mapping confirmed successfully!"));
              loadPos();
            }, { variant: "primary" })
          )
        ], t("Check that each concept and column matches your POS structure. Low-confidence fields will disable the affected screen until confirmed."));
      })();

      // 4. Allowed Tables for Free-Text Questions (NL2SQL)
      const tablesCard = (() => {
        if (!isConnected || !tables.length) return null;
        const selected = new Set(allowedTables);
        const tableCheckboxes = tables.map((tbl) => {
          const cb = h("input", {
            type: "checkbox",
            checked: selected.has(tbl.name),
            disabled: !owner,
            onchange: (e) => {
              if (e.target.checked) selected.add(tbl.name);
              else selected.delete(tbl.name);
            }
          });
          return h("label", { class: "row-tight", style: "display: inline-flex; align-items: center; margin-right: 16px; margin-bottom: 8px;" },
            cb,
            h("span", { dir: "ltr" }, tbl.name, h("small", { class: "muted" }, ` (${tbl.rows ?? 0} rows)`))
          );
        });

        return block(t("Tables allowed for natural-language questions"), [
          h("p", { class: "muted" }, t("Select which tables the AI assistant is allowed to query with SELECT statements when answering free-text questions.")),
          h("div", { style: "display: flex; flex-wrap: wrap; margin: 12px 0;" }, tableCheckboxes),
          owner && h("div", null, actionButton(t("Save Allowed Tables"), "check", async () => {
            await data.posTables(Array.from(selected));
            toast(t("Allowed tables updated"));
            loadPos();
          }, { variant: "secondary" }))
        ]);
      })();

      // 5. Business Glossary
      const glossaryCard = (() => {
        if (!isConnected) return null;
        const glossaryInput = h("textarea", { class: "textarea", rows: 4, placeholder: t("e.g. panadol means paracetamol"), disabled: !owner });
        return block(t("Shop glossary and synonyms"), [
          h("p", { class: "muted" }, t("Teach Munshi terms, nicknames, or abbreviations specific to your store. The AI uses these to understand spoken or typed questions.")),
          field({ label: t("Glossary terms (one per line)"), control: glossaryInput }),
          owner && h("div", null, actionButton(t("Save Glossary"), "edit", async () => {
            await data.posGlossary(glossaryInput.value);
            toast(t("Glossary saved"));
          }, { variant: "secondary" }))
        ]);
      })();

      // 6. Verified Query Feedback (Thumbs-up)
      const feedbackCard = (() => {
        if (!isConnected) return null;
        const qInput = h("input", { class: "input", placeholder: t("Question (e.g. Who owes more than 50k?)"), dir: "auto" });
        const sqlInput = h("textarea", { class: "textarea", rows: 3, placeholder: "SELECT ...", dir: "ltr" });
        return block(t("Submit verified question example"), [
          h("p", { class: "muted" }, t("Teach Munshi correct SQL queries for complex questions so it remembers them for future queries.")),
          field({ label: t("Question"), control: qInput }),
          field({ label: t("Verified SQL"), control: sqlInput }),
          h("div", null, actionButton(t("Submit Example"), "plus", async () => {
            const q = qInput.value.trim();
            const sql = sqlInput.value.trim();
            if (!q || !sql) { toast(t("Enter both the question and the SQL statement."), { tone: "error" }); return; }
            await data.posFeedback(q, sql);
            toast(t("Example submitted and remembered!"));
            qInput.value = "";
            sqlInput.value = "";
          }, { variant: "secondary" }))
        ]);
      })();

      body.replaceChildren(
        linkCard,
        sourceCard,
        mappingCard,
        tablesCard,
        glossaryCard,
        feedbackCard
      );
    }

    loadPos();
    return body;
  }

  /* ---------- Data ---------- */
  async function downloadBackup() {
    const response = await fetch("/api/records/backup", { headers: { Authorization: `Bearer ${ctx.api.token.get()}` } });
    if (!response.ok) { toast(t("The backup could not be made."), { tone: "error" }); return; }
    const name = (response.headers.get("Content-Disposition") || "").match(/filename="([^"]+)"/)?.[1] || "munshi-backup.munshibak";
    const a = h("a", { href: URL.createObjectURL(await response.blob()), download: name });
    document.body.append(a); a.click(); a.remove();
    toast(t("Backup downloaded. Keep it somewhere safe, with your recovery key."));
  }

  function dataTab() {
    return h("div", { class: "stack-lg" }, pos(),
      block(t("Your data"), [
        row(t("Bring in a file"), t("Excel or CSV from your old records."), h("a", { class: "btn btn-secondary", href: "#/import" }, icon("upload", 18), t("Bring in a file"))),
        row(t("Download everything"), t("Customers, entries, settings and the activity log, as one file."), actionButton(t("Download"), "download", async () => { const r = await data.exportData(); resultToast(r, t("Your export has been downloaded.")); })),
        owner && row(t("Back up"), t("A copy of your records you can keep safe or move to another computer."), actionButton(t("Back up now"), "download", downloadBackup)),
        owner && row(t("Delete everything"), t("Removes your records from Munshi. This cannot be undone."), h("button", { class: "btn btn-danger", type: "button", onclick: wipe }, icon("trash", 18), t("Delete all my data")))]),
      h("p", { class: "hint" }, t("Munshi never states a number that did not come from your records.")));
  }

  async function wipe() {
    const pin = await askPin({ title: t("Enter your PIN to delete everything"), message: t("This removes your records from Munshi and cannot be undone.") });
    if (!pin) return;
    const name = ctx.me.shops?.[0]?.name ?? "DELETE";
    const input = h("input", { class: "input", autocomplete: "off", dir: "auto", "aria-label": t("Type the shop name") });
    const dlg = openDialog({ title: t("Delete all data?"), subtitle: t("Type {name} to confirm.", { name }), body: field({ label: t("Shop name"), control: input }),
      actions: [h("button", { class: "btn btn-secondary", type: "button", onclick: () => dlg.close() }, t("Keep my data")),
        actionButton(t("Delete everything"), "trash", async () => { if (input.value.trim() !== name) { toast(t("The name does not match."), { tone: "error" }); return; } const r = await data.deleteData(pin); resultToast(r, t("Your data is being deleted.")); dlg.close(); }, { variant: "danger" })] });
    setTimeout(() => input.focus(), 30);
  }

  /* ---------- Plan and usage ---------- */
  function plan() {
    const body = h("div");
    loadInto(body, ctx, () => data.plan(), ({ data: p }) => {
      const share = p.quota ? p.used / p.quota : 0;
      return h("div", { class: "stack-lg" },
        block(t("Your plan"), [
          row(h("b", null, p.name), p.price, null),
          h("p", { class: "say-sentence read" }, phrase("You have asked {used} of your {quota} questions this month.", { used: fig(numberText(p.used)), quota: fig(numberText(p.quota)) }), " ", t("It renews on {date}.", { date: p.renews })),
          measure({ parts: [{ key: "used", value: Math.min(p.used, p.quota), pattern: share > 0.85 ? "hatch" : "solid", tone: share > 0.85 ? "alert" : "ink" }], scale: p.quota || 1, format: (n) => numberText(n),
            label: t("{used} of {quota} questions used.", { used: numberText(p.used), quota: numberText(p.quota) }) }),
          h("p", { class: "hint" }, t("Only questions count. Opening screens, recording entries and reminders are free."))]),
        p.invoices?.length > 0 && block(t("Invoices"), dataTable({ caption: t("Invoices"), rows: p.invoices, rowKey: (i) => i.id, columns: [
          { key: "id", label: t("Invoice"), cell: (i) => i.id }, { key: "period", label: t("Period"), cell: (i) => i.period },
          { key: "amount", label: t("Amount"), num: true, cell: (i) => money(i.amount) }, { key: "status", label: t("Status"), cell: (i) => h("span", { class: "tag" }, t(i.status)) }] }).el));
    }, { lines: 3 });
    return body;
  }

  /* ---------- Activity log ---------- */
  function activity() {
    const body = h("div");
    let filter = "all";
    let items = [];
    const table = h("div");
    const paint = () => {
      const rows = items.filter((i) => filter === "all" || (filter === "questions" && i.kind === "question") || (filter === "entries" && ["entry", "undo", "import", "command"].includes(i.kind)) || (filter === "security" && i.kind === "security"));
      table.replaceChildren(rows.length
        ? dataTable({ caption: t("Activity log"), rows, rowKey: (a) => a.id, sort: { key: "at", dir: "desc" }, compact: true, columns: [
          { key: "at", label: t("When"), sort: (a) => a.at, cell: (a) => h("span", { class: "nowrap" }, `${dateText(a.at, lang)} ${timeText(a.at, lang)}`) },
          { key: "who", label: t("Who"), sort: (a) => a.who, cell: (a) => h("bdi", null, a.who) },
          { key: "text", label: t("What happened"), cell: (a) => h("span", { dir: "auto" }, a.text) },
          { key: "confirmed", label: t("Confirmed by"), cell: (a) => (a.confirmed === "-" ? h("span", { class: "faint" }, "-") : t(a.confirmed)) }] }).el
        : stateBlock({ kind: "empty", title: t("Nothing here yet"), body: t("Every question, entry and change is recorded here.") }));
    };
    loadInto(body, ctx, () => data.activity(), ({ data: d }) => {
      items = d.items;
      paint();
      return h("div", { class: "stack" },
        h("div", { class: "toolbar" }, seg([{ id: "all", label: t("Everything") }, { id: "questions", label: t("Questions") }, { id: "entries", label: t("Entries") }, { id: "security", label: t("Security") }], "all", (id) => { filter = id; paint(); }).el,
          h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: () => downloadText("munshi-activity.csv", toCsv([t("When"), t("Who"), t("What happened")], items.map((i) => [new Date(i.at * 1000).toISOString(), i.who, i.text]))) }, icon("download", 16), t("Export"))),
        table,
        h("p", { class: "hint" }, t("This log cannot be edited or deleted, so you can always see what happened.")));
    });
    return body;
  }

  function planTab() {
    const rem = h("div");
    if (!isCloud) loadInto(rem, ctx, () => data.settings(), ({ data: d }) => reminders(d), { lines: 4 });
    return h("div", { class: "stack-lg" }, plan(), connections(), !isCloud && rem, block(t("Activity log"), activity()));
  }

  const sections = { shop, team, data: dataTab, plan: planTab };
  // Shop and Team read the saved settings first; the other tabs load their own data.
  if (!isCloud && (active === "shop" || active === "team")) loadInto(host, ctx, () => data.settings(), ({ data: s }) => sections[active](s), { lines: 6 });
  else host.replaceChildren(sections[active]({}));
}

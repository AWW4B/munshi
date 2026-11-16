// Bring in old records: a spreadsheet, or a photo of a bill or khata page. Always summarised and approved before saving.
import { h, icon, tabs, go, fmtMoney, fmtNumber, previewTag, skeleton, errorState } from "/common/lib.js";
import { t, speechLang } from "/common/i18n.js";
import { canSpeak, speak } from "/common/voice.js";
import { resultToast } from "/common/data.js";
import { pageHead, actionButton } from "../ui.js";

export default async function importView(page, route, ctx) {
  const { data, me } = ctx;
  let mode = route.query.mode === "scan" ? "scan" : "file";
  const stage = h("div", { class: "import-stage" });
  const modeTabs = tabs([{ id: "file", label: t("A spreadsheet") }, { id: "scan", label: t("A photo of a bill or khata page") }], mode, (id) => { mode = id; choose(); });
  page.replaceChildren(pageHead({ title: t("Add your records"), subtitle: t("Munshi reads it, tells you what it found, and saves only after you say yes.") }), modeTabs.el, h("div", { class: "tab-panel" }, stage));
  choose();

  function steps(n) {
    return h("div", { class: "steps", "aria-label": t("Step {n} of 3", { n }) }, [1, 2, 3].map((i) => h("span", { class: i <= n ? "on" : "" })), h("small", { class: "muted" }, t("Step {n} of 3", { n })));
  }

  /* ---------- Step 1: choose ---------- */
  function choose() {
    const isFile = mode === "file";
    const input = h("input", { type: "file", class: "sr-only", id: "import-file", accept: isFile ? ".xlsx,.xls,.csv" : "image/*", ...(isFile ? {} : { capture: "environment" }) });
    const discovery = h("div");
    const zone = h("label", { class: "dropzone", for: "import-file", tabindex: 0 },
      icon(isFile ? "upload" : "camera", 28),
      h("b", null, isFile ? t("Choose a file, or drop it here") : t("Take or choose a photo")),
      h("span", { class: "muted" }, isFile ? t("Excel or CSV, from your old POS or stock book") : t("A bill, an invoice or a page from your khata")));
    zone.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); } });
    for (const type of ["dragover", "dragenter"]) zone.addEventListener(type, (e) => { e.preventDefault(); zone.classList.add("over"); });
    for (const type of ["dragleave", "drop"]) zone.addEventListener(type, () => zone.classList.remove("over"));
    zone.addEventListener("drop", (e) => { e.preventDefault(); if (e.dataTransfer.files[0]) begin(e.dataTransfer.files[0]); });
    input.addEventListener("change", () => input.files[0] && begin(input.files[0]));
    stage.replaceChildren(steps(1), zone, input,
      h("ul", { class: "list hints" },
        h("li", null, icon("check", 16), h("span", null, isFile ? t("Columns are matched for you: names, phone numbers, products, quantities and balances.") : t("Handwriting is read as a draft. You check every line before it is saved."))),
        h("li", null, icon("check", 16), h("span", null, t("Nothing is saved until you approve the summary."))),
        h("li", null, icon("check", 16), h("span", null, t("Duplicates and clashes with your current records are shown first.")))),
      discovery);
    paintDiscovery(discovery);
  }

  async function paintDiscovery(host) {
    try {
      const r = await data.posDiscoveryPermission();
      const allowed = Boolean(r.data.allowed);
      host.replaceChildren(h("div", { class: "draft draft-plain" },
        h("div", { class: `banner ${allowed ? "banner-ok" : "banner-warn"}` },
          icon(allowed ? "check" : "lock", 18),
          h("div", null,
            h("b", null, t("Connect existing POS")),
            h("p", null, t("Munshi will ask permission before reading table names, column names, safe sample rows or row counts.")),
            h("p", { class: "muted" }, allowed ? t("Discovery is allowed") : t("Discovery is not allowed")),
            h("details", null,
              h("summary", null, t("Set up the agent on your POS computer")),
              h("p", null, t("Install Munshi Agent on the computer that holds your POS database. Open its private setup link and approve each step there.")),
              h("code", null, "python -m munshi_agent discover"),
              h("p", { class: "muted" }, t("The current discovery connector supports SQLite. Ask your administrator for an enrollment code to connect it to Munshi."))))),
          me.role === "owner"
            ? actionButton(allowed ? t("Revoke permission") : t("Allow schema discovery"), allowed ? "x" : "check", async () => {
                const updated = await data.setPosDiscoveryPermission(!allowed);
                resultToast(updated, !allowed ? t("Schema discovery allowed") : t("Schema discovery stopped"), `${t("Preview only")}: ${t("permission was not changed.")}`);
                await paintDiscovery(host);
              }, { variant: allowed ? "secondary" : "primary", small: true })
            : h("span", { class: "muted" }, t("Only the owner can change this permission.")))));
    } catch {
      host.replaceChildren(h("div", { class: "banner banner-warn" }, icon("alert", 18), h("p", null, t("Could not load POS discovery permission."))));
    }
  }

  async function begin(file) {
    stage.replaceChildren(steps(2), h("div", { class: "stack" }, h("p", { class: "muted" }, mode === "file" ? t("Reading {name}…", { name: file.name }) : t("Reading the page…")), skeleton(4)));
    try {
      if (mode === "file") { const r = await data.importPreview(file); summary(r.data, r.preview); }
      else { const r = await data.scanBill(file); scanned(r.data, r.preview); }
    } catch (error) {
      stage.replaceChildren(errorState({ title: t("We could not read that"), body: error.message, onRetry: choose, actionLabel: t("Choose another file") }));
    }
  }

  /* ---------- Step 2: summary (spreadsheet) ---------- */
  function summary(d, preview) {
    const f = d.found;
    const spoken = t("I found {c} customers, {p} products and {s} sales. {i} things need a look before saving.", { c: fmtNumber(f.customers), p: fmtNumber(f.products), s: fmtNumber(f.sales), i: d.issues.length });
    stage.replaceChildren(steps(2),
      h("div", { class: "stack-lg" },
        h("div", null, h("h2", null, t("Here is what we found")), preview && h("p", null, previewTag(t("Sample summary. Real counts appear when imports are connected."))),
          h("div", { class: "figure-row import-found" },
            [[t("Customers"), f.customers], [t("Products"), f.products], [t("Sales"), f.sales]].map(([label, n]) => h("div", null, h("div", { class: "stat-label" }, label), h("div", { class: "stat-value figure" }, fmtNumber(n))))),
          canSpeak && h("button", { class: "btn btn-quiet btn-sm", type: "button", onclick: () => speak(spoken, speechLang()) }, icon("speaker", 16), t("Read this to me"))),
        h("div", null, h("h3", null, t("How your columns were matched")), h("div", { class: "table-wrap" }, h("table", { class: "table" },
          h("thead", null, h("tr", null, h("th", null, t("In your file")), h("th", null, t("Becomes")), h("th", null, t("Example")), h("th", null, t("Match")))),
          h("tbody", null, d.mapping.map((m) => h("tr", null, h("td", null, m.source), h("td", { class: "cell-main" }, t(m.target)), h("td", { class: "muted", dir: "auto" }, m.sample), h("td", null, h("span", { class: `tag ${m.confidence === "high" ? "tag-ok" : "tag-warn"}` }, m.confidence === "high" ? t("Sure") : t("Check")))))))),),
        d.issues.length > 0 && h("div", null, h("h3", null, t("Needs a look")), h("ul", { class: "list" }, d.issues.map((i) => h("li", null, icon("alert", 18), h("div", { class: "grow" }, h("div", { class: "list-title" }, `${t(i.kind)} (${i.count})`), h("div", { class: "list-sub", dir: "auto" }, i.text)), h("span", { class: "muted" }, i.kind === "Possible duplicates" ? t("We will combine them") : t("We will fix it")))))),
        h("div", { class: "row" },
          h("button", { class: "btn btn-secondary", type: "button", onclick: choose }, t("Choose a different file")),
          actionButton(t("Looks right, continue"), "arrow-right", async () => finish(d, preview), { variant: "primary" }))));
  }

  /* ---------- Step 2: summary (photo) ---------- */
  function scanned(d, preview) {
    const picked = new Set(d.rows.map((r) => r.id));
    const total = () => d.rows.filter((r) => picked.has(r.id)).reduce((a, r) => a + r.amount, 0);
    const totalEl = h("b", { class: "num" }, fmtMoney(total()));
    stage.replaceChildren(steps(2), h("div", { class: "stack-lg" },
      h("div", null, h("h2", null, t("We read {n} lines", { n: d.rows.length })), h("p", { class: "muted" }, d.page), preview && previewTag(t("Sample reading. Real photos are read when scanning is connected."))),
      h("div", { class: "table-wrap" }, h("table", { class: "table" },
        h("thead", null, h("tr", null, h("th"), h("th", null, t("Customer")), h("th", null, t("What")), h("th", { class: "num" }, t("Amount")), h("th", null, t("Confidence")))),
        h("tbody", null, d.rows.map((r) => h("tr", null,
          h("td", null, h("input", { type: "checkbox", checked: true, "aria-label": t("Include this line"), onchange: (e) => { e.target.checked ? picked.add(r.id) : picked.delete(r.id); totalEl.textContent = fmtMoney(total()); } })),
          h("td", { class: "cell-main", dir: "auto" }, r.party), h("td", { dir: "auto" }, r.detail), h("td", { class: "num" }, fmtMoney(r.amount)),
          h("td", null, h("span", { class: `tag ${r.confidence >= 0.8 ? "tag-ok" : "tag-warn"}` }, r.confidence >= 0.8 ? t("Sure") : t("Check this line"))))))),),
      h("div", { class: "spread" }, h("span", { class: "muted" }, t("Total of the lines you keep")), totalEl),
      h("div", { class: "row" }, h("button", { class: "btn btn-secondary", type: "button", onclick: choose }, t("Try another photo")),
        actionButton(t("Save these lines"), "check", async () => finish({ draftId: d.draft_id, keep: [...picked] }, preview, true), { variant: "primary" }))));
  }

  /* ---------- Step 3: done ---------- */
  async function finish(d, preview, scan = false) {
    // A scan answered from labelled sample data has no real batch to confirm, so it stays a preview.
    const r = scan ? (d.draftId ? await data.confirmScan(d.draftId, d.keep) : { ok: true, preview: true, data: {} }) : await data.importCommit();
    stage.replaceChildren(steps(3), h("div", { class: "stack" },
      h("div", { class: "done-mark" }, icon("check", 28)),
      h("h2", null, r.preview ? t("That is how it will look") : t("All done")),
      h("p", { class: "muted" }, r.preview ? t("Preview only: nothing was saved. When imports are connected, this is where your records land.") : t("Your records are in. Ask Munshi about them any time.")),
      h("div", { class: "row" }, h("button", { class: "btn btn-primary", type: "button", onclick: () => go("customers") }, t("See customers")), h("button", { class: "btn btn-secondary", type: "button", onclick: () => go("today") }, t("Back to Today")))));
  }
}

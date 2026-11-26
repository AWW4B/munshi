// Khata scan: photos of ledger pages read on the shop computer into a table the owner checks, corrects (by hand, or by saying what is wrong)
// and saves as a Records table. This file holds the whole scanner; the phone's full-screen sheet (mobile/khata.js) uses the same one.
// Server side: cloud/munshi_cloud/khataapi.py and the ocr/ package.
import { h, icon, go, toast, confirmDialog, emptyState, setBusy, fmtNumber } from "/common/lib.js";
import { t, getLang, speechLang } from "/common/i18n.js";
import { canListenAny, canRecord, listen, recordAudio } from "/common/voice.js";

const WRITERS = ["owner", "accountant", "salesman"];
const DESIGNERS = ["owner", "accountant"];
const MAX_BYTES = 15 * 1024 * 1024;
const LOW = 60;
const TYPES = [["text", "Text"], ["number", "Number"], ["amount", "Amount (Rs)"], ["date", "Date"]];
const KINDS = [["ignore", "Ignore"], ["name", "Name"], ["amount", "Amount"], ["date", "Date"], ["note", "Other text"]];
const KIND_COLUMN = { name: ["Name", "text"], amount: ["Amount", "amount"], date: ["Date", "date"], note: ["Note", "text"] };

export default async function khata(page, route, ctx) {
  const { pageHead } = await import("../ui.js");
  page.replaceChildren(pageHead({ title: t("Khata scan"), subtitle: t("Photograph or upload pages of your khata. Munshi reads them into a table you can check, correct and save.") }));
  if (!WRITERS.includes(ctx.me.role)) { page.append(emptyState({ icon: "lock", title: t("Only the owner, accountant or salesman can scan pages") })); return; }
  page.append(createScanner(ctx).el);
}

/** The scanner: a place to put photos, the pages and how far each has got, and the table of the page being checked. `compact` is the phone. */
export function createScanner(ctx, { compact = false } = {}) {
  const api = ctx.api;
  const s = { pages: [], ocr: { available: true, urdu: true, message: "" }, current: null, doc: null, original: null, image: "", history: [], proposal: null, saved: null, busyAi: false };
  const el = h("div", { class: `kh${compact ? " kh-compact" : ""}` });
  const drop = h("div", { class: "kh-drop" });
  const list = h("div", { class: "kh-pages", "aria-live": "polite" });
  const review = h("div", { class: "kh-review" });
  el.append(drop, list, review);
  let timer = null;

  const lang = () => getLang();
  const say = (m) => (m ? (lang() === "ur" ? m.ur || m.en : m.en) : "");

  // ------------------------------------------------------------------ putting photos in
  function paintDrop() {
    const gallery = h("input", { type: "file", class: "sr-only", accept: "image/*", multiple: true, id: `kh-file-${compact ? "m" : "d"}` });
    const camera = h("input", { type: "file", class: "sr-only", accept: "image/*", capture: "environment", id: "kh-camera" });
    for (const input of [gallery, camera]) input.addEventListener("change", () => { addFiles([...input.files]); input.value = ""; });
    const notice = !s.ocr.available && h("p", { class: "kh-note kh-warn", role: "status" }, icon("alert", 16), " ", s.ocr.message || t("The reader is not installed on this computer."), " ", t("You can still read pages with Munshi AI."));
    if (compact) {
      drop.replaceChildren(
        h("div", { class: "kh-actions" },
          h("button", { class: "btn btn-primary btn-lg", type: "button", onclick: () => camera.click() }, icon("camera", 22), t("Take a photo")),
          h("button", { class: "btn btn-secondary btn-lg", type: "button", onclick: () => gallery.click() }, icon("upload", 22), t("Choose from gallery"))),
        h("p", { class: "kh-note" }, t("Take one photo per page. Hold the phone steady and keep the whole page in view.")), notice, gallery, camera);
      return;
    }
    const zone = h("label", { class: "dropzone kh-zone", for: gallery.id, tabindex: 0 }, icon("scan", 28), h("b", null, t("Choose photos, or drop them here")),
      h("span", { class: "muted" }, t("Several pages at once. JPEG or PNG, up to 15 MB each. Pages are read one after another.")));
    zone.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); gallery.click(); } });
    for (const type of ["dragover", "dragenter"]) zone.addEventListener(type, (e) => { e.preventDefault(); zone.classList.add("over"); });
    for (const type of ["dragleave", "drop"]) zone.addEventListener(type, () => zone.classList.remove("over"));
    zone.addEventListener("drop", (e) => { e.preventDefault(); addFiles([...e.dataTransfer.files]); });
    drop.replaceChildren(zone, gallery, notice);
  }

  /** Photos from a phone camera are big; shrink them before they travel (Wi-Fi or the relay). The shop computer shrinks them again to read. */
  async function prepare(file) {
    if (file.size < 1_500_000 || typeof createImageBitmap !== "function") return file;
    try {
      const bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
      const scale = Math.min(1, 2400 / Math.max(bitmap.width, bitmap.height));
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(bitmap.width * scale); canvas.height = Math.round(bitmap.height * scale);
      canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
      bitmap.close?.();
      const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.88));
      return blob && blob.size < file.size ? new File([blob], file.name.replace(/\.\w+$/, "") + ".jpg", { type: "image/jpeg" }) : file;
    } catch { return file; }
  }

  const local = []; // photos on their way up: shown at once, before the server knows them
  async function addFiles(files) {
    const images = files.filter((f) => /^image\//.test(f.type) || /\.(jpe?g|png|webp|bmp|tiff?)$/i.test(f.name));
    const skipped = files.length - images.length;
    if (skipped) toast(t("Only photos can be read here (JPEG or PNG)."), { tone: "error" });
    for (const file of images) {
      const entry = { key: Math.random().toString(36).slice(2), name: file.name || t("Photo"), status: "uploading", error: "" };
      if (/heic|heif/i.test(file.type + file.name)) { entry.status = "failed"; entry.error = t("This photo format (HEIC) cannot be read. Set the camera to JPEG or share the photo as JPEG."); }
      else if (file.size > MAX_BYTES) { entry.status = "failed"; entry.error = t("That photo is too large (the limit is 15 MB)."); }
      local.push(entry);
      entry.file = file;
    }
    paintList();
    for (const entry of local.filter((e) => e.status === "uploading")) {
      try {
        const upload = await prepare(entry.file);
        if (upload.size > MAX_BYTES) throw Object.assign(new Error(t("That photo is too large (the limit is 15 MB).")), { status: 413 });
        await api.upload("/api/khata/pages", upload, { field: "file", maxBytes: MAX_BYTES });
        local.splice(local.indexOf(entry), 1);
      } catch (error) { entry.status = "failed"; entry.error = error.message || t("This photo could not be uploaded."); }
      delete entry.file;
      await refresh();
    }
    paintList();
  }

  // ------------------------------------------------------------------ the pages
  async function refresh() {
    try {
      const data = await api.get("/api/khata/pages");
      s.pages = data.pages; s.ocr = data.ocr || s.ocr;
    } catch (error) { if (error.status === 401) return; }
    paintDrop(); paintList();
    const busy = s.pages.some((p) => p.status === "queued" || p.status === "reading") || local.some((e) => e.status === "uploading");
    clearTimeout(timer);
    if (busy && el.isConnected) timer = setTimeout(refresh, 1200);
  }

  function statusLine(p) {
    if (p.status === "queued") return p.ahead ? t("Waiting ({n} before it)", { n: p.ahead }) : t("Waiting");
    if (p.status === "reading") return t(p.stage || "Reading");
    if (p.status === "error") return p.error;
    const sum = p.summary;
    if (!sum) return "";
    if (sum.status === "table") return `${t("Table")} · ${t("{n} rows", { n: fmtNumber(sum.rows) })}${sum.confidence ? ` · ${Math.round(sum.confidence)}%` : ""}${p.source === "munshi-ai" ? ` · ${t("Munshi AI")}` : ""}`;
    return sum.status === "lines" ? t("Lines only: tell Munshi what each one is") : t("Could not be read");
  }

  function paintList() {
    const rows = [
      ...local.map((e) => h("div", { class: `kh-page ${e.status === "failed" ? "is-error" : ""}` },
        icon(e.status === "failed" ? "alert" : "upload", 18),
        h("div", { class: "kh-page-main" }, h("b", { dir: "auto" }, e.name), h("span", { class: "muted" }, e.status === "failed" ? e.error : t("Uploading…"))),
        e.status === "failed" && h("button", { class: "btn btn-quiet btn-sm btn-icon", type: "button", "aria-label": t("Remove"), onclick: () => { local.splice(local.indexOf(e), 1); paintList(); } }, icon("x", 16)))),
      ...s.pages.map((p) => {
        const open = p.status === "done";
        const body = [
          icon(p.status === "error" ? "alert" : p.status === "done" ? "check" : "hourglass", 18),
          h("div", { class: "kh-page-main" }, h("b", { dir: "auto" }, p.name), h("span", { class: p.status === "error" ? "kh-err" : "muted" }, statusLine(p)),
            (p.status === "reading" || p.status === "queued") && h("div", { class: "kh-bar", role: "progressbar", "aria-valuenow": p.progress, "aria-valuemin": 0, "aria-valuemax": 100 }, h("i", { style: `width:${Math.max(4, p.progress)}%` })))];
        const card = h(open ? "button" : "div", { class: `kh-page${s.current === p.id ? " is-current" : ""}${p.status === "error" ? " is-error" : ""}${open ? " is-openable" : ""}`, ...(open ? { type: "button", onclick: () => openPage(p.id) } : {}) }, body);
        return h("div", { class: "kh-page-wrap" }, card,
          h("button", { class: "btn btn-quiet btn-sm btn-icon", type: "button", "aria-label": t("Remove this page"), onclick: () => removePage(p.id) }, icon("trash", 16)));
      }),
    ];
    list.replaceChildren(...(rows.length ? rows : []));
    list.hidden = !rows.length;
  }

  async function removePage(id) {
    try { await api.post(`/api/khata/pages/${id}/delete`, {}); } catch { /* already gone */ }
    if (s.current === id) { s.current = null; s.doc = null; review.replaceChildren(); }
    await refresh();
  }

  async function openPage(id) {
    s.current = id; s.saved = null; s.proposal = null;
    paintList();
    review.replaceChildren(h("p", { class: "muted" }, t("Opening the page…")));
    try {
      const data = await api.get(`/api/khata/pages/${id}?image=1`);
      s.image = data.image || "";
      s.original = data.result;
      s.source = data.source;
      s.doc = fromResult(data.result);
      s.history = [];
      paintReview();
      review.scrollIntoView?.({ behavior: "smooth", block: "start" });
    } catch (error) {
      s.current = null;
      review.replaceChildren(h("p", { class: "kh-note kh-warn" }, icon("alert", 16), " ", error.message));
    }
  }

  // ------------------------------------------------------------------ the table being checked
  function fromResult(result) {
    const direction = result.direction === "rtl" ? "rtl" : "ltr";
    if (result.status !== "table") return { mode: "lines", direction, lines: (result.lines || []).map((l) => ({ ...l, parts: (l.parts || []).map((p) => ({ ...p, pick: l.struck ? "ignore" : p.kind })) })), columns: [], rows: [] };
    return { mode: "table", direction, columns: result.columns.map((c, i) => ({ name: c.name || "", type: c.type || "text", id: i })),
      rows: result.rows.map((r) => ({ excluded: !!r.excluded, reason: r.excluded_reason, cells: r.cells.map((c) => ({ text: c.text || "", confidence: c.confidence, box: c.box, struck: !!c.struck })) })) };
  }

  const snapshot = () => JSON.stringify({ columns: s.doc.columns, rows: s.doc.rows });
  function remember() { s.history.push(snapshot()); if (s.history.length > 40) s.history.shift(); }
  function undo() {
    const last = s.history.pop();
    if (!last) return;
    Object.assign(s.doc, JSON.parse(last));
    s.proposal = null;
    paintReview();
  }
  const blankRow = () => ({ excluded: false, reason: null, cells: s.doc.columns.map(() => ({ text: "", confidence: null, box: null, struck: false })) });

  function paintReview() {
    if (!s.doc) { review.replaceChildren(); return; }
    const result = s.original || {};
    const parts = [];
    if (result.reason && s.doc.mode !== "table") parts.push(h("p", { class: "kh-note kh-warn", role: "status" }, icon("info", 16), " ", say(result.reason)));
    for (const w of result.warnings || []) parts.push(h("p", { class: "kh-note", role: "status" }, icon("info", 16), " ", say(w)));
    if (result.notes?.top?.length) parts.push(h("p", { class: "kh-note" }, h("b", null, t("Heading on the page")), ": ", h("span", { dir: "auto" }, result.notes.top.join(" · "))));
    const weak = s.doc.mode !== "table" || (result.confidence || 0) < LOW || (result.warnings || []).some((w) => ["handwriting", "low_confidence", "blurry"].includes(w.code));
    const left = h("div", { class: "kh-left" }, ...parts, weak && aiOffer(), s.doc.mode === "table" ? editor() : linesBuilder());
    const right = s.image && h("details", { class: "kh-photo", open: !compact }, h("summary", null, t("The page as Munshi saw it")),
      h("div", { class: "kh-image" }, h("img", { src: s.image, alt: t("The photographed page"), draggable: false }), h("div", { class: "kh-box", hidden: true })));
    review.replaceChildren(h("div", { class: "kh-split" }, left, right || null));
    wireBox();
  }

  function aiOffer() {
    const button = h("button", { class: "btn btn-secondary", type: "button", onclick: () => readWithAi(button) }, icon("pulse", 18), t("Read with Munshi AI"));
    return h("div", { class: "kh-ai-offer" }, button, h("span", { class: "muted" }, t("For hard pages. The picture is sent to Munshi's server for this one reading and is not kept.")));
  }

  async function readWithAi(button) {
    if (s.doc.mode === "table" && s.history.length && !(await confirmDialog({ title: t("Read this page again with Munshi AI?"), message: t("Your changes on this page will be replaced by the new reading."), confirmLabel: t("Read again") }))) return;
    setBusy(button, true);
    try {
      const data = await api.post(`/api/khata/pages/${s.current}/cloud`, {});
      s.original = data.result; s.doc = fromResult(data.result); s.history = []; s.proposal = null; s.source = data.source;
      toast(t("Munshi AI read the page. Please check it."));
      await refresh();
    } catch (error) {
      toast(error.message || t("Munshi AI could not read this page."), { tone: "error", duration: 8000 });
    }
    setBusy(button, false);
    paintReview();
  }

  // ---------- when no table could be made: say what each line is
  function linesBuilder() {
    const doc = s.doc;
    const lines = doc.lines.length ? h("div", { class: "kh-lines" }, doc.lines.map((line) => h("div", { class: `kh-line${line.struck ? " is-struck" : ""}` },
      h("div", { class: "kh-line-text", dir: "auto" }, line.text, line.struck && h("span", { class: "kh-tag" }, t("crossed out"))),
      h("div", { class: "kh-line-parts" }, line.parts.map((p) => {
        const sel = h("select", { class: "select kh-pick", "aria-label": t("What is “{text}”?", { text: p.text }), onchange: () => { p.pick = sel.value; } },
          KINDS.map(([v, label]) => h("option", { value: v, ...(p.pick === v ? { selected: true } : {}) }, t(label))));
        return h("label", { class: "kh-part" }, h("span", { dir: "auto" }, p.text), sel);
      }))))) : h("p", { class: "muted" }, t("No writing could be read from this photo."));
    return h("div", { class: "kh-builder" },
      h("h3", null, t("Tell Munshi what each line is")),
      h("p", { class: "muted" }, doc.lines.length ? t("These lines were read from the page. Choose what each piece is, then make the table. Pieces marked Ignore are left out.") : t("You can type the table in by hand instead.")),
      lines,
      h("div", { class: "row" },
        doc.lines.length > 0 && h("button", { class: "btn btn-primary", type: "button", onclick: makeTable }, icon("table", 18), t("Make the table")),
        h("button", { class: "btn btn-secondary", type: "button", onclick: startEmpty }, icon("plus", 18), t("Start an empty table"))));
  }

  function makeTable() {
    const used = KINDS.map(([k]) => k).filter((k) => k !== "ignore" && s.doc.lines.some((l) => l.parts.some((p) => p.pick === k)));
    if (!used.length) { toast(t("Choose at least one piece to keep."), { tone: "error" }); return; }
    const columns = used.map((k, i) => ({ name: t(KIND_COLUMN[k][0]), type: KIND_COLUMN[k][1], id: i }));
    const rows = [];
    for (const line of s.doc.lines) {
      const cells = used.map((k) => ({ text: line.parts.filter((p) => p.pick === k).map((p) => p.text).join(" "), confidence: line.confidence, box: line.box, struck: false }));
      if (cells.some((c) => c.text)) rows.push({ excluded: false, reason: null, cells });
    }
    s.doc = { mode: "table", direction: s.doc.direction, columns, rows };
    s.history = [];
    paintReview();
  }

  function startEmpty() {
    s.doc = { mode: "table", direction: s.doc.direction, columns: [{ name: t("Name"), type: "text", id: 0 }, { name: t("Amount"), type: "amount", id: 1 }], rows: [] };
    s.doc.rows.push(blankRow());
    s.history = [];
    paintReview();
  }

  // ---------- the editable grid
  function editor() {
    const doc = s.doc;
    const grid = h("table", { class: "kh-grid", dir: doc.direction });
    const head = h("tr", null, h("th", { class: "kh-corner", scope: "col" }, "#"),
      doc.columns.map((c, ci) => {
        const name = h("input", { class: "kh-colname", value: c.name, dir: "auto", placeholder: t("Column {n}", { n: ci + 1 }), "aria-label": t("Column name"), onchange: () => { remember(); c.name = name.value.trim(); } });
        const type = h("select", { class: "kh-coltype", "aria-label": t("Column type"), onchange: () => { remember(); c.type = type.value; } }, TYPES.map(([v, label]) => h("option", { value: v, ...(c.type === v ? { selected: true } : {}) }, t(label))));
        const del = h("button", { class: "btn btn-quiet btn-sm btn-icon", type: "button", "aria-label": t("Delete this column"), onclick: () => { if (doc.columns.length < 2) return; remember(); doc.columns.splice(ci, 1); doc.rows.forEach((r) => r.cells.splice(ci, 1)); paintReview(); } }, icon("trash", 14));
        return h("th", { scope: "col" }, h("div", { class: "kh-colhead" }, name, h("div", { class: "kh-colrow" }, type, del)));
      }));
    const body = doc.rows.map((row, ri) => {
      const toggle = h("button", { class: "kh-incl", type: "button", "aria-pressed": !row.excluded, title: row.excluded ? t("Include this row") : t("Leave this row out"),
        onclick: () => { remember(); row.excluded = !row.excluded; row.reason = row.excluded ? "owner" : null; paintReview(); } }, row.excluded ? t("Include") : icon("eye", 14));
      return h("tr", { class: row.excluded ? "kh-excluded" : "", "data-row": ri },
        h("th", { class: "kh-num", scope: "row" }, h("span", null, fmtNumber(ri + 1)), toggle),
        row.cells.map((cell, ci) => {
          const input = h("input", { class: "kh-cell", value: cell.text, dir: "auto", "aria-label": `${t("Row")} ${ri + 1}, ${doc.columns[ci].name || t("Column {n}", { n: ci + 1 })}`,
            inputmode: doc.columns[ci].type === "amount" || doc.columns[ci].type === "number" ? "decimal" : "text" });
          const td = h("td", { class: `${cell.changed ? "kh-changed " : ""}${cell.struck ? "kh-struck " : ""}${cell.confidence != null && cell.confidence < LOW && !cell.edited ? "kh-low" : ""}`, title: cell.confidence != null && cell.confidence < LOW && !cell.edited ? t("Hard to read: please check") : null }, input);
          input.addEventListener("change", () => { remember(); cell.text = input.value; cell.edited = true; cell.changed = false; td.classList.remove("kh-low", "kh-changed"); });
          input.addEventListener("focus", () => showBox(cell.box));
          input.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); input.dispatchEvent(new Event("change")); const next = grid.querySelector(`tr[data-row="${ri + 1}"] td:nth-of-type(${ci + 1}) input`); (next || input).focus(); } });
          return td;
        }));
    });
    grid.append(h("thead", null, head), h("tbody", null, body));
    const included = doc.rows.filter((r) => !r.excluded).length;
    return h("div", { class: "kh-editor" },
      h("div", { class: "kh-toolbar" },
        h("button", { class: "btn btn-secondary btn-sm", type: "button", disabled: !s.history.length, onclick: undo }, icon("undo", 16), t("Undo")),
        h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: () => { remember(); doc.rows.push(blankRow()); paintReview(); } }, icon("plus", 16), t("Add row")),
        h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: () => { remember(); doc.columns.push({ name: "", type: "text", id: Date.now() }); doc.rows.forEach((r) => r.cells.push({ text: "", confidence: null, box: null, struck: false })); paintReview(); } }, icon("plus", 16), t("Add column")),
        h("span", { class: "muted kh-count" }, t("{n} of {m} rows will be saved", { n: fmtNumber(included), m: fmtNumber(doc.rows.length) }))),
      doc.rows.some((r) => r.excluded) && h("p", { class: "kh-note" }, icon("info", 16), " ", t("Greyed rows are crossed out on the page. They are not saved unless you press Include.")),
      h("div", { class: "kh-gridwrap" }, grid),
      doc.rows.length > 0 && h("div", { class: "kh-rowtools" }, h("button", { class: "link-btn", type: "button", onclick: () => removeEmptyOrLast() }, t("Delete the last row"))),
      aiBox(), savePanel());
  }

  function removeEmptyOrLast() {
    if (!s.doc.rows.length) return;
    remember(); s.doc.rows.pop(); paintReview();
  }

  // ---------- the picture beside the table: the box of the cell being edited
  let boxEl = null;
  function wireBox() { boxEl = review.querySelector(".kh-box"); }
  function showBox(box) {
    if (!boxEl) return;
    if (!box) { boxEl.hidden = true; return; }
    boxEl.hidden = false;
    Object.assign(boxEl.style, { left: `${box[0] * 100}%`, top: `${box[1] * 100}%`, width: `${(box[2] - box[0]) * 100}%`, height: `${(box[3] - box[1]) * 100}%` });
  }

  // ------------------------------------------------------------------ saying what is wrong
  function aiBox() {
    const input = h("input", { class: "input kh-say", type: "text", dir: "auto", maxlength: 500, autocomplete: "off", placeholder: t("Say what is wrong, for example: row 3 amount is 500"), "aria-label": t("What is wrong with the table?"),
      onkeydown: (e) => { if (e.key === "Enter") { e.preventDefault(); send(input.value); } } });
    const status = h("p", { class: "kh-note kh-say-status", role: "status", hidden: true });
    const mic = canListenAny() && h("button", { class: "btn btn-secondary btn-icon", type: "button", "aria-label": t("Tap to speak"), onclick: () => listenNow() }, icon("mic", 18));
    const go = h("button", { class: "btn btn-primary", type: "button", onclick: () => send(input.value) }, t("Fix it"));
    const proposals = h("div", { class: "kh-proposals" });
    let live = null;

    function listenNow() {
      if (live) { live.stop?.(); return; }
      mic.classList.add("is-live");
      const done = () => { live = null; mic.classList.remove("is-live"); };
      const fail = () => { done(); toast(t("Voice did not work. You can type instead."), { tone: "error" }); };
      if (canRecord()) {
        live = recordAudio({ onDone: async (blob) => {
          done(); status.hidden = false; status.textContent = t("Understanding…");
          try {
            const res = await api.upload("/api/khata/transcribe", new File([blob], "speech", { type: blob.type }), { field: "audio", maxBytes: 10 * 1024 * 1024 });
            input.value = res.text || ""; status.hidden = true;
            if (input.value) send(input.value);
          } catch (error) { status.textContent = error.message; }
        }, onError: fail });
      } else {
        live = listen({ lang: speechLang(), onInterim: (x) => { input.value = x; }, onResult: (x) => { input.value = x; send(x); }, onEnd: done, onError: fail });
      }
    }

    async function send(text) {
      text = (text || "").trim();
      if (!text || s.busyAi) return;
      s.busyAi = true; setBusy(go, true); status.hidden = true; proposals.replaceChildren();
      try {
        const data = await api.post("/api/khata/fix", { instruction: text, columns: s.doc.columns.map((c) => ({ name: c.name, type: c.type })),
          rows: s.doc.rows.map((r) => ({ excluded: r.excluded, cells: r.cells.map((c) => ({ text: c.text })) })) });
        if (data.question) { status.hidden = false; status.textContent = data.question; status.dir = "auto"; }
        else if (!data.edits.length) { status.hidden = false; status.textContent = t("Munshi did not find anything to change. Say which row and which value."); }
        else applyProposal(data, text);
      } catch (error) { status.hidden = false; status.textContent = error.message || t("Munshi AI could not help just now. You can fix the cells by hand."); status.dir = "auto"; }
      s.busyAi = false; setBusy(go, false);
    }

    function applyProposal(data, text) {
      remember();
      const before = s.history.length;
      for (const e of data.edits) {
        const row = s.doc.rows[e.row - 1];
        if (!row) continue;
        if (e.action === "set") { const cell = row.cells[e.column - 1]; cell.text = e.new; cell.changed = true; cell.edited = true; cell.struck = false; }
        else { row.excluded = e.action === "exclude"; row.reason = row.excluded ? "owner" : null; }
      }
      s.proposal = { edits: data.edits, depth: before };
      input.value = "";
      paintReview();
      const box = review.querySelector(".kh-proposals");
      const list = h("ul", { class: "kh-changes" }, data.edits.map((e) => h("li", null,
        e.action === "set" ? t("Row {r}, {c}: {old} → {new}", { r: e.row, c: s.doc.columns[e.column - 1]?.name || t("Column {n}", { n: e.column }), old: e.old || "—", new: e.new || "—" })
          : (e.action === "exclude" ? t("Row {r} left out", { r: e.row }) : t("Row {r} included", { r: e.row })))));
      box.replaceChildren(h("p", { class: "kh-note kh-ok" }, icon("check", 16), " ", data.note || t("Munshi changed the highlighted cells.")), list,
        h("div", { class: "row" },
          h("button", { class: "btn btn-primary btn-sm", type: "button", onclick: () => { for (const r of s.doc.rows) for (const c of r.cells) delete c.changed; s.proposal = null; paintReview(); } }, icon("check", 16), t("Keep the changes")),
          h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: undo }, icon("undo", 16), t("Undo the changes"))));
    }

    return h("div", { class: "kh-ai" }, h("h3", null, t("Something wrong? Tell Munshi")),
      h("div", { class: "kh-say-row" }, input, mic || null, go), status, proposals);
  }

  // ------------------------------------------------------------------ saving
  function savePanel() {
    if (s.saved) {
      return h("div", { class: "kh-save kh-saved" }, h("p", { class: "kh-note kh-ok" }, icon("check", 16), " ", t("Saved {n} rows to “{name}”.", { n: s.saved.saved, name: s.saved.table.label })),
        h("div", { class: "row" }, h("button", { class: "btn btn-primary", type: "button", onclick: () => { s.saved && go(`records/${s.saved.table.id}`); } }, icon("table", 18), t("Open the table")),
          h("button", { class: "btn btn-secondary", type: "button", onclick: () => removePage(s.current) }, t("Done with this page"))));
    }
    const canNew = DESIGNERS.includes(ctx.me.role);
    let target = canNew ? "new" : "existing";
    const title = h("input", { class: "input", type: "text", dir: "auto", maxlength: 80, value: `${t("Khata")} ${new Date().toISOString().slice(0, 10)}`, "aria-label": t("Name of the new table") });
    const holder = h("div", { class: "kh-target" });
    const message = h("p", { class: "kh-note kh-warn", role: "alert", hidden: true });
    let tables = null;

    const modeSeg = h("div", { class: "kh-seg", role: "radiogroup", "aria-label": t("Where to save") },
      canNew && h("button", { class: "chip", type: "button", role: "radio", "aria-pressed": target === "new", onclick: () => choose("new") }, t("A new table")),
      h("button", { class: "chip", type: "button", role: "radio", "aria-pressed": target === "existing", onclick: () => choose("existing") }, t("Add to a table I have")));

    async function choose(kind) {
      target = kind;
      modeSeg.querySelectorAll("button").forEach((b, i) => b.setAttribute("aria-pressed", String((canNew ? ["new", "existing"] : ["existing"])[i] === kind)));
      if (kind === "new") { holder.replaceChildren(h("label", { class: "kh-field" }, h("span", null, t("Table name")), title)); return; }
      holder.replaceChildren(h("p", { class: "muted" }, t("Loading your tables…")));
      try { tables = tables || (await api.get("/api/records")).tables; } catch (error) { holder.replaceChildren(h("p", { class: "kh-note kh-warn" }, error.message)); return; }
      if (!tables.length) { holder.replaceChildren(h("p", { class: "muted" }, t("You have no tables yet."))); return; }
      const pick = h("select", { class: "select", "aria-label": t("Table"), onchange: () => mapping(pick.value) }, tables.map((tb) => h("option", { value: tb.id }, tb.label)));
      const map = h("div", { class: "kh-map" });
      holder.replaceChildren(h("label", { class: "kh-field" }, h("span", null, t("Table")), pick), map);
      function mapping(id) {
        const tb = tables.find((x) => x.id === id);
        const selects = s.doc.columns.map((c, i) => {
          const sel = h("select", { class: "select", "aria-label": c.name || t("Column {n}", { n: i + 1 }) }, h("option", { value: "" }, t("Do not save")),
            tb.columns.map((tc) => h("option", { value: tc.id, ...(guess(c, i, tb) === tc.id ? { selected: true } : {}) }, tc.label)));
          return h("label", { class: "kh-field" }, h("span", { dir: "auto" }, c.name || t("Column {n}", { n: i + 1 })), sel);
        });
        map.replaceChildren(...selects);
        map._id = id;
      }
      function guess(c, i, tb) {
        const byName = tb.columns.find((tc) => tc.label.trim().toLowerCase() === (c.name || "").trim().toLowerCase());
        return (byName || tb.columns[i])?.id;
      }
      mapping(pick.value);
      holder._read = () => ({ table_id: pick.value, map: [...map.querySelectorAll("select")].map((x) => x.value) });
    }

    const save = h("button", { class: "btn btn-primary btn-lg", type: "button", onclick: async () => {
      message.hidden = true;
      const body = { columns: s.doc.columns.map((c) => ({ name: c.name, type: c.type })), rows: s.doc.rows.map((r) => ({ excluded: r.excluded, cells: r.cells.map((c) => ({ text: c.text })) })) };
      if (target === "new") body.title = title.value.trim(); else Object.assign(body, holder._read?.() || {});
      if (!s.doc.rows.some((r) => !r.excluded)) { message.hidden = false; message.textContent = t("There are no rows to save. Include at least one row."); return; }
      setBusy(save, true);
      try {
        s.saved = await api.post("/api/khata/save", body);
        toast(t("Saved."));
        paintReview();
      } catch (error) {
        message.hidden = false;
        const problems = error.data?.problems;
        message.textContent = error.message + (problems?.length ? " " + problems.slice(0, 3).map((p) => t("Row {r}, column {c}: {m}", { r: p.row, c: p.column, m: p.message })).join(" ") : "");
        if (problems?.length) markProblems(problems);
      }
      setBusy(save, false);
    } }, icon("check", 20), t("Save"));

    function markProblems(problems) {
      for (const p of problems) review.querySelector(`tr[data-row="${p.row - 1}"] td:nth-of-type(${p.column}) .kh-cell`)?.closest("td")?.classList.add("kh-bad");
    }
    choose(target);
    return h("div", { class: "kh-save" }, h("h3", null, t("Save the table")), !canNew && h("p", { class: "muted" }, t("Only the owner or accountant can make a new table. You can add to one that exists.")), modeSeg, holder, message,
      h("p", { class: "muted" }, t("Rows that are greyed out or empty are not saved.")), save);
  }

  // ------------------------------------------------------------------ start
  paintDrop();
  refresh().then(() => {
    const first = s.pages.find((p) => p.status === "done");
    if (first && !compact) { /* a page already read before the owner left: waiting in the list, one click to open */ }
  });
  return { el, refresh, addFiles, destroy: () => clearTimeout(timer) };
}

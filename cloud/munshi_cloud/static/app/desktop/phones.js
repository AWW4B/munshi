// Phones, inside Settings: pair a phone with a QR code, allow or deny it, pause or remove it. Talks to the shop server's /local API
// with the owner's own session (the server accepts it on this computer's own listener only).
import { h, icon, toast, openMenu, openDialog, field } from "/common/lib.js";
import { t } from "/common/i18n.js";
import { qrSvg } from "/common/qr.js";
import { actionButton } from "./ui.js";

const POLL_MS = 2500;

export function phonesSection(ctx) {
  const root = h("div", { class: "stack" });
  const token = () => ctx.api.token.get();
  async function local(path, method = "GET", body) {
    const response = await fetch(`/local${path}`, { method, headers: { Authorization: `Bearer ${token()}`, "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });
    const json = await response.json().catch(() => ({}));
    if (!response.ok) throw Object.assign(new Error(json.error || t("The shop server did not answer.")), { code: json.code, status: response.status });
    return json;
  }
  const fail = (e) => toast(e.message, { tone: "error" });

  let hub = null;          // /local/status
  let pairing = null;      // the code on screen
  let pending = [];
  let devices = [];
  let unavailable = null;  // why this section cannot work here

  const label = h("input", { class: "input", dir: "auto", maxlength: 60, placeholder: t("Name this phone, e.g. Ali's phone"), "aria-label": t("Phone name") });
  const pairBox = h("div");
  const waitBox = h("div", { class: "stack" });
  const listBox = h("div");
  const line = h("p", { class: "muted", role: "status" });
  const addBtn = h("button", { class: "btn btn-secondary", type: "button", onclick: () => newCode() }, icon("plus", 16), t("Add a phone"));
  const addRow = h("div", { class: "row" }, label, addBtn);
  root.append(line, addRow, pairBox, waitBox, listBox);

  const when = (seconds) => {
    if (!seconds) return t("never");
    const s = Math.max(0, Date.now() / 1000 - seconds);
    if (s < 60) return t("just now");
    if (s < 3600) return t("{n} min ago", { n: Math.round(s / 60) });
    if (s < 86400) return t("{n} h ago", { n: Math.round(s / 3600) });
    return new Date(seconds * 1000).toLocaleDateString();
  };

  /* ---------- Add a phone ---------- */
  async function newCode() {
    try { pairing = await local("/pairing", "POST", { label: label.value.trim() }); } catch (e) { fail(e); return; }
    pairing.qrSvg = await qrSvg(pairing.qr).catch(() => null);
    paintPairing();
  }

  function paintPairing() {
    if (!pairing) { pairBox.replaceChildren(); return; }
    const addresses = pairing.addresses.map((a) => `${a}:${pairing.port}`).join("  /  ") || t("No Wi-Fi address found");
    const expires = h("p", { class: "hint", role: "status" });
    const tick = () => {
      if (!expires.isConnected) { clearInterval(timer); return; }
      const left = Math.round(pairing.expires_at - Date.now() / 1000);
      expires.textContent = left > 0 ? t("This code works for {time} more, once.", { time: `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}` }) : t("This code has expired. Press New code.");
      pairBox.classList.toggle("is-expired", left <= 0);
    };
    const timer = setInterval(tick, 1000);
    pairBox.replaceChildren(h("div", { class: "pair" },
      h("div", { class: "qr-box" }, pairing.qrSvg),
      h("div", { class: "stack" },
        h("p", null, t("On the phone, open Munshi and scan this code. Or type the address and code below.")),
        h("dl", { class: "facts" },
          h("dt", null, t("Address")), h("dd", { dir: "ltr" }, addresses),
          h("dt", null, t("Pairing code")), h("dd", { dir: "ltr" }, h("b", { class: "num" }, `${pairing.code.slice(0, 4)}-${pairing.code.slice(4)}`)),
          h("dt", null, t("Check code")), h("dd", { dir: "ltr" }, h("b", { class: "num" }, pairing.check_code)),
        ),
        h("p", { class: "hint" }, t("The phone shows the same check code. If it does not match, stop and press Cancel.")),
        expires,
        h("div", { class: "row" },
          h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: newCode }, t("New code")),
          h("button", { class: "btn btn-quiet btn-sm", type: "button", onclick: () => { pairing = null; paintPairing(); } }, t("Cancel"))))));
    tick();
  }

  /* ---------- A phone waiting to be allowed ---------- */
  async function decide(phone, approve) {
    try {
      await local(`/pairing/${phone.pairing_id}/decision`, "POST", { approve });
      toast(approve ? t("Phone allowed. It connects in a few seconds.") : t("That phone was not allowed."));
      if (approve) { pairing = null; paintPairing(); label.value = ""; }
      await refresh();
      window.dispatchEvent(new CustomEvent("munshi:phones"));
    } catch (e) { fail(e); }
  }

  function paintWaiting() {
    waitBox.replaceChildren(...pending.map((p) => h("div", { class: "note tone-alert wait" }, icon("phone", 18),
      h("div", { class: "grow stack" },
        h("p", null, h("b", { dir: "auto" }, p.label || t("Phone")), ` (${p.platform || t("Phone")}) ${t("wants to connect.")}`),
        h("p", null, t("Check that the phone shows these three words:"), " ", h("b", { dir: "auto" }, p.verification_words))),
      h("div", { class: "row" },
        actionButton(t("Allow"), "check", () => decide(p, true), { variant: "primary", small: true }),
        actionButton(t("Deny"), "x", () => decide(p, false), { variant: "secondary", small: true })))));
  }

  /* ---------- The list ---------- */
  const STATUS = { active: "Active", pending: "Waiting for you", suspended: "Paused", revoked: "Removed" };

  function connection(d) {
    if (d.status !== "active") return t("No access");
    if (d.connected) return t("Online, live updates");
    if (d.online) return t("Online, seen {when}", { when: when(d.last_seen_at) });
    return d.last_seen_at ? t("Offline, seen {when}", { when: when(d.last_seen_at) }) : t("Not connected yet");
  }

  async function act(d, action, body = {}) {
    try { await local(`/devices/${d.id}/${action}`, "POST", body); await refresh(); } catch (e) { fail(e); }
  }

  function rename(d) {
    const input = h("input", { class: "input", dir: "auto", maxlength: 60, value: d.label || "", "aria-label": t("Phone name") });
    const dlg = openDialog({ title: t("Rename this phone"), body: field({ label: t("Name"), control: input }),
      actions: [h("button", { class: "btn btn-secondary", type: "button", onclick: () => dlg.close() }, t("Cancel")),
        actionButton(t("Save"), null, async () => { if (!input.value.trim()) { toast(t("Enter a name."), { tone: "error" }); return; } await act(d, "rename", { label: input.value.trim() }); dlg.close(); }, { variant: "primary" })] });
    setTimeout(() => input.focus(), 30);
  }

  function remove(d) {
    const dlg = openDialog({ title: t("Remove this phone?"), subtitle: t("It stops working at once. To use it again you must connect it again."),
      actions: [h("button", { class: "btn btn-secondary", type: "button", onclick: () => dlg.close() }, t("Keep it")),
        actionButton(t("Remove"), "trash", async () => { await act(d, "revoke"); dlg.close(); }, { variant: "danger" })] });
  }

  function paintList() {
    const rows = devices.filter((d) => d.kind === "mobile" && (d.status !== "revoked" || Date.now() / 1000 - (d.revoked_at || 0) < 7 * 86400));
    listBox.replaceChildren(rows.length ? h("ul", { class: "list" }, rows.map((d) => {
      const more = h("button", { class: "btn btn-quiet btn-icon btn-sm", type: "button", "aria-haspopup": "menu", "aria-label": t("Actions for {name}", { name: d.label || t("Phone") }), disabled: d.status === "revoked",
        onclick: () => openMenu(more, [
          { label: t("Rename"), icon: "edit", onClick: () => rename(d) },
          d.status === "suspended" && { label: t("Resume"), icon: "check", onClick: () => act(d, "resume") },
          d.status === "active" && { label: t("Pause"), icon: "pause", onClick: () => act(d, "suspend") },
          { label: t("Remove"), icon: "trash", danger: true, onClick: () => remove(d) },
        ].filter(Boolean), { align: "end" }) }, icon("more", 18));
      return h("li", null,
        h("div", { class: "grow" }, h("div", { class: "list-title", dir: "auto" }, d.label || t("Phone")), h("div", { class: "list-sub" }, `${d.platform || t("Phone")} · ${connection(d)} · ${t("added {when}", { when: when(d.approved_at || d.created_at) })}`)),
        h("span", { class: "tag" }, t(STATUS[d.status] || d.status)), more);
    })) : h("p", { class: "muted" }, t("No phones yet.")));
  }

  /* ---------- Poll ---------- */
  async function refresh() {
    try {
      hub = await local("/status");
      if (hub.setup_done) [{ items: pending }, { items: devices }] = await Promise.all([local("/pairing/pending"), local("/devices")]);
      unavailable = null;
    } catch (e) {
      unavailable = e.status === 404 || e.status === 401 ? t("Phones are managed on the shop computer, in the Munshi desktop app.") : e.message;
    }
    paint();
  }

  function paint() {
    addRow.hidden = Boolean(unavailable) || !hub?.setup_done || !hub?.lan.listening || Boolean(pairing);
    if (unavailable) line.textContent = unavailable;
    else if (!hub) line.textContent = t("Checking the shop server…");
    else if (!hub.setup_done) line.textContent = t("Finish setting up the shop first.");
    else line.textContent = hub.lan.listening ? t("Phones on this Wi-Fi connect to {address}.", { address: hub.lan.addresses.join(" / ") || t("this computer") }) : t("Phones cannot connect right now: {why}", { why: hub.lan.error || "" });
    paintWaiting();
    paintList();
  }

  const timer = setInterval(() => { if (!root.isConnected) clearInterval(timer); else refresh(); }, POLL_MS);
  refresh();
  return root;
}

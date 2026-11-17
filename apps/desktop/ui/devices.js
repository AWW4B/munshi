// Phones: pair new phones with a QR code, approve them, and pause or remove them. Talks to the shop server's /local API only.
import { h, hubStatus, hubCall, toast, ago } from "./common.js";

const $ = (id) => document.getElementById(id);
let info = null;
let pairing = null;        // the code on screen
let deciding = null;       // the phone waiting for approval
let timer = null;

async function server() {
  const status = await hubStatus();
  if (!status.running) {
    info = null;
    $("server-line").textContent = status.starting ? "The shop server is starting…" : `The shop server is not running. ${status.error || ""}`;
    $("add").disabled = true;
    return null;
  }
  info = status.info;
  const hub = await hubCall(info, "/local/status");
  $("add").disabled = !hub.setup_done || !hub.lan.listening;
  $("server-line").textContent = !hub.setup_done ? "Set up the shop on Munshi's home page first."
    : hub.lan.listening ? `${hub.business}: phones on this Wi-Fi connect to ${hub.lan.addresses.join(" or ") || "this computer"}.`
    : `Phones cannot connect right now: ${hub.lan.error}`;
  return hub;
}

// ------------------------------------------------------------------ QR code (drawn as SVG elements, no markup strings)
function drawQr(text) {
  const qr = window.qrcode(0, "M");
  qr.addData(text);
  qr.make();
  const n = qr.getModuleCount();
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", `-4 -4 ${n + 8} ${n + 8}`);
  svg.setAttribute("shape-rendering", "crispEdges");
  svg.setAttribute("class", "qr");
  const bg = document.createElementNS(ns, "rect");
  Object.entries({ x: -4, y: -4, width: n + 8, height: n + 8, fill: "#fff" }).forEach(([k, v]) => bg.setAttribute(k, v));
  svg.append(bg);
  let d = "";
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) if (qr.isDark(r, c)) d += `M${c} ${r}h1v1h-1z`;
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", d);
  path.setAttribute("fill", "#000");
  svg.append(path);
  $("qr").replaceChildren(svg);
}

async function newCode() {
  if (!info) return;
  try {
    pairing = await hubCall(info, "/local/pairing", "POST", { label: $("label").value.trim() });
  } catch (e) { toast(e.message, true); return; }
  drawQr(pairing.qr);
  $("m-address").textContent = pairing.addresses.map((a) => `${a}:${pairing.port}`).join("  or  ") || "(no Wi-Fi address found)";
  $("m-code").textContent = pairing.code.slice(0, 4) + "-" + pairing.code.slice(4);
  $("m-check").textContent = pairing.check_code;
  $("pairing").hidden = false;
  $("waiting").hidden = true;
  deciding = null;
  tick();
}

function tick() {
  if (!pairing) return;
  const left = Math.round(pairing.expires_at - Date.now() / 1000);
  $("expires").textContent = left > 0 ? `This code works for ${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")} more, once.` : "This code has expired. Press New code.";
  $("qr").classList.toggle("expired", left <= 0);
}

async function checkWaiting() {
  if (!info || $("pairing").hidden) return;
  const { items } = await hubCall(info, "/local/pairing/pending");
  const phone = items[0];
  if (!phone) { $("waiting").hidden = true; deciding = null; return; }
  deciding = phone;
  $("w-phone").textContent = `${phone.label || "Phone"} (${phone.platform || "phone"})`;
  $("w-words").textContent = phone.verification_words;
  $("waiting").hidden = false;
}

async function decide(approve) {
  if (!deciding) return;
  try {
    await hubCall(info, `/local/pairing/${deciding.pairing_id}/decision`, "POST", { approve });
    toast(approve ? "Phone allowed. It connects in a few seconds." : "That phone was not allowed.");
    $("waiting").hidden = true;
    deciding = null;
    if (approve) { $("pairing").hidden = true; pairing = null; $("label").value = ""; }
    await list();
  } catch (e) { toast(e.message, true); }
}

// ------------------------------------------------------------------ the list
const STATUS = { active: "Active", pending: "Waiting for you", suspended: "Paused", revoked: "Removed" };

function connection(d) {
  if (d.kind === "desktop") return h("span", { class: "tag tag-ok" }, "This computer");
  if (d.status !== "active") return h("span", { class: "tag" }, "No access");
  if (d.connected) return h("span", { class: "tag tag-ok" }, "Online, live updates");
  if (d.online) return h("span", { class: "tag tag-ok" }, `Online, seen ${ago(d.last_seen_at)}`);
  return h("span", { class: "tag" }, d.last_seen_at ? `Offline, seen ${ago(d.last_seen_at)}` : "Not connected yet");
}

async function act(d, action) {
  let body = {};
  if (action === "rename") {
    const label = prompt("New name for this phone", d.label || "");
    if (!label) return;
    body = { label };
  }
  if (action === "revoke" && !confirm(`Remove "${d.label}"? It stops working at once. To use it again you must connect it again.`)) return;
  try {
    await hubCall(info, `/local/devices/${d.id}/${action}`, "POST", body);
    await list();
  } catch (e) { toast(e.message, true); }
}

async function list() {
  if (!info) return;
  let data;
  try { data = await hubCall(info, "/local/devices"); } catch (e) { if (e.code !== "not_set_up") toast(e.message, true); return; }
  const rows = data.items.filter((d) => d.status !== "revoked" || Date.now() / 1000 - (d.revoked_at || 0) < 7 * 86400);
  $("list").replaceChildren(...(rows.length ? rows.map((d) => h("tr", null,
    h("td", null, d.label || "Phone"),
    h("td", null, d.kind === "desktop" ? "Computer" : (d.platform || "Phone")),
    h("td", null, STATUS[d.status] || d.status),
    h("td", null, connection(d)),
    h("td", null, ago(d.approved_at || d.created_at)),
    h("td", { class: "actions" }, d.kind === "mobile" && d.status !== "revoked" ? [
      h("button", { type: "button", onclick: () => act(d, "rename") }, "Rename"),
      d.status === "suspended" ? h("button", { type: "button", onclick: () => act(d, "resume") }, "Resume") : d.status === "active" ? h("button", { type: "button", onclick: () => act(d, "suspend") }, "Pause") : null,
      h("button", { type: "button", class: "danger", onclick: () => act(d, "revoke") }, "Remove"),
    ] : null),
  )) : [h("tr", null, h("td", { colspan: 6, class: "hint" }, "No phones yet."))]));
}

$("add").addEventListener("click", newCode);
$("new-code").addEventListener("click", newCode);
$("cancel").addEventListener("click", () => { $("pairing").hidden = true; pairing = null; });
$("allow").addEventListener("click", () => decide(true));
$("deny").addEventListener("click", () => decide(false));

async function refresh() {
  try { await server(); await list(); await checkWaiting(); } catch (e) { $("server-line").textContent = e.message; }
}
refresh();
setInterval(refresh, 2500);
timer = setInterval(tick, 1000);

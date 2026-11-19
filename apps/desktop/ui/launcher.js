// Munshi Desktop's home page: the shop server's state, first-time setup, and the way into the shop app, phones and shop data.
import { invoke, hubStatus, hubCall, toast } from "./common.js";

const $ = (id) => document.getElementById(id);
const say = (el, text, cls = "") => { el.textContent = text; el.className = cls; };
let settings = null;
let lastInfo = null;

async function loadSettings() {
  settings = await invoke("get_settings");
  $("cloud").value = settings.cloud_url;
  $("python").value = settings.python;
  $("agent").value = settings.agent_path;
  for (const radio of document.querySelectorAll('input[name="mode"]')) radio.checked = radio.value === settings.effective_mode;
  showRemoteFields();
  $("server").hidden = settings.effective_mode !== "server";
  $("remote").hidden = settings.effective_mode !== "remote";
  $("remote-url").textContent = settings.cloud_url;
  if (settings.effective_mode === "remote") $("state").textContent = "Connected to a Munshi service elsewhere.";
  if (settings.effective_mode === "server" && !settings.python && !settings.agent_path) $("settings").open = true;
}

function showRemoteFields() {
  const mode = document.querySelector('input[name="mode"]:checked')?.value || "server";
  $("remote-fields").hidden = mode !== "remote";
}

async function refreshServer() {
  if (settings?.effective_mode !== "server") return;
  const status = await hubStatus();
  const dot = $("dot");
  $("server-actions").hidden = status.running || status.starting;
  if (status.starting || (!status.running && !status.error && status.wanted)) {
    dot.className = "dot dot-wait";
    $("server-title").textContent = "Starting the shop server…";
    $("server-detail").textContent = "This takes a few seconds.";
    return;
  }
  if (!status.running) {
    dot.className = "dot dot-bad";
    $("server-title").textContent = "The shop server is not running";
    $("server-detail").textContent = (status.error || "It was stopped.") + (status.log ? ` Details: ${status.log}` : "");
    $("setup").hidden = $("ready").hidden = true;
    $("state").textContent = "Munshi needs its shop server to work.";
    return;
  }
  lastInfo = status.info;
  let hub;
  try { hub = await hubCall(status.info, "/local/status"); } catch (e) { $("server-detail").textContent = e.message; return; }
  dot.className = hub.lan.listening ? "dot dot-ok" : "dot dot-wait";
  $("server-title").textContent = "The shop server is running";
  $("server-detail").textContent = hub.lan.listening
    ? `Phones on this Wi-Fi can connect (${hub.lan.addresses.join(", ") || "no Wi-Fi address found"}, port ${hub.lan.port}).` + (status.restarts ? ` Restarted ${status.restarts} time(s) after a problem.` : "")
    : `Phones cannot connect: ${hub.lan.error || "the Wi-Fi listener is off."}`;
  const key = hub.records?.recovery_key;
  $("recovery").hidden = !key || !hub.setup_done;
  if (key) $("recovery-key").textContent = key;
  $("setup").hidden = hub.setup_done;
  $("ready").hidden = !hub.setup_done;
  $("state").textContent = hub.setup_done ? "Your shop is ready." : "Welcome. Set up your shop to begin.";
  if (hub.setup_done) {
    $("business-name").textContent = hub.business;
    const p = hub.phones || { active: 0, pending: 0, connected: 0 };
    $("phones-line").textContent = p.active ? `${p.active} phone(s) connected to this shop, ${p.connected} online now.` : "No phones yet. Use Phones to connect one.";
  }
}

$("setup").addEventListener("submit", async (event) => {
  event.preventDefault();
  const msg = $("setup-message");
  if ($("password").value !== $("password2").value) return say(msg, "The two passwords are different.", "error");
  if (!lastInfo) return say(msg, "The shop server is not running yet.", "error");
  $("setup-go").disabled = true;
  try {
    await hubCall(lastInfo, "/local/setup", "POST", { business: $("business").value, username: $("owner").value, password: $("password").value });
    $("password").value = $("password2").value = "";
    say(msg, "Done. Open Munshi and log in with this username and password.", "ok");
    await refreshServer();
  } catch (e) { say(msg, e.message, "error"); } finally { $("setup-go").disabled = false; }
});

async function guarded(action) { try { await action(); } catch (e) { toast(String(e.message || e), true); } }
$("open").addEventListener("click", () => guarded(() => invoke("open_shop", { page: null })));
$("signup-hub")?.addEventListener("click", () => guarded(() => invoke("open_shop", { page: "signup" })));
$("open-remote").addEventListener("click", () => guarded(() => invoke("open_shop", { page: null })));
$("signup-remote-toggle")?.addEventListener("click", () => {
  const form = $("remote-signup-form");
  form.hidden = !form.hidden;
  if (!form.hidden) $("r-shop").focus();
});
$("r-signup-cancel")?.addEventListener("click", () => {
  $("remote-signup-form").hidden = true;
});
$("remote-signup-form")?.addEventListener("submit", async (event) => {
  event.preventDefault();
  const msg = $("r-signup-message");
  if ($("r-pass").value !== $("r-pass2").value) return say(msg, "The two passwords are different.", "error");
  const url = settings?.cloud_url || $("cloud").value || "";
  if (!url) return say(msg, "Cloud service address is not configured.", "error");
  $("r-signup-go").disabled = true;
  say(msg, "Registering account...", "");
  try {
    const res = await fetch(`${url.replace(/\/+$/, "")}/api/auth/signup`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        shop_name: $("r-shop").value.trim(),
        phone: $("r-phone").value.trim() || undefined,
        username: $("r-user").value.trim(),
        password: $("r-pass").value,
      }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.error || `Registration failed (${res.status})`);
    }
    say(msg, "Account registered! Opening Munshi...", "ok");
    setTimeout(() => invoke("open_shop", { page: null }), 1000);
  } catch (e) {
    say(msg, e.message, "error");
  } finally {
    $("r-signup-go").disabled = false;
  }
});
$("phones").addEventListener("click", () => guarded(() => invoke("open_devices")));
$("data").addEventListener("click", () => guarded(() => invoke("open_shop", { page: "records" })));
$("recovery-done").addEventListener("click", () => guarded(async () => {
  if (!confirm("Have you written the recovery key on paper? It will not be shown again.")) return;
  await hubCall(lastInfo, "/local/recovery/seen", "POST", {});
  await refreshServer();
}));
$("data-remote").addEventListener("click", () => guarded(() => invoke("open_shop_data")));
$("restart").addEventListener("click", () => guarded(async () => { $("server-title").textContent = "Starting the shop server…"; await invoke("restart_hub"); await refreshServer(); }));
for (const radio of document.querySelectorAll('input[name="mode"]')) radio.addEventListener("change", showRemoteFields);

$("save").addEventListener("click", async () => {
  const mode = document.querySelector('input[name="mode"]:checked')?.value || "server";
  try {
    await invoke("save_settings", { settings: { mode, cloud_url: $("cloud").value, python: $("python").value.trim(), agent_path: $("agent").value.trim() } });
    say($("message"), "Saved.", "ok");
    await loadSettings();
    if (mode === "server") { await invoke("restart_hub").catch((e) => say($("message"), String(e), "error")); } else { await invoke("stop_hub"); }
    await refreshServer();
  } catch (e) { say($("message"), String(e), "error"); }
});

(async () => {
  try {
    await loadSettings();
    await refreshServer();
  } catch (e) { say($("message"), String(e), "error"); }
  setInterval(() => refreshServer().catch(() => {}), 3000);
})();

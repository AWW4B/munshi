const { invoke } = window.__TAURI__.core;
const $ = (id) => document.getElementById(id);
const say = (text, cls = "") => { $("message").textContent = text; $("message").className = cls; };

async function load() {
  const settings = await invoke("get_settings");
  $("cloud").value = settings.cloud_url;
  $("python").value = settings.python;
  $("agent").value = settings.agent_path;
  if (settings.python || settings.agent_path) $("advanced").open = true;
  $("state").textContent = settings.cloud_url ? `Connected to ${settings.cloud_url}` : "Tell Munshi where your service is.";
  // Open the shop app straight away on start, once per run (the tray's Settings item comes back here without reopening it).
  if (settings.cloud_url && !sessionStorage.getItem("opened")) {
    sessionStorage.setItem("opened", "1");
    try { await invoke("open_cloud"); } catch (e) { say(String(e), "error"); }
  }
}

async function save() {
  try {
    await invoke("save_settings", { settings: { cloud_url: $("cloud").value, python: $("python").value.trim(), agent_path: $("agent").value.trim() } });
    say("Saved.", "ok");
    sessionStorage.setItem("opened", "1");
    await invoke("open_cloud");
  } catch (e) { say(String(e), "error"); }
}

$("save").addEventListener("click", save);
$("data").addEventListener("click", async () => {
  try {
    await invoke("save_settings", { settings: { cloud_url: $("cloud").value, python: $("python").value.trim(), agent_path: $("agent").value.trim() } });
    await invoke("open_shop_data");
  } catch (e) { say(String(e), "error"); }
});
load().catch((e) => say(String(e), "error"));

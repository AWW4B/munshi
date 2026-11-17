// First screen of the Android app: connect the phone to the shop computer, wait for the owner's approval, then open the shop.
// The pairing, the phone's key and every connection to the computer are handled natively (ShopLinkPlugin.java); this page only
// asks for them and explains what is happening.
const $ = (id) => document.getElementById(id);
const say = (text, cls = "") => { $("message").textContent = text; $("message").className = cls; };
const CLOUD_KEY = "munshi.cloud";
const native = window.Capacitor && window.Capacitor.isNativePlatform && window.Capacitor.isNativePlatform();
const ShopLink = native ? (window.Capacitor.registerPlugin ? window.Capacitor.registerPlugin("ShopLink") : window.Capacitor.Plugins.ShopLink) : null;
let polling = null;

function show(name) {
  for (const id of ["s-none", "s-pending", "s-paired", "s-offline"]) $(id).hidden = id !== `s-${name}`;
}

async function render(info, { autoOpen = false } = {}) {
  clearInterval(polling);
  polling = null;
  $("paired-more").hidden = info.state !== "paired";
  if (info.state === "pending") {
    show("pending");
    $("words").textContent = info.words;
    polling = setInterval(poll, 2000);
    return;
  }
  if (info.state === "paired") {
    show("paired");
    $("business").textContent = info.business || "your shop";
    $("paired-detail").textContent = info.current ? `Shop computer at ${info.current}` : "";
    $("identity").textContent = `This phone's key is kept in ${info.keyProtection === "strongbox" ? "the phone's security chip" : info.keyProtection === "tee" ? "the phone's secure hardware" : "the phone's protected storage"}.`;
    if (autoOpen) await openShop();
    return;
  }
  show("none");
}

async function poll() {
  try {
    const info = await ShopLink.poll();
    if (info.state === "paired") {
      say("This phone is now connected to the shop.", "ok");
      await render(info, { autoOpen: true });
    }
  } catch (e) {
    clearInterval(polling);
    say(e.message, "error");
    await render(await ShopLink.info());
  }
}

async function pair(payload) {
  say("Connecting…");
  try {
    const info = await ShopLink.pair({ payload });
    say("");
    await render(info);
  } catch (e) { say(e.message, "error"); }
}

async function openShop() {
  say("Finding the shop computer…");
  try {
    await ShopLink.open();
    say("");
  } catch (e) {
    if (e.message === "offline") { say(""); show("offline"); return; }
    say(e.message, "error");
    await render(await ShopLink.info());
  }
}

$("scan").addEventListener("click", async () => {
  say("");
  let text;
  try { ({ text } = await ShopLink.scan()); } catch (e) { if (e.message !== "cancelled") say(e.message, "error"); return; }
  let payload;
  try { payload = JSON.parse(text); } catch { payload = null; }
  if (!payload || payload.t !== "munshi-pair") return say("That is not a Munshi code. Scan the code shown on the shop computer, under Phones.", "error");
  await pair(payload);
});

$("manual-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const address = $("m-address").value.trim().replace(/^https?:\/\//, "").replace(/\/.*$/, "");
  if (!/^[0-9.]+:\d+$/.test(address)) return say("Type the address as it appears on the computer, like 192.168.1.5:47843.", "error");
  await pair({ a: [address], c: $("m-code").value.trim(), check: $("m-check").value.trim() });
});

$("cancel").addEventListener("click", async () => { await ShopLink.forget(); say(""); await render(await ShopLink.info()); });
$("open").addEventListener("click", openShop);
$("retry").addEventListener("click", openShop);
$("disconnect").addEventListener("click", async () => {
  if (!confirm("Disconnect this phone? To use it with the shop again, the owner must connect it again on the computer.")) return;
  await ShopLink.forget();
  say("This phone is no longer connected. Ask the owner to remove it on the computer too.");
  await render(await ShopLink.info());
});

// The earlier way: a Munshi service address (online service, or a service on the developer's PC).
function cleanOrigin(value) {
  let url;
  try { url = new URL(value.trim()); } catch { return null; }
  const ok = (url.protocol === "https:" || url.protocol === "http:") && url.hostname && !url.username && !url.password && !url.search && !url.hash && (url.pathname === "/" || url.pathname === "");
  return ok ? url.origin : null;
}
$("cloud").value = localStorage.getItem(CLOUD_KEY) || "";
$("open-cloud").addEventListener("click", () => {
  const origin = cleanOrigin($("cloud").value);
  if (!origin) return say("Enter an address like https://app.example.com (no extra parts).", "error");
  if (origin.startsWith("http:") && !/^http:\/\/(10\.0\.2\.2|localhost|127\.0\.0\.1)(:\d+)?$/.test(origin)) return say("Use https:// for any address outside your own PC.", "error");
  localStorage.setItem(CLOUD_KEY, origin);
  location.href = `${origin}/app/`;
});

(async () => {
  if (!ShopLink) { show("none"); $("scan").disabled = true; say("Open this page in the Munshi app on the phone."); return; }
  const info = await ShopLink.info();
  const offline = location.hash === "#offline";
  if (offline) history.replaceState(null, "", location.pathname);
  // Open the shop straight away once per app start; after Back, or when the computer dropped off, stay here.
  const first = !sessionStorage.getItem("opened");
  sessionStorage.setItem("opened", "1");
  if (offline && info.state === "paired") { await render(info); show("offline"); return; }
  await render(info, { autoOpen: first });
})();

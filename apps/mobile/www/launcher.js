// First screen of the Android app: connect the phone to the shop computer, wait for the owner's approval, then open the shop.
// The pairing, the phone's key and every connection to the computer are handled natively (ShopLinkPlugin.java); this page only
// asks for them and explains what is happening.
const $ = (id) => document.getElementById(id);
const say = (text, cls = "") => { $("message").textContent = text; $("message").className = cls; };
// Where Munshi lives is built into the app: nobody types it. It is also the only host the app may navigate to (capacitor.config*.json).
const CLOUD = "https://munshi-api-fast.duckdns.org";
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
    const found = await ShopLink.open();
    say(found.via === "internet" ? "Over the internet" : "On the shop Wi-Fi", "ok");
  } catch (e) {
    if (e.message === "offline" || e.message === "hub_offline") {
      say("");
      $("offline-title").textContent = e.message === "hub_offline" ? "Shop computer is off or offline." : "Cannot reach your shop computer.";
      show("offline");
      return;
    }
    say(e.message, "error");
    await render(await ShopLink.info());
  }
}

$("scan").addEventListener("click", async () => {
  say("");
  let text;
  try { ({ text } = await ShopLink.scan()); } catch (e) { if (e.message !== "cancelled") say(e.message, "error"); return; }
  // The quick-login code from the computer: an address on the built-in service, with the code after the '#'. Only that address is followed.
  if (text.startsWith(`${CLOUD}/app/#/q/`)) { location.href = text; return; }
  let payload;
  try { payload = JSON.parse(text); } catch { payload = null; }
  if (!payload || payload.t !== "munshi-pair") return say("That is not a Munshi code. Scan the code shown on the shop computer, under Phones.", "error");
  await pair(payload);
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

$("login").addEventListener("click", () => { location.href = `${CLOUD}/app/`; });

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

// First screen of the Android app: pair with the shop computer, find it, open it. The phone's key and every connection to the
// computer are handled natively (ShopLinkPlugin.java); this page asks for them and says what is happening.
const $ = (id) => document.getElementById(id);
const say = (text, cls = "") => { $("message").textContent = text; $("message").className = cls; };
const native = window.Capacitor && window.Capacitor.isNativePlatform && window.Capacitor.isNativePlatform();
const ShopLink = native ? (window.Capacitor.registerPlugin ? window.Capacitor.registerPlugin("ShopLink") : window.Capacitor.Plugins.ShopLink) : null;
let retry = null;

// What each failure means. Those that can fix themselves are tried again.
const PROBLEMS = {
  phone_offline: ["This phone is offline.", "Turn on Wi-Fi or mobile data. It connects again by itself."],
  offline: ["Offline: the shop computer cannot be reached.", "Check that this phone has internet or is on the shop Wi-Fi, and that the computer is on."],
  hub_offline: ["The shop computer is off or offline.", "Turn it on and open Universal POS System there. It needs internet when you are away from the shop."],
  relay_unavailable: ["Relay unavailable.", "The service that connects you from outside the shop is not answering. Check this phone's internet. On the shop Wi-Fi it works without it."],
  expired: ["Access has expired or is paused.", "The user this phone acts as was switched off. Ask the shop owner."],
};

function show(name) {
  for (const id of ["s-none", "s-paired", "s-offline"]) $(id).hidden = id !== `s-${name}`;
}

function render(info) {
  $("paired-more").hidden = info.state !== "paired";
  if (info.state !== "paired") return show("none");
  show("paired");
  $("business").textContent = info.business || "your shop";
  $("paired-detail").textContent = info.current ? `Last reached at ${info.current}` : "";
  $("identity").textContent = `This phone's key is kept in ${info.keyProtection === "strongbox" ? "the phone's security chip" : info.keyProtection === "tee" ? "the phone's secure hardware" : "the phone's protected storage"}.`;
}

async function openShop(again = false) {
  clearTimeout(retry);
  say(again ? "Reconnecting…" : "Connecting…");
  try {
    const found = await ShopLink.open();
    say(found.via === "internet" ? "Online, over the internet" : "Online, on the shop Wi-Fi", "ok");
  } catch (e) {
    say("");
    if (e.message === "revoked") {
      render(await ShopLink.info());
      return say("Revoked: this phone was removed from the shop. Pair it again on the computer.", "error");
    }
    const problem = PROBLEMS[e.message];
    if (!problem) { say(e.message, "error"); return render(await ShopLink.info()); }
    $("offline-title").textContent = problem[0];
    $("offline-hint").textContent = problem[1];
    $("paired-more").hidden = false;
    show("offline");
    if (e.message !== "expired") retry = setTimeout(() => openShop(true), 8000);
  }
}

async function pair(payload) {
  say("Connecting…");
  try {
    const info = await ShopLink.pair({ payload });
    say("This phone is now connected to the shop.", "ok");
    render(info);
    await openShop();
  } catch (e) { say(e.message, "error"); }
}

$("scan").addEventListener("click", async () => {
  say("");
  let text;
  try { ({ text } = await ShopLink.scan()); } catch (e) { if (e.message !== "cancelled") say(e.message, "error"); return; }
  let payload;
  try { payload = JSON.parse(text); } catch { payload = null; }
  if (!payload || !payload.h || !payload.f || !payload.c) return say("That is not a Universal POS code. Scan the one shown on the computer under Phones.", "error");
  await pair(payload);
});

$("typed").addEventListener("submit", (event) => {
  event.preventDefault();
  pair({ a: [$("address").value.trim()], c: $("code").value, check: $("check").value });
});

$("open").addEventListener("click", () => openShop());
$("retry").addEventListener("click", () => openShop(true));
$("disconnect").addEventListener("click", async () => {
  if (!confirm("Disconnect this phone? To use it with the shop again, it must be paired again on the computer.")) return;
  clearTimeout(retry);
  await ShopLink.forget();
  render(await ShopLink.info());
  say("This phone is no longer connected. Remove it on the computer too.");
});

(async () => {
  if (!ShopLink) { show("none"); $("scan").disabled = true; return say("Open this page in the Universal POS app on the phone."); }
  const info = await ShopLink.info();
  const lost = location.hash === "#offline";
  if (lost) history.replaceState(null, "", location.pathname);
  render(info);
  // Open the shop once per app start, and again whenever the connection was lost; after Back, stay here.
  const first = !sessionStorage.getItem("opened");
  sessionStorage.setItem("opened", "1");
  if (info.state === "paired" && (first || lost)) await openShop(lost);
})();

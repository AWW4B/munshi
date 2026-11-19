// Sign-in, shared by the shop app (desktop and phone) and the staff console, and styled once. Registration (a new shop account) is offered
// in the desktop app only: see /common/client.js. The phone and the staff console never offer it.
import { h, icon, brandMark, setBusy } from "/common/lib.js";
import { t, getLang, setLang } from "/common/i18n.js";
import { canRegister } from "/common/client.js";

const MIN_PASSWORD = 12;

export function renderLogin(root, { api, onSuccess, title, notice, console: isConsole = false, allowedRoles }) {
  const register = !isConsole && canRegister();
  const wantsSignup = () => location.hash === "#/signup" || location.hash === "#signup";
  let mode = register && wantsSignup() ? "signup" : "login";

  function setMode(m) {
    if (m === "signup" && !register) m = "login";
    mode = m;
    notice = null;
    if (m === "signup") {
      if (location.hash !== "#/signup" && location.hash !== "#signup") location.hash = "#/signup";
    } else if (m === "login") {
      if (location.hash === "#/signup" || location.hash === "#signup") {
        try { history.replaceState(null, "", location.pathname); } catch {}
      }
    }
    paint();
  }

  function paint() {
    root.replaceChildren(h("div", { class: "login" },
      h("div", { class: "brand login-brand" }, brandMark(), h("span", null, title ?? "Munshi")),
      h("main", { class: "login-main" }, mode === "login" ? loginForm() : signupForm()),
      h("footer", { class: "login-foot" },
        isConsole ? h("span") : h("p", { class: "faint" }, icon("lock", 14), t("Your records stay on your shop computer.")),
        h("button", { class: "link-btn", type: "button", onclick: () => setLang(getLang() === "ur" ? "en" : "ur") }, getLang() === "ur" ? "English" : "اردو"))));
    root.querySelector("input")?.focus();
  }

  function loginForm() {
    const error = h("p", { class: "field-error", role: "alert", hidden: !notice }, notice ?? "");
    const username = h("input", { class: "input", id: "u", name: "username", autocomplete: "username", required: true, maxlength: 64, autocapitalize: "none", spellcheck: false });
    const password = h("input", { class: "input", id: "p", name: "password", type: "password", autocomplete: "current-password", required: true, maxlength: 256 });
    const submit = h("button", { class: "btn btn-primary btn-lg", type: "submit" }, t("Log in"));
    const form = h("form", { class: "login-form", onsubmit: async (e) => {
      e.preventDefault();
      error.hidden = true;
      setBusy(submit, true);
      try {
        await api.login(username.value.trim(), password.value, allowedRoles ? { allowedRoles } : undefined);
        onSuccess();
      } catch (err) {
        error.textContent = err.status === 401 ? (isConsole ? t("Wrong username or password.") : t("That username or password is not right.")) : err.status === 423 ? t("Too many tries. Please wait 15 minutes and try again.") : err.message;
        error.hidden = false;
        password.value = "";
        password.focus();
      } finally { setBusy(submit, false); }
    } },
      h("div", { class: "field" }, h("label", { for: "u" }, t("Username")), username),
      h("div", { class: "field" }, h("label", { for: "p" }, t("Password")), password),
      error, submit);
    const extraLinks = !register ? [] : [
      h("div", { class: "login-new" },
        h("p", { class: "muted" }, t("New to Munshi?")),
        h("button", { class: "btn btn-secondary btn-lg", type: "button", onclick: () => setMode("signup") }, t("Create a new shop account")))
    ];
    return [
      isConsole ? h("div", null, h("h1", null, t("Log in"))) : h("div", null, h("h1", null, t("Welcome back")), h("p", { class: "muted" }, t("Log in to see your shop."))),
      form,
      ...extraLinks
    ];
  }

  function signupForm() {
    const error = h("p", { class: "field-error", role: "alert", hidden: true });
    const shop = h("input", { class: "input", id: "s-shop", required: true, maxlength: 100, autocomplete: "organization", dir: "auto" });
    const phone = h("input", { class: "input", id: "s-phone", type: "tel", maxlength: 20, autocomplete: "tel", dir: "ltr", placeholder: "0300 1234567" });
    const username = h("input", { class: "input", id: "s-user", required: true, minlength: 3, maxlength: 32, autocomplete: "username", autocapitalize: "none", spellcheck: false });
    const password = h("input", { class: "input", id: "s-pass", type: "password", required: true, minlength: MIN_PASSWORD, maxlength: 256, autocomplete: "new-password" });
    const submit = h("button", { class: "btn btn-primary btn-lg", type: "submit" }, t("Create account"));
    const form = h("form", { class: "login-form", onsubmit: async (e) => {
      e.preventDefault();
      error.hidden = true;
      setBusy(submit, true);
      try {
        const res = await api.post("/api/auth/signup", {
          shop_name: shop.value.trim(),
          username: username.value.trim(),
          password: password.value,
          phone: phone.value.trim() || undefined,
        });
        if (res?.token) {
          api.token.set(res.token);
          onSuccess();
        } else {
          await api.login(username.value.trim(), password.value);
          onSuccess();
        }
      } catch (err) {
        error.textContent = err.status === 409 ? t("That username is taken. Choose another.")
          : err.status === 429 ? t("Too many signup attempts. Please try again later.")
          : err.status === 404 ? t("New accounts are created on Munshi Cloud (https://munshi-api-fast.duckdns.org).")
          : err.message || t("Could not create account. Please check the details.");
        error.hidden = false;
      } finally { setBusy(submit, false); }
    } },
      h("div", { class: "field" }, h("label", { for: "s-shop" }, t("Shop name")), shop),
      h("div", { class: "field" }, h("label", { for: "s-phone" }, t("Phone number (for WhatsApp updates)")), phone),
      h("div", { class: "field" }, h("label", { for: "s-user" }, t("Choose a username")), username, h("p", { class: "hint" }, t("3 to 32 letters, numbers, dots or dashes."))),
      h("div", { class: "field" }, h("label", { for: "s-pass" }, t("Choose a password")), password, h("p", { class: "hint" }, t("At least {n} characters.", { n: MIN_PASSWORD }))),
      error, submit);
    return [
      h("div", null, h("h1", null, t("Create your account")), h("p", { class: "muted" }, t("Start managing your shop with Munshi."))),
      form,
      h("button", { class: "link-btn", type: "button", onclick: () => setMode("login") }, t("Back to log in"))
    ];
  }

  const linkCodeFromHash = () => (isConsole ? null : (location.hash.match(/^#\/q\/([A-Za-z0-9_-]{20,80})$/) || [])[1]);

  // A phone that scanned the QR code from a signed-in computer arrives here as /app/#/q/<code>: the code is traded for a session.
  async function redeemLink(code) {
    root.replaceChildren(h("div", { class: "login" }, h("main", { class: "login-main" }, h("p", { class: "muted", role: "status" }, t("Logging you in…")))));
    try { history.replaceState(null, "", location.pathname); } catch { /* the address bar is not essential */ }
    try {
      const res = await api.post("/api/auth/link/claim", { code });
      api.token.set(res.token);
      onSuccess();
    } catch (err) {
      notice = err.status === 401 ? t("This code has expired or was already used. Make a new one on your computer.") : err.message;
      paint();
    }
  }

  const relabel = () => paint();
  window.addEventListener("munshi:lang", relabel);
  const onHashChange = () => {
    if (linkCodeFromHash()) { redeemLink(linkCodeFromHash()); return; }       // a link pasted while this screen is already open
    const wantSignup = register && wantsSignup();
    if (wantSignup && mode !== "signup") { mode = "signup"; notice = null; paint(); }
    else if (!wantSignup && mode === "signup") { mode = "login"; paint(); }
  };
  window.addEventListener("hashchange", onHashChange);
  const done = onSuccess;
  onSuccess = () => {
    window.removeEventListener("munshi:lang", relabel);
    window.removeEventListener("hashchange", onHashChange);
    done();
  };
  if (linkCodeFromHash()) redeemLink(linkCodeFromHash()); else paint();
}

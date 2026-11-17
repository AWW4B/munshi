// Sign-in, shared by the shop app (mobile and desktop) and styled once. A team member with an invitation code joins from here too.
import { h, icon, brandMark, setBusy } from "/common/lib.js";
import { t, getLang, setLang } from "/common/i18n.js";

const MIN_PASSWORD = 12;

export function renderLogin(root, { api, onSuccess, title, notice }) {
  let mode = "login";

  function paint() {
    root.replaceChildren(h("div", { class: "login" },
      h("div", { class: "brand login-brand" }, brandMark(), h("span", null, title ?? "Munshi")),
      h("main", { class: "login-main" }, mode === "login" ? loginForm() : joinForm()),
      h("footer", { class: "login-foot" },
        h("p", { class: "faint" }, icon("lock", 14), t("Your records stay on your shop computer.")),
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
        await api.login(username.value.trim(), password.value);
        onSuccess();
      } catch (err) {
        error.textContent = err.status === 401 ? t("That username or password is not right.") : err.status === 423 ? t("Too many tries. Please wait 15 minutes and try again.") : err.message;
        error.hidden = false;
        password.value = "";
        password.focus();
      } finally { setBusy(submit, false); }
    } },
      h("div", { class: "field" }, h("label", { for: "u" }, t("Username")), username),
      h("div", { class: "field" }, h("label", { for: "p" }, t("Password")), password),
      error, submit);
    return [h("div", null, h("h1", null, t("Welcome back")), h("p", { class: "muted" }, t("Log in to see your shop."))), form,
      h("button", { class: "link-btn", type: "button", onclick: () => { mode = "join"; notice = null; paint(); } }, t("I have an invitation code"))];
  }

  function joinForm() {
    const error = h("p", { class: "field-error", role: "alert", hidden: true });
    const code = h("input", { class: "input", id: "j-code", required: true, maxlength: 32, autocomplete: "one-time-code", autocapitalize: "characters", spellcheck: false, dir: "ltr" });
    const name = h("input", { class: "input", id: "j-name", maxlength: 80, autocomplete: "name", dir: "auto" });
    const username = h("input", { class: "input", id: "j-user", required: true, minlength: 3, maxlength: 64, autocomplete: "username", autocapitalize: "none", spellcheck: false });
    const password = h("input", { class: "input", id: "j-pass", type: "password", required: true, minlength: MIN_PASSWORD, maxlength: 256, autocomplete: "new-password" });
    const submit = h("button", { class: "btn btn-primary btn-lg", type: "submit" }, t("Join the shop"));
    const form = h("form", { class: "login-form", onsubmit: async (e) => {
      e.preventDefault();
      error.hidden = true;
      setBusy(submit, true);
      try {
        await api.post("/api/team/join", { code: code.value.trim().toUpperCase(), name: name.value.trim(), username: username.value.trim(), password: password.value });
        await api.login(username.value.trim(), password.value);
        onSuccess();
      } catch (err) {
        error.textContent = err.status === 401 ? t("That code is not right, or it has expired. Ask the shop owner for a new one.")
          : err.status === 409 ? t("That username is taken. Choose another.") : err.status === 429 ? t("Too many tries. Wait a minute and try again.") : err.message;
        error.hidden = false;
      } finally { setBusy(submit, false); }
    } },
      h("div", { class: "field" }, h("label", { for: "j-code" }, t("Invitation code")), code, h("p", { class: "hint" }, t("The shop owner gives you this code. It works once."))),
      h("div", { class: "field" }, h("label", { for: "j-name" }, t("Your name")), name),
      h("div", { class: "field" }, h("label", { for: "j-user" }, t("Choose a username")), username),
      h("div", { class: "field" }, h("label", { for: "j-pass" }, t("Choose a password")), password, h("p", { class: "hint" }, t("At least {n} characters.", { n: MIN_PASSWORD }))),
      error, submit);
    return [h("div", null, h("h1", null, t("Join your shop")), h("p", { class: "muted" }, t("Use the code the shop owner gave you."))), form,
      h("button", { class: "link-btn", type: "button", onclick: () => { mode = "login"; paint(); } }, t("Back to log in"))];
  }

  const relabel = () => paint();
  window.addEventListener("munshi:lang", relabel);
  const done = onSuccess;
  onSuccess = () => { window.removeEventListener("munshi:lang", relabel); done(); };
  paint();
}

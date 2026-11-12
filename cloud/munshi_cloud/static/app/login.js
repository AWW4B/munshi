// Sign-in, shared by the shop app (mobile and desktop) and styled once.
import { h, icon, brandMark, setBusy } from "/common/lib.js";
import { t, getLang, setLang } from "/common/i18n.js";

export function renderLogin(root, { api, onSuccess, staffNotice = false, title }) {
  const error = h("p", { class: "field-error", role: "alert", hidden: true });
  const username = h("input", { class: "input", name: "username", autocomplete: "username", required: true, maxlength: 64, autocapitalize: "none", spellcheck: false });
  const password = h("input", { class: "input", name: "password", type: "password", autocomplete: "current-password", required: true, maxlength: 256 });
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
    h("div", { class: "field" }, h("label", { for: "u" }, t("Username")), Object.assign(username, { id: "u" })),
    h("div", { class: "field" }, h("label", { for: "p" }, t("Password")), Object.assign(password, { id: "p" })),
    error, submit);

  root.replaceChildren(h("div", { class: "login" },
    h("div", { class: "brand login-brand" }, brandMark(), h("span", null, title ?? "Munshi")),
    h("main", { class: "login-main" },
      h("div", null, h("h1", null, t("Welcome back")), h("p", { class: "muted" }, t("Log in to see your shop."))),
      form),
    h("footer", { class: "login-foot" },
      h("p", { class: "faint" }, icon("lock", 14), t("Your records stay on your shop computer.")),
      h("button", { class: "link-btn", type: "button", onclick: () => { setLang(getLang() === "ur" ? "en" : "ur"); location.reload(); } }, getLang() === "ur" ? "English" : "اردو"))));
  username.focus();
}

export function renderStaffNotice(root, { onLogout }) {
  root.replaceChildren(h("div", { class: "login" },
    h("div", { class: "brand login-brand" }, brandMark(), h("span", null, "Munshi")),
    h("main", { class: "login-main" },
      h("div", null, h("h1", null, t("This is the shop app")), h("p", { class: "muted" }, t("Munshi team accounts use the staff console."))),
      h("div", { class: "row" }, h("a", { class: "btn btn-primary btn-lg", href: "/admin/" }, t("Open staff console"), icon("arrow-right", 18)), h("button", { class: "btn btn-quiet btn-lg", type: "button", onclick: onLogout }, t("Log out"))))));
}

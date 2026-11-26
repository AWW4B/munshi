// The AI assistant is a paid feature that Munshi switches on per shop. This is the panel an owner sees until it is on.
//
//   const gate = await aiAccessGate(data, { onApproved: () => showTheAskPage() });
//   if (!gate.allowed) { page.replaceChildren(gate.element); return; }
//
// Status comes from data.aiAccess() (GET /api/ai-access) and is one of none | pending | approved | denied. The panel shows the request form
// (none), "waiting" with a Check again button (pending), or the decision with Ask again (denied). When a check finds the shop approved it
// calls onApproved, and also fires a bubbling "ai-access-approved" event from the panel, so the screen can carry on without a reload.
//
// It never locks an owner out because the status could not be read (offline, or this computer is not linked yet): the Munshi server refuses
// an unapproved shop on every call anyway, and the assistant says why. So only "none", "pending" and "denied" return allowed: false.
import { h, icon, setBusy, toast, ago } from "/common/lib.js";
import { t } from "/common/i18n.js";

const MAX_NOTE = 300;

export async function aiAccessGate(data, { onApproved } = {}) {
  let access;
  try { access = await data.aiAccess(); } catch { return { allowed: true }; }
  if (access.status === "approved" || access.linked === false) return { allowed: true, status: access.status };
  const element = h("section", { class: "empty ai-gate", "aria-live": "polite" });
  let status = access.status;
  const paint = (a) => {
    status = a.status;
    element.replaceChildren(...panel(a));
  };

  async function refresh(button) {
    setBusy(button, true);
    try {
      const next = await data.aiAccess();
      if (next.status === "approved") { onApproved?.(); element.dispatchEvent(new CustomEvent("ai-access-approved", { bubbles: true })); return; }
      paint(next);
      if (next.status === "pending") toast(t("Still waiting for approval."));
    } catch (e) { toast(e.message, { tone: "error" }); } finally { setBusy(button, false); }
  }

  function panel(a) {
    const title = h("h3", null, t("AI assistant needs approval"));
    const lead = h("p", null, t("The assistant is a paid feature. Ask Munshi to switch it on for your shop; the rest of the app keeps working."));
    if (a.status === "pending") {
      const check = h("button", { class: "btn btn-secondary", type: "button", onclick: () => refresh(check) }, icon("refresh", 16), t("Check again"));
      return [icon("hourglass", 28), title, lead,
        h("p", { class: "hint" }, t("Pending: your request was sent {when}. You will be able to use the assistant as soon as Munshi approves it.", { when: a.requested_at ? ago(a.requested_at) : "" })),
        a.note ? h("p", { class: "hint" }, t("Your note: {note}", { note: a.note })) : null, check];
    }
    const note = h("textarea", { class: "textarea", rows: 3, maxlength: MAX_NOTE, "aria-label": t("Note for Munshi (optional)"), placeholder: t("Note for Munshi (optional)") });
    const error = h("p", { class: "field-error", role: "alert", hidden: true });
    const send = h("button", { class: "btn btn-primary", type: "button", onclick: async () => {
      setBusy(send, true);
      error.hidden = true;
      try { paint(await data.requestAiAccess(note.value.trim())); } catch (e) { error.textContent = e.message; error.hidden = false; } finally { setBusy(send, false); }
    } }, a.status === "denied" ? t("Ask again") : t("Request AI access"));
    return [icon(a.status === "denied" ? "alert" : "lock", 28), title,
      a.status === "denied" ? h("p", null, t("Denied: Munshi did not approve AI access {when}.", { when: a.decided_at ? ago(a.decided_at) : "" })) : lead,
      a.status === "denied" && a.decision_note ? h("p", { class: "hint" }, t("Reply from Munshi: {note}", { note: a.decision_note })) : null,
      a.status === "none" && a.decision_note ? h("p", { class: "hint" }, t("AI access was turned off for this shop.")) : null,
      note, error, send];
  }

  paint(access);
  return { allowed: false, get status() { return status; }, element };
}

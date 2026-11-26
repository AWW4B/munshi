// New entry: say it or fill it in, then read it back and confirm. Nothing is saved without an explicit Confirm.
import { h, icon, openDialog, field, moneyInput, seg, tabs, toast, select } from "/common/lib.js";
import { toWesternDigits } from "/common/format.js";
import { money } from "/common/visual.js";
import { t, speechLang } from "/common/i18n.js";
import { canListen, canSpeak, listen, speak, stopSpeaking } from "/common/voice.js";
import { resultToast } from "/common/data.js";
import { actionButton } from "./ui.js";
import { pause, press, typeInto, buttonNamed } from "./screen.js";

const TYPES = [
  { id: "sale", label: "Sale" },
  { id: "purchase", label: "Purchase" },
  { id: "payment", label: "Payment received" },
  { id: "paid", label: "Payment made" },
  { id: "expense", label: "Expense" },
  { id: "stock", label: "Stock change" },
];

const KIND_TYPES = { sale: "sale", purchase: "purchase", payment_received: "payment", payment_made: "paid", expense: "expense" };

/** preset.autopilot: a draft the assistant already made. The form is filled and saved on screen, step by step, with that same draft. */
export function openEntry(ctx, preset = {}) {
  const { data } = ctx;
  let autopilot = preset.autopilot ?? null;
  let type = preset.autopilot ? (KIND_TYPES[preset.autopilot.kind_id] ?? "sale") : (preset.type ?? "sale");
  let mode = "say";
  const host = h("div", { class: "stack-lg" });
  const dlg = openDialog({ title: t("New sale, payment or expense"), subtitle: t("Nothing is saved until you press Save."), body: host, wide: true, onClose: () => stopSpeaking() });

  /* ---------- Step 1: say it, or fill it in ---------- */
  function compose() {
    const area = h("textarea", { class: "textarea", dir: "auto", rows: 3, maxlength: 600, placeholder: "Bilal Medical ko 20 carton Panadol udhaar par diye, 1,200 per carton", "aria-label": t("Say or type the entry") });
    let session = null;
    const mic = canListen && h("button", { class: "btn btn-secondary", type: "button", onclick: () => {
      if (session) { session.stop(); return; }
      mic.classList.add("is-live");
      session = listen({ lang: speechLang(), onInterim: (x) => { area.value = x; }, onResult: (x) => { area.value = x; }, onEnd: () => { session = null; mic.classList.remove("is-live"); }, onError: () => toast(t("Voice did not work. You can type instead."), { tone: "error" }) });
    } }, icon("mic", 18), t("Speak"));

    const sayPane = h("div", { class: "stack" }, field({ label: t("Say it the way you would to your munshi"), control: area }), mic && h("div", null, mic));

    const f = { type, party: preset.party ?? "", item: "", quantity: "", unit: "", price: "", amount: "", note: "", method: "Cash" };
    const customerList = h("datalist", { id: "entry-parties" });
    data.customers().then((r) => customerList.replaceChildren(...r.data.list.map((c) => h("option", { value: c.name })))).catch(() => {});
    const bind = (key, control) => { control.name = key; control.addEventListener("input", () => { f[key] = ["quantity", "price", "amount"].includes(key) ? toWesternDigits(control.value).replace(/[,\s]/g, "") : control.value; }); return control; };
    const text = (key, props) => bind(key, h("input", { class: "input", ...props, value: f[key] }));
    const num = (key, label) => { const m = moneyInput({ value: f[key], label }); m.input.type = "text"; m.input.inputMode = "decimal"; bind(key, m.input); return m.el; };
    const fillPane = h("div", { class: "stack" });
    const paintFill = () => {
      const isTrade = f.type === "sale" || f.type === "purchase";
      fillPane.replaceChildren(
        f.type !== "expense" && field({ label: f.type === "purchase" || f.type === "paid" ? t("Supplier") : t("Customer"), control: Object.assign(text("party", { list: "entry-parties", dir: "auto", autocomplete: "off" }), {}) }),
        f.type === "expense" && field({ label: t("What for"), control: text("note", { dir: "auto", placeholder: t("Rent, electricity, transport…") }) }),
        isTrade && h("div", { class: "field-row" }, field({ label: t("Item"), control: text("item", { dir: "auto" }) }), field({ label: t("Quantity"), control: bind("quantity", h("input", { class: "input num", type: "text", inputmode: "decimal", value: f.quantity })) }), field({ label: t("Unit"), control: text("unit", { placeholder: t("carton, box, strip…") }) })),
        isTrade ? field({ label: t("Price for each"), control: num("price", t("Price for each")) }) : field({ label: t("Amount"), control: num("amount", t("Amount")) }),
        (f.type === "payment" || f.type === "paid") && field({ label: t("How was it paid"), control: select({ options: ["Cash", "Bank transfer", "JazzCash", "Easypaisa"], value: f.method, onChange: (v) => { f.method = v; } }) }),
        customerList);
    };
    paintFill();

    const typeSeg = seg(TYPES.map((x) => ({ id: x.id, label: t(x.label) })), type, (id) => { type = f.type = id; paintFill(); });
    const modeTabs = tabs([{ id: "say", label: t("Say or type") }, { id: "fill", label: t("Fill in") }], mode, (id) => { mode = id; sayPane.hidden = id !== "say"; fillPane.hidden = id !== "fill"; });
    sayPane.hidden = mode !== "say";
    fillPane.hidden = mode !== "fill";

    host.replaceChildren(
      h("div", { class: "type-seg" }, typeSeg.el),
      modeTabs.el, sayPane, fillPane,
      h("div", { class: "dialog-actions" },
        h("button", { class: "btn btn-secondary", type: "button", onclick: () => dlg.close() }, t("Cancel")),
        actionButton(t("Review"), "arrow-right", async () => {
          const input = mode === "say" ? area.value.trim() : { ...f, type };
          if (mode === "say" ? !input : !(f.party || f.note || f.amount)) { toast(t("Add a few details first."), { tone: "error" }); return; }
          const r = await data.draftEntry(input);
          review(r.data, r.preview);
        }, { variant: "primary" })));
    if (autopilot) {
      const d = autopilot;
      autopilot = null;
      drive(d);
    } else setTimeout(() => (mode === "say" ? area : fillPane.querySelector("input"))?.focus(), 40);

    async function drive(d) {
      await pause(300);
      const kind = TYPES.find((x) => x.id === type);
      const segBtn = buttonNamed(typeSeg.el, t(kind.label));
      await press(segBtn);
      segBtn?.click();
      const fillTab = buttonNamed(modeTabs.el, t("Fill in"));
      await press(fillTab);
      fillTab?.click();
      const line = d.lines?.[0] ?? {};
      const at = (key) => fillPane.querySelector(`[name="${key}"]`);
      if (type === "expense") await typeInto(at("note"), d.party || line.product || d.heard);
      else await typeInto(at("party"), d.party);
      if (type === "sale" || type === "purchase") {
        await typeInto(at("item"), line.product);
        await typeInto(at("quantity"), line.quantity);
        await typeInto(at("unit"), line.unit);
        await typeInto(at("price"), line.price);
      } else await typeInto(at("amount"), d.total);
      await press(buttonNamed(host, t("Review")));
      review(d);                                       // the assistant's draft: reviewing it again would make a second one
      await pause(500);
      const save = buttonNamed(host, t("Save"));
      await press(save);
      save?.click();
    }
  }

  /* ---------- Step 2: read it back and confirm ---------- */
  function review(draft, preview) {
    host.replaceChildren(
      h("section", { class: "draft draft-plain" },
        h("div", { class: "draft-head" }, h("b", null, draft.kind), preview && h("span", { class: "tag" }, t("Demo"))),
        h("h3", { dir: "auto" }, draft.party),
        draft.lines?.length > 0 && h("ul", { class: "list" }, draft.lines.map((l) => h("li", null, h("span", { class: "grow", dir: "auto" }, `${l.quantity} ${l.unit} ${l.product}`), h("span", { class: "muted" }, money(l.price), ` ${t("each")}`)))),
        h("div", { class: "draft-total" }, h("span", null, t("Total")), h("b", null, money(draft.total)))),
      canSpeak && h("button", { class: "btn btn-quiet", type: "button", onclick: () => speak(draft.spoken, speechLang()) }, icon("speaker", 18), t("Read it back to me")),
      h("div", { class: "dialog-actions" },
        h("button", { class: "btn btn-secondary", type: "button", onclick: compose }, t("Change")),
        actionButton(t("Save"), "check", async () => {
          const r = await data.confirmDraft(draft.id);
          dlg.close();
          window.dispatchEvent(new CustomEvent("munshi:changed"));       // the page under the form shows the new entry at once
          if (r.preview) { toast(t("Demo: nothing was saved.")); return; }
          toast(t("Saved"), { action: t("Undo"), duration: 8000, onAction: async () => { const u = await data.undoEntry(draft.id); resultToast(u, t("Undone")); } });
        }, { variant: "primary" })));
  }

  compose();
  return dlg;
}

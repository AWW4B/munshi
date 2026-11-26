// Khata scan on the phone: a full-screen sheet. Take or pick photos of ledger pages; the shop computer reads them (over Wi-Fi or the relay).
// The scanner itself is shared with the desktop page (desktop/views/khata.js).
import { h, icon } from "/common/lib.js";
import { t } from "/common/i18n.js";

let open = null;

export async function openKhataScan(ctx) {
  if (open) return open.close();
  const { createScanner } = await import("../desktop/views/khata.js");
  const scanner = createScanner(ctx, { compact: true });
  const close = () => { scanner.destroy(); sheet.remove(); document.body.classList.remove("kh-open"); window.removeEventListener("keydown", onKey); open = null; };
  const onKey = (e) => { if (e.key === "Escape") close(); };
  const sheet = h("div", { class: "kh-sheet", role: "dialog", "aria-modal": "true", "aria-label": t("Khata scan") },
    h("header", { class: "kh-sheet-bar" },
      h("button", { class: "btn btn-quiet btn-icon", type: "button", "aria-label": t("Close"), onclick: close }, icon("x", 24)),
      h("h2", null, t("Khata scan"))),
    h("div", { class: "kh-sheet-body" }, scanner.el));
  document.body.append(sheet);
  document.body.classList.add("kh-open");
  window.addEventListener("keydown", onKey);
  open = { close };
  return open;
}

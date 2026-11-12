// Shop computers: connection health, token rotation, revocation and update rollout.
import { h, icon, openMenu, confirmDialog, toast, ago, emptyState, field } from "/common/lib.js";
import { pageHead, loadInto, sectionHead, mono } from "/app/desktop/ui.js";

export default async function agents(page, route, ctx) {
  const { data } = ctx;
  const body = h("div");
  page.replaceChildren(pageHead({ title: "Shop computers", subtitle: "The connector on each shop's PC. It stays connected so owners can ask questions." }), body);
  await load();
  const timer = setInterval(() => { if (!document.hidden) load(true).catch(() => {}); }, 30000);
  return () => clearInterval(timer);

  async function load(quiet) {
    const render = (list) => {
      const version = (v) => v ?? "-";
      return h("div", { class: "stack-lg" },
        list.length ? h("div", { class: "table-wrap" }, h("table", { class: "table" },
          h("thead", null, h("tr", null, h("th", null, "Shop"), h("th", null, "Connection"), h("th", null, "Version"), h("th", null, "Last seen"), h("th"))),
          h("tbody", null, list.map((a) => h("tr", null,
            h("td", null, h("div", { class: "who" }, mono(a.shop_name), h("div", null, h("div", { class: "cell-main" }, a.shop_name), h("div", { class: "cell-sub" }, a.tenant_name)))),
            h("td", null, a.status === "revoked" ? h("span", { class: "tag tag-owe" }, "Revoked") : h("span", { class: "via" }, h("i", { class: `dot ${a.connected ? "dot-ok" : "dot-warn"}` }), a.connected ? "Online" : "Offline")),
            h("td", { class: "num" }, version(a.version)), h("td", { class: "muted" }, a.last_seen ? ago(a.last_seen) : "never"),
            h("td", { class: "num" }, h("button", { class: "btn btn-quiet btn-icon btn-sm", type: "button", "aria-label": `Actions for ${a.shop_name}`, onclick: (e) => openMenu(e.currentTarget, [
              { label: "Rotate token", icon: "key", onClick: async () => { try { await data.rotateAgent(a.id); toast("Token rotated"); } catch (err) { toast(err.message, { tone: "error" }); } } },
              { label: "Request diagnostics", icon: "download", onClick: () => toast("Preview only: diagnostics requests are not connected yet.") },
              { separator: true },
              { label: "Revoke access", icon: "lock", danger: true, onClick: async () => { if (await confirmDialog({ title: `Revoke ${a.shop_name}?`, message: "The shop computer is disconnected and must be enrolled again with a new code.", confirmLabel: "Revoke", danger: true })) { await data.revokeAgent(a.id); toast("Access revoked"); load(); } } },
            ], { align: "end" }) }, icon("more", 18))))))))
          : emptyState({ icon: "monitor", title: "No shop computers yet", body: "Create a customer and a shop, then give the owner an enrollment code." }),
        rollout());
    };
    const run = async () => render(await data.agents());
    if (quiet) { body.replaceChildren(await run()); return; }
    await loadInto(body, ctx, () => data.agents(), render);
  }

  function rollout() {
    const v = h("input", { class: "input num", placeholder: "1.1.0" });
    const u = h("input", { class: "input", placeholder: "https://downloads.example/agent-1.1.0.zip" });
    const s = h("input", { class: "input", placeholder: "SHA-256 of the package" });
    return h("section", null, sectionHead("Roll out an update", { preview: true }),
      h("p", { class: "muted" }, "Connected shop computers download the package, check its fingerprint, restart on the new version and roll back by themselves if it fails to reconnect."),
      h("form", { class: "rollout", onsubmit: async (e) => { e.preventDefault(); const r = await data.rollout({ version: v.value, url: u.value, sha256: s.value }); toast(r.preview ? "Preview only: nothing was rolled out." : "Rollout started"); } },
        field({ label: "Version", control: v }), field({ label: "Package address", control: u }), field({ label: "Fingerprint", control: s }), h("button", { class: "btn btn-secondary", type: "submit" }, icon("upload", 18), "Roll out")));
  }
}

// Dev-portal helpers shared by the views.
import { seg, go } from "/common/lib.js";
import { st } from "/admin/console.js";

/** The time range, in the page header. Changing it re-renders the current view. */
export const range = (ctx, route) => seg([{ id: "1", label: "24 hours" }, { id: "7", label: "7 days" }, { id: "30", label: "30 days" }], String(ctx.days),
  (id) => { ctx.setDays(Number(id)); go(route.segments.join("/") || "overview", { replace: true }); }).el;

export const rangeLabel = (ctx) => (ctx.days === 1 ? "Last 24 hours" : `Last ${ctx.days} days`);
export const statusTag = (s) => st(s, s === "error" || s === "offline" ? "bad" : s === "confirm" ? "warn" : s === "ok" || s === "draft" ? "ok" : "");

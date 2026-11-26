/**
 * What is on the screen right now, read from the page itself, so the assistant explains
 * exactly what this person can see (and nothing their role did not render). It goes to
 * the server on this computer only; it is never sent to a model.
 */
const clean = (el) => (el?.textContent ?? "").replace(/\s+/g, " ").trim().slice(0, 120);
const shown = (el) => el.offsetParent !== null || el.closest("svg");

export function readPage() {
  const dialogs = document.querySelectorAll("[role=dialog]");
  const dialog = dialogs[dialogs.length - 1] ?? null;
  const root = dialog ?? document.querySelector("main");
  if (!root) return { path: window.location.pathname };
  const all = (selector) => [...root.querySelectorAll(selector)].filter(shown);

  const marks = {};
  for (const el of all(".tag, .badge, .ai-status")) {
    const key = clean(el).toLowerCase();
    if (key) marks[key] = (marks[key] ?? 0) + 1;
  }
  return {
    path: window.location.pathname,
    dialog: dialog ? clean(dialog.querySelector("h2")) : "",
    title: clean(root.querySelector("h2, h1")),
    tiles: all(".kpi").slice(0, 8).map((tile) => ({
      label: clean(tile.querySelector(".kpi__label")),
      value: clean(tile.querySelector(".kpi__value")),
      hint: clean(tile.querySelector(".kpi__hint")),
    })),
    chart: root.querySelector(".chart")
      ? {
          title: clean(root.querySelector(".chart")?.closest(".card")?.querySelector("h2, h3")),
          points: all(".chart__bar title").slice(0, 40).map(clean),
        }
      : null,
    marks,
    tables: all("table").slice(0, 3).map((table) => ({
      title: clean(table.closest(".card")?.querySelector("h2, h3")),
      columns: [...table.querySelectorAll("thead th")].map(clean).filter(Boolean).slice(0, 10),
      rows: table.querySelectorAll("tbody tr").length,
    })),
    buttons: [...new Set(all("button.btn, a.btn").map(clean).filter((t) => t.length > 1))].slice(0, 12),
  };
}

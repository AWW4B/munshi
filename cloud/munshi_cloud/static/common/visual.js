// The visual language of the console: figures, Stamp, Measure, Spine, the Say block and the State block.
// Rules every piece keeps: a figure is drawn to one scale per view, the scale is labelled, the exact number is written beside
// the drawing, colour is never the only signal (glyphs, words and patterns carry it too), and RTL mirrors without extra code.
import { h, icon } from "/common/lib.js";
import { t, getLang } from "/common/i18n.js";
import { onShopPc } from "/common/shopstate.js";
import { amountText, signedMoneyText, shortAmount, moneyText } from "/common/format.js";
import { measureSegments, notchAt, spineRows, stampFor } from "/common/scale.js";

/* ---------- Figures ---------- */

/** A money figure as one unbreakable left-to-right unit, safe inside Urdu text. */
export function money(n, { signed = false, cls = "" } = {}) {
  if (n == null || Number.isNaN(Number(n))) return h("bdi", { class: `money ${cls}`, dir: "ltr" }, "-");
  if (signed) return h("bdi", { class: `money ${cls}`, dir: "ltr" }, signedMoneyText(n));
  return h("bdi", { class: `money ${cls}`, dir: "ltr" }, h("span", { class: "cur" }, "Rs"), amountText(n));
}

/**
 * A whole sentence, translated as one piece, with figures and names dropped into its {placeholders}.
 * Urdu puts the verb last, so sentences are never glued together from English-ordered fragments.
 */
export function phrase(template, vars = {}) {
  const parts = t(template).split(/\{(\w+)\}/);
  return h("span", null, parts.map((part, i) => {
    if (i % 2 === 0) return part;
    const value = vars[part];
    if (value instanceof Node) return value;
    return value == null ? `{${part}}` : h("bdi", null, String(value));
  }));
}

/** A plain number (count, quantity) kept left to right inside Urdu text. */
export function fig(text, cls = "") {
  return h("bdi", { class: `figure ${cls}`, dir: "ltr" }, String(text));
}

/* ---------- Stamp ---------- */

/** Status as glyph plus word. Accepts a stamp key ("over-limit") or a server status word ("Part paid"). */
export function stamp(status, { quiet = false } = {}) {
  const s = stampFor(status);
  return h("span", { class: `stamp tone-${s.tone}${quiet ? " is-quiet" : ""}`, dataset: { stamp: s.key } }, icon(s.glyph, 14), h("span", null, t(s.word)));
}

/* ---------- Measure ---------- */

const PATTERNS = new Set(["outline", "hatch", "solid"]);

/**
 * A proportional bar on a shared scale.
 *   parts   [{ key, value, pattern: "outline" | "hatch" | "solid", tone: "owed" | "in" | "out" | "alert" | "ink", label }]
 *   scale   the view's scale end (one per view; see niceMax)
 *   notch   { value, label } a limit or reorder level
 *   label   the sentence a screen reader hears in place of the drawing
 *   compact a table cell: no scale labels (the column header carries the scale)
 */
export function measure({ parts, scale, notch, label, compact = false, format = shortAmount }) {
  const { segments, over } = measureSegments(parts, scale);
  const lang = getLang();
  const track = h("div", { class: "measure-track" });
  for (const s of segments) {
    if (!s.pct) continue;
    const seg = h("span", { class: `measure-seg pat-${PATTERNS.has(s.pattern) ? s.pattern : "solid"} tone-${s.tone ?? "ink"}` });
    seg.style.width = `${s.pct}%`;
    track.append(seg);
  }
  const notchPct = notch ? notchAt(notch.value, scale) : null;
  if (notchPct != null) {
    const mark = h("span", { class: "measure-notch", "aria-hidden": "true" }, !compact && notch.label && h("small", null, notch.label));
    mark.style.insetInlineStart = `${notchPct}%`;
    track.append(mark);
  }
  if (over) track.append(h("span", { class: "measure-over", "aria-hidden": "true" }, icon("chevron-right", 14)));
  const el = h("div", { class: `measure${compact ? " is-compact" : ""}`, role: "img", "aria-label": label }, track);
  if (!compact) el.append(h("div", { class: "measure-scale", "aria-hidden": "true" }, h("bdi", { dir: "ltr" }, "0"), h("bdi", { dir: "ltr" }, format(scale, lang))));
  return el;
}

/** The legend under a Measure: pattern swatch, word, exact figure. */
export function measureKey(items) {
  return h("ul", { class: "measure-key" }, items.map((i) => h("li", null,
    h("span", { class: `measure-swatch pat-${i.pattern} tone-${i.tone ?? "ink"}`, "aria-hidden": "true" }), h("span", null, i.label), i.value != null && money(i.value))));
}

/** The scale written once for a whole column of compact Measures. */
export function scaleCaption(scale, note) {
  return h("span", { class: "scale-caption" }, note && h("span", null, note), h("bdi", { dir: "ltr" }, `0 – ${shortAmount(scale, getLang())}`));
}

/* ---------- Spine ---------- */

/**
 * Money in against money out around a centre line, on one scale. Rows: [{ label, sub, in, out, balance }].
 *   sides  { out: { label, tone }, in: { label, tone } } — defaults to Money out / Money in
 *   signed write figures as +/− (default for money in and out; a customer statement uses plain figures)
 */
export function spine({ rows, sides, caption, balanceLabel, signed = !sides }) {
  const outSide = sides?.out ?? { label: t("Money out"), tone: "out" };
  const inSide = sides?.in ?? { label: t("Money in"), tone: "in" };
  const { scale, rows: shaped } = spineRows(rows);
  const withBalance = shaped.some((r) => r.balance != null);
  const bar = (pct, tone, pattern) => {
    const b = h("span", { class: `spine-bar pat-${pattern} tone-${tone}` });
    b.style.width = `${pct}%`;
    return b;
  };
  const sideCell = (value, pct, side, cls) => h("div", { class: `spine-side ${cls}` },
    value ? bar(pct, side.tone, cls === "is-out" ? "outline" : "solid") : null,
    value ? money(signed && cls === "is-out" ? -value : value, { signed, cls: "spine-fig" }) : null);
  const grid = h("div", { class: `spine${withBalance ? " has-balance" : ""}` },
    h("div", { class: "spine-head", "aria-hidden": "true" },
      h("span"), h("span", { class: "spine-side-head is-out" }, outSide.label), h("span", { class: "spine-axis-head" }), h("span", { class: "spine-side-head is-in" }, inSide.label),
      withBalance && h("span", { class: "spine-bal-head" }, balanceLabel ?? t("Balance"))),
    shaped.map((r) => h("div", { class: "spine-row" },
      h("div", { class: "spine-label" }, h("span", { title: r.label }, r.label), r.sub && h("small", null, r.sub)),
      sideCell(r.out, r.outPct, outSide, "is-out"),
      h("span", { class: "spine-axis", "aria-hidden": "true" }),
      sideCell(r.in, r.inPct, inSide, "is-in"),
      withBalance && h("div", { class: "spine-bal" }, money(r.balance)))));
  const sr = h("table", { class: "sr-only" },
    caption && h("caption", null, caption),
    h("thead", null, h("tr", null, h("th", null, ""), h("th", null, outSide.label), h("th", null, inSide.label), withBalance && h("th", null, balanceLabel ?? t("Balance")))),
    h("tbody", null, rows.map((r) => h("tr", null, h("th", null, r.label), h("td", null, moneyText(r.out ?? 0)), h("td", null, moneyText(r.in ?? 0)), withBalance && h("td", null, moneyText(r.balance))))));
  grid.setAttribute("aria-hidden", "true");
  return h("figure", { class: "spine-figure" }, grid,
    h("figcaption", { class: "spine-scale" }, h("span", null, t("Each side drawn to the same scale")), h("bdi", { dir: "ltr" }, `0 – ${shortAmount(scale, getLang())}`)), sr);
}

/* ---------- Say block ---------- */

/**
 * The sentence written by code, then the drawing, then the records behind it.
 *   sentence  string or node: the plain-language reading of the figures
 *   visual    the drawing (Measure, Spine, chart)
 *   records   { count, render: () => node } the rows, shown on request (also the table alternative for the drawing)
 */
export function say({ sentence, visual, records, tone }) {
  const body = h("div", { class: "say-records", hidden: true });
  let open = false;
  const toggle = records && h("button", { class: "link-btn say-toggle", type: "button", "aria-expanded": "false", onclick: () => {
    open = !open;
    toggle.setAttribute("aria-expanded", String(open));
    toggle.lastChild.textContent = open ? t("Hide the records") : records.count === 1 ? t("Show 1 record") : t("Show {n} records", { n: records.count });
    if (open && !body.firstChild) body.append(records.render());
    body.hidden = !open;
  } }, icon("table", 16), h("span", null, records.count === 1 ? t("Show 1 record") : t("Show {n} records", { n: records.count })));
  return h("section", { class: `say${tone ? ` tone-${tone}` : ""}` },
    h("p", { class: "say-sentence read" }, sentence),
    visual && h("div", { class: "say-visual" }, visual),
    toggle, body);
}

/* ---------- State block ---------- */

const STATES = {
  empty: { icon: "inbox", title: "Nothing here yet" },
  offline: { icon: "monitor", get title() { return onShopPc() ? "Your POS is not connected" : "Your shop computer is offline"; } },
  forbidden: { icon: "lock", title: "Your role cannot see this" },
  setup: { icon: "settings", title: "This is not set up yet" },
  error: { icon: "alert", title: "This could not be loaded" },
};

/** An honest state with the next step. Never offers sample data in place of the shop's own. */
export function stateBlock({ kind = "empty", title, body, action, compact = false }) {
  const s = STATES[kind] ?? STATES.empty;
  return h("div", { class: `state state-${kind}${compact ? " is-compact" : ""}`, role: kind === "error" || kind === "offline" ? "status" : null },
    h("span", { class: "state-icon" }, icon(s.icon, 22)),
    h("div", { class: "state-text" }, h("h2", { class: "state-title" }, title ?? t(s.title)), body && h("p", null, body), action && h("div", { class: "state-action" }, action)));
}

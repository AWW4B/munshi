// The arithmetic behind Measure, Spine and Stamp. Pure, so node:test can check it; the DOM side is in visual.js.

/** The scale end for a view: the largest value rounded up to 1, 2, 2.5 or 5 times a power of ten. Never 0. */
export function niceMax(value) {
  const v = Math.abs(Number(value) || 0);
  if (v === 0) return 1;
  const power = 10 ** Math.floor(Math.log10(v));
  for (const step of [1, 2, 2.5, 5, 10]) if (step * power >= v - 1e-9) return step * power;
  return 10 * power;
}

function amount(value, name) {
  const n = Number(value);
  if (!Number.isFinite(n)) throw new RangeError(`${name} is not a number`);
  if (n < 0) throw new RangeError(`${name} cannot be negative`);
  return n;
}

/**
 * Segments of one bar on a shared scale. parts: [{ key, value }]. Returns each part with its share of the scale (0..100),
 * plus the total and whether it runs past the scale end. A part of 0 keeps its place with a width of 0.
 */
export function measureSegments(parts, scaleMax) {
  const max = amount(scaleMax, "scale");
  if (max === 0) throw new RangeError("scale cannot be 0");
  const clean = parts.map((p) => ({ ...p, value: amount(p.value, p.key) }));
  const total = clean.reduce((sum, p) => sum + p.value, 0);
  let used = 0;
  const segments = clean.map((p) => {
    const pct = Math.max(0, Math.min(100 - used, (p.value / max) * 100));
    used += pct;
    return { ...p, pct };
  });
  return { segments, total, over: total > max + 1e-9 };
}

/** Where a notch (limit, reorder level) sits on the scale, 0..100; null when there is no notch or it is beyond the end. */
export function notchAt(value, scaleMax) {
  if (value == null || !(Number(value) > 0)) return null;
  const pct = (Number(value) / Number(scaleMax)) * 100;
  return pct > 100 ? null : pct;
}

/** Spine rows: money in and money out on one shared scale. rows: [{ in, out }]. Returns the scale and each side's share. */
export function spineRows(rows) {
  const clean = rows.map((r) => ({ ...r, in: amount(r.in ?? 0, "in"), out: amount(r.out ?? 0, "out") }));
  const scale = niceMax(Math.max(0, ...clean.map((r) => Math.max(r.in, r.out))));
  return { scale, rows: clean.map((r) => ({ ...r, inPct: (r.in / scale) * 100, outPct: (r.out / scale) * 100 })) };
}

/* Status as glyph plus word. Each status has one meaning: tone picks the colour, glyph and word carry it without colour. */
const STAMPS = {
  paid: { glyph: "check", word: "Paid", tone: "in" },
  "part-paid": { glyph: "half", word: "Part paid", tone: "owed" },
  due: { glyph: "clock", word: "Due", tone: "owed" },
  "over-limit": { glyph: "alert", word: "Over limit", tone: "owed" },
  reorder: { glyph: "arrow-down", word: "Reorder", tone: "alert" },
  expiring: { glyph: "hourglass", word: "Expiring", tone: "alert" },
  expired: { glyph: "x", word: "Expired", tone: "owed" },
  waiting: { glyph: "pause", word: "Waiting", tone: "alert" },
  undone: { glyph: "undo", word: "Undone", tone: "muted" },
  rejected: { glyph: "x", word: "Rejected", tone: "muted" },
  recorded: { glyph: "dot", word: "Recorded", tone: "muted" },
  "in-credit": { glyph: "check", word: "In credit", tone: "in" },
  settled: { glyph: "check", word: "Settled", tone: "muted" },
};

/** The server's status words map onto stamps here, so a new word shows as "Recorded" instead of breaking the row. */
const FROM_SERVER = {
  Paid: "paid", "Part paid": "part-paid", "On credit": "due", "Waiting for approval": "waiting", Undone: "undone", Rejected: "rejected", Recorded: "recorded",
};

export function stampFor(status) {
  const key = STAMPS[status] ? status : FROM_SERVER[status] ?? "recorded";
  return { key, ...STAMPS[key] };
}

/** A customer's standing, from their balance and limit. */
export function customerStanding({ owed, credit_limit: limit }) {
  if (owed < 0) return "in-credit";
  if (!owed) return "settled";
  if (limit && owed > limit) return "over-limit";
  return "due";
}

/** A product's standing, from its count, reorder level and the days to its nearest expiry (null when it does not expire). */
export function stockStanding({ quantity, low_stock_level: level }, daysToExpiry = null) {
  if (daysToExpiry != null && daysToExpiry < 0) return "expired";
  if (daysToExpiry != null && daysToExpiry <= 30) return "expiring";
  if (level > 0 && quantity <= level) return "reorder";
  return null;
}

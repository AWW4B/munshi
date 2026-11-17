import { test } from "node:test";
import assert from "node:assert/strict";
import { niceMax, measureSegments, notchAt, spineRows, stampFor, customerStanding, stockStanding } from "../../cloud/munshi_cloud/static/common/scale.js";

test("scale ends are round numbers at or above the largest value", () => {
  assert.equal(niceMax(0), 1);
  assert.equal(niceMax(82000), 100000);
  assert.equal(niceMax(210000), 250000);
  assert.equal(niceMax(100000), 100000);
  assert.equal(niceMax(120000000), 200000000);                 // a crore-sized debt
  assert.equal(niceMax(3), 5);
});

test("segments share one scale and never run past its end", () => {
  const { segments, total, over } = measureSegments([{ key: "a", value: 20000 }, { key: "b", value: 30000 }, { key: "c", value: 0 }], 100000);
  assert.deepEqual(segments.map((s) => s.pct), [20, 30, 0]);
  assert.equal(total, 50000);
  assert.equal(over, false);
  const past = measureSegments([{ key: "a", value: 80 }, { key: "b", value: 50 }], 100);
  assert.deepEqual(past.segments.map((s) => s.pct), [80, 20]);
  assert.equal(past.over, true);
});

test("negative or broken input is refused", () => {
  assert.throws(() => measureSegments([{ key: "a", value: -1 }], 100), RangeError);
  assert.throws(() => measureSegments([{ key: "a", value: "x" }], 100), RangeError);
  assert.throws(() => measureSegments([{ key: "a", value: 1 }], 0), RangeError);
  assert.throws(() => spineRows([{ in: -5, out: 0 }]), RangeError);
});

test("notches sit on the scale or not at all", () => {
  assert.equal(notchAt(100000, 250000), 40);
  assert.equal(notchAt(null, 100), null);
  assert.equal(notchAt(0, 100), null);
  assert.equal(notchAt(300, 100), null);
});

test("spine sides share one scale", () => {
  const { scale, rows } = spineRows([{ label: "Sales", in: 60000, out: 0 }, { label: "Purchases", in: 0, out: 160000 }]);
  assert.equal(scale, 200000);
  assert.deepEqual(rows.map((r) => [r.inPct, r.outPct]), [[30, 0], [0, 80]]);
  assert.equal(spineRows([]).scale, 1);
});

test("every status gets a glyph and a word", () => {
  assert.deepEqual(stampFor("Part paid"), { key: "part-paid", glyph: "half", word: "Part paid", tone: "owed" });
  assert.equal(stampFor("Waiting for approval").key, "waiting");
  assert.equal(stampFor("something new").key, "recorded");
  for (const key of ["paid", "due", "over-limit", "reorder", "expiring", "undone"]) assert.ok(stampFor(key).glyph && stampFor(key).word);
});

test("customer and stock standing", () => {
  assert.equal(customerStanding({ owed: 300000, credit_limit: 250000 }), "over-limit");
  assert.equal(customerStanding({ owed: 82000, credit_limit: 100000 }), "due");
  assert.equal(customerStanding({ owed: 0, credit_limit: null }), "settled");
  assert.equal(customerStanding({ owed: -2000, credit_limit: null }), "in-credit");
  assert.equal(stockStanding({ quantity: 4, low_stock_level: 20 }), "reorder");
  assert.equal(stockStanding({ quantity: 84, low_stock_level: 20 }, 5), "expiring");
  assert.equal(stockStanding({ quantity: 84, low_stock_level: 20 }, -1), "expired");
  assert.equal(stockStanding({ quantity: 84, low_stock_level: 20 }), null);
});

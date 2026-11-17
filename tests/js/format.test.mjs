import { test } from "node:test";
import assert from "node:assert/strict";
import { toWesternDigits, parseAmount, amountText, moneyText, signedMoneyText, shortAmount, quantityText, dateText, daysSince, isoDate, percentChange } from "../../cloud/munshi_cloud/static/common/format.js";

test("Urdu and Arabic-Indic digits become Western digits", () => {
  assert.equal(toWesternDigits("۴۰۰ روپے"), "400 روپے");
  assert.equal(toWesternDigits("٤٠٠"), "400");
  assert.equal(toWesternDigits("۱۲۳۴۵۶۷۸۹۰"), "1234567890");
  assert.equal(toWesternDigits(null), "");
});

test("amounts typed in either script parse to numbers", () => {
  assert.equal(parseAmount("۱,۲۰۰"), 1200);
  assert.equal(parseAmount("Rs 1,84,500"), 184500);
  assert.equal(parseAmount("12.5"), 12.5);
  assert.equal(parseAmount("۱۲٫۵"), 12.5);
  assert.equal(parseAmount("-5"), null);
  assert.equal(parseAmount("abc"), null);
  assert.equal(parseAmount(""), null);
});

test("lakh grouping, paisa and the minus sign", () => {
  assert.equal(amountText(184500), "1,84,500");
  assert.equal(amountText(12.5), "12.50");
  assert.equal(amountText(0), "0");
  assert.equal(amountText(-2000), "−2,000");
  assert.equal(amountText(123456789.4), "12,34,56,789");            // a crore or more drops the paisa
  assert.equal(amountText(null), "-");
  assert.equal(moneyText(250000), "Rs 2,50,000");
  assert.equal(signedMoneyText(6000), "+Rs 6,000");
  assert.equal(signedMoneyText(-4000), "−Rs 4,000");
  assert.equal(signedMoneyText(0), "Rs 0");
});

test("short forms are for labels", () => {
  assert.equal(shortAmount(1840000), "18.4 lakh");
  assert.equal(shortAmount(1840000, "ur"), "18.4 لاکھ");
  assert.equal(shortAmount(25000000), "2.5 crore");
  assert.equal(shortAmount(18500), "18.5 thousand");
  assert.equal(shortAmount(900), "900");
  assert.equal(shortAmount(500000), "5 lakh");
});

test("quantities and dates", () => {
  assert.equal(quantityText(12, "carton"), "12 carton");
  assert.equal(quantityText(2.5), "2.5");
  const today = new Date(2026, 10, 17);
  assert.equal(dateText("2026-11-10", "en", { today }), "10 Nov");
  assert.equal(dateText("2025-11-10", "en", { today }), "10 Nov 2025");
  assert.match(dateText("2026-11-10", "ur", { today }), /^10 /);   // Urdu month name, Western digits
  assert.equal(dateText(null), "-");
  assert.equal(daysSince("2026-11-10", today), 7);
  assert.equal(daysSince("2026-11-20", today), 0);
  assert.equal(daysSince(null, today), null);
  assert.equal(isoDate(today), "2026-11-17");
  assert.equal(percentChange(310000, 200000), 55);
  assert.equal(percentChange(5, 0), null);
});

import { initialsOf } from "../../cloud/munshi_cloud/static/common/format.js";

test("initials skip numbers, brackets and suffixes, and never mix scripts", () => {
  assert.equal(initialsOf("Bilal بھائی Medical (Rawalpindi)"), "BR");
  assert.equal(initialsOf("Muhammad Abdul-Rehman Siddiqui Chaudhry Jr."), "MC");
  assert.equal(initialsOf("Customer 049 میڈیکل اسٹور"), "C");
  assert.equal(initialsOf("نور"), "ن");
  assert.equal(initialsOf("123"), "?");
  assert.equal(initialsOf(""), "?");
});

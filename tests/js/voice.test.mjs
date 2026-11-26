import { test } from "node:test";
import assert from "node:assert/strict";

globalThis.window = globalThis;       // voice.js reads window.SpeechRecognition at import time
const { splitForSpeech } = await import("../../cloud/munshi_cloud/static/common/voice.js");

test("the first sentence is its own piece so playback can start at once", () => {
  const pieces = splitForSpeech("Aaj ki bikri 24,000 rupay hai. Kal se 10 fisad zyada. Ahmed ka udhaar 500 hai.");
  assert.equal(pieces[0], "Aaj ki bikri 24,000 rupay hai.");
  assert.equal(pieces.join(" "), "Aaj ki bikri 24,000 rupay hai. Kal se 10 fisad zyada. Ahmed ka udhaar 500 hai.");
});

test("a very short first sentence is joined to the next one", () => {
  assert.equal(splitForSpeech("Ji. Aaj ki bikri 24,000 rupay hai.")[0], "Ji. Aaj ki bikri 24,000 rupay hai.");
});

test("Urdu full stops and question marks split sentences", () => {
  const pieces = splitForSpeech("آج کی فروخت چوبیس ہزار روپے ہے۔ کل سے زیادہ ہے؟ جی ہاں، بہت زیادہ ہے۔");
  assert.ok(pieces.length >= 2);
});

test("a long reply is grouped into at most six pieces and loses no text", () => {
  const text = Array.from({ length: 40 }, (_, i) => `Sentence number ${i} is here.`).join(" ");
  const pieces = splitForSpeech(text);
  assert.ok(pieces.length <= 6 && pieces.length > 1);
  assert.equal(pieces.join(" "), text);
});

test("a reply with no punctuation is one piece", () => {
  assert.deepEqual(splitForSpeech("bas itna hi"), ["bas itna hi"]);
});

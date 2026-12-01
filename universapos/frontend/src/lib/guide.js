/**
 * Shows someone how to do a job on the real screens: highlights one control at a time with
 * its instruction and waits for them. It never presses or types anything itself.
 */
import { locate } from "./operator";

let end = null; // closes the guide being shown

const WORDS = { en: ["Next", "Done", "Close"], roman_ur: ["Agla", "Ho gaya", "Band karein"] };

export function showGuide({ guide, style = "roman_ur" }) {
  const [nextWord, doneWord, closeWord] = WORDS[style] ?? WORDS.en;
  end?.();
  const box = document.createElement("div");
  box.className = "guide-banner";
  box.setAttribute("role", "status");
  const text = document.createElement("span");
  const next = document.createElement("button");
  const close = document.createElement("button");
  next.type = close.type = "button";
  close.textContent = closeWord;
  box.append(text, next, close);
  document.body.append(box);
  document.body.classList.add("agent-guiding");

  let index = -1;
  let target = null;
  const mark = (element) => {
    if (element === target) return;
    target?.classList.remove("guide-target");
    target = element;
    target?.classList.add("guide-target");
    target?.scrollIntoView({ block: "center" });
  };
  const show = (to) => {
    index = to;
    mark(null);
    const step = guide[index];
    text.textContent = `${index + 1}/${guide.length}  ${step.say}`;
    next.textContent = index + 1 < guide.length ? nextWord : doneWord;
  };
  const find = (step) => {
    if (!step.press && !step.css) return null;
    const where = step.in ? [step.in] : ["dialog", "main"]; // an open window comes first
    for (const place of where) {
      const found = locate({ click: step.press, css: step.css, in: place, prefix: step.press === "Charge" });
      if (found) return found;
    }
    return null;
  };
  // screens load and windows open while the person works, so keep looking
  const timer = setInterval(() => mark(find(guide[index])), 300);
  const pressed = (event) => {
    // buttons, rows and product tiles are done once pressed; fields wait for Next
    if (target && (guide[index].press || target.matches("button, a, tr")) && target.contains(event.target)) {
      if (index + 1 < guide.length) setTimeout(() => show(index + 1), 150);
      else setTimeout(() => end?.(), 150);
    }
  };
  document.addEventListener("click", pressed, true);
  end = () => {
    clearInterval(timer);
    mark(null);
    box.remove();
    document.body.classList.remove("agent-guiding");
    document.removeEventListener("click", pressed, true);
    end = null;
  };
  next.onclick = () => (index + 1 < guide.length ? show(index + 1) : end());
  close.onclick = () => end();
  show(0);
}

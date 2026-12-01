/**
 * Carries out an assistant action on the real screens: it opens the page, fills the
 * form and presses the same buttons a person would, where they can watch and stop it.
 * It reports success only when the screen itself shows the work was accepted.
 */
import { setAgentActing } from "../api/client";

const STEP_PAUSE = 450; // slow enough to follow
const WAIT = 10000;
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const visible = (el) => el && el.offsetParent !== null;

function scope(name) {
  if (name === "nav") return document.querySelector("aside nav");
  if (name === "body") return document.body;
  if (name === "tabs") return document.querySelector(".area-tabs");
  if (name !== "dialog") return document.querySelector("main") ?? document.body;
  const dialogs = document.querySelectorAll("[role=dialog]");
  return dialogs[dialogs.length - 1] ?? null;
}

async function until(find, what, stopped) {
  const end = Date.now() + WAIT;
  while (Date.now() < end) {
    if (stopped()) throw new Error("Stopped by you.");
    const found = find();
    if (found) return found;
    await sleep(120);
  }
  throw new Error(`I could not find ${what} on the screen.`);
}

// a menu entry may carry a count beside its name
const label = (el) => (el.querySelector(".nav-link__label") ?? el).textContent.replace(/\s+/g, " ").trim();

export function locate(step) {
  const root = scope(step.in);
  if (!root) return null;
  if (step.tile) {
    return [...root.querySelectorAll(".product-tile")]
      .find((b) => b.querySelector(".product-tile__name")?.textContent === step.tile);
  }
  let area = root;
  if (step.row) {
    area = [...root.querySelectorAll("tbody tr")]
      .find((tr) => [...tr.cells].some((cell) => label(cell.querySelector(".row-link") ?? cell) === step.row));
    if (!area) return null;
  }
  if (step.click) {
    return [...area.querySelectorAll("button, a")].find((b) => visible(b) && !b.disabled
      && (step.prefix ? label(b).startsWith(step.click) : label(b) === step.click));
  }
  return [...area.querySelectorAll(step.css)].filter(visible)[step.index ?? 0];
}

/** React tracks inputs through the native setter and the events below. */
function setValue(el, value) {
  const proto = Object.getPrototypeOf(el);
  Object.getOwnPropertyDescriptor(proto, "value").set.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
}

function banner(onStop) {
  const box = document.createElement("div");
  box.className = "agent-banner";
  box.setAttribute("role", "status");
  const text = document.createElement("span");
  const stop = document.createElement("button");
  stop.type = "button";
  stop.textContent = "Stop";
  stop.onclick = onStop;
  box.append(text, stop);
  document.body.append(box);
  return { say: (message) => { text.textContent = message; }, remove: () => box.remove() };
}

export async function operate(steps, navigate, onNote) {
  let stop = false;
  const stopped = () => stop;
  // an open window would sit in front of the screen being worked on
  document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
  document.body.classList.add("agent-working");
  const note = banner(() => { stop = true; });
  setAgentActing(true); // the server refuses security-sensitive requests while set
  try {
    for (const [number, step] of steps.entries()) {
      note.say(`Assistant is working: step ${number + 1} of ${steps.length}`);
      if (step.go) {
        navigate(step.go);
        await sleep(STEP_PAUSE);
      } else if (step.expect) {
        await until(() => document.body.textContent.includes(step.expect) || null, "the confirmation", stopped);
      } else if (step.closed) {
        const end = Date.now() + WAIT;
        while (document.querySelector("[role=dialog]")) {
          if (Date.now() > end) {
            const reason = document.querySelector(".toast--error")?.textContent;
            throw new Error(reason || "The form was not accepted.");
          }
          await sleep(120);
        }
        if (step.note) onNote?.(step.note);
      } else {
        const el = await until(() => locate(step), step.click ?? step.tile ?? "the field", stopped);
        el.scrollIntoView({ block: "center" });
        el.classList.add("agent-target");
        await sleep(STEP_PAUSE);
        el.classList.remove("agent-target");
        if (stopped()) throw new Error("Stopped by you.");
        if (step.click || step.tile) {
          el.click();
        } else if (step.option !== undefined) {
          const option = [...el.options].find((o) => o.value === String(step.option) || o.text === step.option);
          if (!option) throw new Error(`"${step.option}" is not in the list.`);
          setValue(el, option.value);
        } else {
          setValue(el, String(step.fill));
        }
      }
    }
  } finally {
    setAgentActing(false);
    document.body.classList.remove("agent-working");
    note.remove();
  }
}

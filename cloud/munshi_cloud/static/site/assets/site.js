// The site's two live parts: the support form, and the release facts and download buttons read from releases.json.
// Pages say "Not published yet" and stay correct with JavaScript off. Text is only ever set with textContent.
for (const form of document.querySelectorAll("form#support")) {
  const result = form.querySelector("#result");
  const button = form.querySelector("button[type=submit]");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    result.className = "";
    result.textContent = "";
    const original = button.textContent;
    button.disabled = true;
    button.textContent = form.dataset.sending;
    try {
      const body = Object.fromEntries(new FormData(form).entries());
      body.language = form.dataset.lang;
      const response = await fetch((form.dataset.api || "") + "/api/support", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.error || form.dataset.error);
      result.className = "good";
      result.textContent = form.dataset.thanks.replace("{ref}", data.reference);
      form.reset();
    } catch (error) {
      result.className = "bad";
      result.textContent = error.message || form.dataset.error;
    } finally {
      button.disabled = false;
      button.textContent = original;
    }
  });
}

// releases.json: { "releases": [{ "platform": "windows" | "android" | "connector", "version", "date", "url", "sha256", "notes": [..] }] }
const SAFE_URL = /^\/downloads\/[A-Za-z0-9._-]+$/;
const fill = (selector, text) => { for (const el of document.querySelectorAll(selector)) el.textContent = text; };

fetch("/site/releases.json", { cache: "no-store" })
  .then((r) => (r.ok ? r.json() : { releases: [] }))
  .catch(() => ({ releases: [] }))
  .then(({ releases }) => {
    const latest = new Map();
    for (const r of releases || []) if (r && typeof r.platform === "string" && typeof r.version === "string" && !latest.has(r.platform)) latest.set(r.platform, r);
    const table = document.getElementById("downloads");
    for (const [platform, release] of latest) {
      fill(`[data-batch="${platform}"]`, release.version);
      if (release.date) fill(`[data-released="${platform}"]`, String(release.date));
      if (release.sha256) fill(`[data-seal="${platform}"]`, String(release.sha256));
      for (const facts of document.querySelectorAll(`[data-facts="${platform}"]`)) facts.hidden = false;
      for (const notes of document.querySelectorAll(`[data-notes="${platform}"]`)) {
        if (!Array.isArray(release.notes) || !release.notes.length) continue;
        const list = document.createElement("ul");
                for (const line of release.notes) { const li = document.createElement("li"); li.textContent = String(line); list.append(li); }
        notes.replaceChildren(list);
      }
      if (table && SAFE_URL.test(release.url || "")) {
        for (const cell of table.querySelectorAll(`[data-file="${platform}"]`)) {
          const a = document.createElement("a");
          a.className = "btn primary";
          a.href = release.url;
          a.textContent = table.dataset.fileLabel;
          cell.replaceChildren(a);
        }
      }
    }
  });

// The languages statement on the home page: its words light one by one as the section passes the middle of the screen.
// Without this script (or with reduced motion) every word simply reads; nothing is hidden.
const wall = document.querySelector(".say-wall");
if (wall && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
  document.documentElement.classList.add("js");
  const words = [...wall.querySelectorAll("[data-word]")];
  const paint = () => {
    const box = wall.getBoundingClientRect();
    const progress = Math.min(1, Math.max(0, (innerHeight * 0.85 - box.top) / (box.height + innerHeight * 0.35)));
    const lit = Math.round(progress * words.length);
    words.forEach((w, i) => w.classList.toggle("lit", i < lit));
  };
  addEventListener("scroll", paint, { passive: true });
  addEventListener("resize", paint);
  paint();
}

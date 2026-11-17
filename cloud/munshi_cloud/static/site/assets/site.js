// Two small behaviours on the public site: the support form and the downloads list. Text is only ever set with textContent.
const form = document.getElementById("support");
if (form) {
  const result = document.getElementById("result");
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

const list = document.getElementById("downloads");
if (list) {
  const text = (tag, value, cls) => { const el = document.createElement(tag); el.textContent = value; if (cls) el.className = cls; return el; };
  fetch("/site/releases.json", { cache: "no-store" }).then((r) => (r.ok ? r.json() : { releases: [] })).catch(() => ({ releases: [] })).then(({ releases }) => {
    const labels = { windows: list.dataset.windows, android: list.dataset.android };
    const rows = Object.keys(labels).map((platform) => ({ platform, release: (releases || []).find((r) => r.platform === platform) }));
    if (!rows.some((r) => r.release)) return;                      // nothing published yet: keep the server-written message
    const table = document.createElement("table");
    table.className = "dl";
    const head = table.createTHead().insertRow();
    for (const name of [list.dataset.name, list.dataset.version, list.dataset.file, list.dataset.check]) head.append(text("th", name));
    const body = table.createTBody();
    for (const { platform, release } of rows) {
      const row = body.insertRow();
      row.insertCell().textContent = labels[platform];
      if (!release) { row.insertCell().textContent = list.dataset.soon; row.insertCell(); row.insertCell(); continue; }
      row.insertCell().textContent = release.version;
      const cell = row.insertCell();
      if (/^\/downloads\/[A-Za-z0-9._-]+$/.test(release.url)) { const a = document.createElement("a"); a.href = release.url; a.className = "btn"; a.textContent = list.dataset.file; cell.append(a); }
      row.insertCell().append(text("code", release.sha256 || ""));
    }
    list.replaceChildren(table);
  });
}

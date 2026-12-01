// Platform view: metadata only. No questions, answers, customers or business figures.
const $ = (id) => document.getElementById(id);

async function call(path, body) {
  const response = await fetch(`/cloud/v1/platform/${path}`, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw Object.assign(new Error(data.detail || "The request failed."), { status: response.status });
  return data;
}

function show(signedIn, message = "") {
  $("login").hidden = signedIn;
  $("board").hidden = !signedIn;
  $("message").textContent = message;
}

function table(title, columns, rows, empty) {
  const box = document.createElement("section");
  box.setAttribute("aria-label", title);
  // nothing to show: one quiet line instead of a heading and an empty table
  if (!rows.length) {
    box.append(Object.assign(document.createElement("p"), { className: "empty-line", textContent: empty || `No ${title.toLowerCase()}.` }));
    box.dataset.empty = "1";
    return box;
  }
  box.append(Object.assign(document.createElement("h2"), { textContent: title }));
  const scroll = Object.assign(document.createElement("div"), { className: "scroll" });
  const grid = document.createElement("table");
  const head = grid.createTHead().insertRow();
  for (const name of columns) head.append(Object.assign(document.createElement("th"), { textContent: name }));
  const body = grid.createTBody();
  for (const values of rows) {
    const row = body.insertRow();
    values.forEach((value, i) => {
      const cell = row.insertCell();
      if (columns[i] === "Shop ID") {
        cell.append(Object.assign(document.createElement("small"), { className: "id", textContent: value ?? "" }));
        const copy = Object.assign(document.createElement("button"), { className: "link", textContent: "Copy" });
        copy.onclick = () => navigator.clipboard?.writeText(String(value)).then(() => { copy.textContent = "Copied"; }, () => {});
        cell.append(copy);
      } else cell.textContent = value ?? "";
    });
  }
  scroll.append(grid);
  box.append(scroll);
  return box;
}

const when = (seconds) => (seconds ? new Date(seconds * 1000).toLocaleString() : "never");

function testers(data) {
  const box = document.createElement("section");
  box.setAttribute("aria-label", "Test shops");
  box.append(Object.assign(document.createElement("h2"), { textContent: "Test shops for each tester" }));
  if (!data.testers.length || !data.assignable_shops.length) {
    box.append(Object.assign(document.createElement("p"), { textContent: "Needs a tester account and a registered shop." }));
  }
  for (const tester of data.assignable_shops.length ? data.testers : []) {
    const set = document.createElement("fieldset");
    set.append(Object.assign(document.createElement("legend"), { textContent: tester.username }));
    for (const shop of data.assignable_shops) {
      const label = document.createElement("label");
      const tick = Object.assign(document.createElement("input"), { type: "checkbox", value: shop, checked: tester.shops.includes(shop) });
      tick.onchange = async () => {
        const chosen = [...set.querySelectorAll("input:checked")].map((i) => i.value);
        try { await call(`testers/${encodeURIComponent(tester.id)}/shops`, { shop_ids: chosen }); $("message").textContent = ""; }
        catch (error) { $("message").textContent = error.message; await load(); }
      };
      label.append(tick, ` ${shop}`);
      set.append(label);
    }
    box.append(set);
  }
  return box;
}

function sections(data) {
  const top = [];
  if (data.all_time) {
    const row = document.createElement("div");
    row.className = "figures";
    for (const [name, value] of Object.entries(data.all_time)) {
      const cell = document.createElement("div");
      cell.append(Object.assign(document.createElement("span"), { textContent: name }), Object.assign(document.createElement("b"), { textContent: value }));
      row.append(cell);
    }
    top.push(row);
  }
  if (data.health) top.push(table("Health", ["Check", "Now"], Object.entries(data.health).map(([k, v]) => [k, v === true ? "ok" : v === false ? "not ok" : v]), ""));
  $("overview").replaceChildren(...top);
  const parts = [];
  if (data.computers) parts.push(table("Shop computers", ["Name", "Reachable by phones", "Last seen", "Shop ID"],
    data.computers.map((c) => [c.name, c.connected ? "yes" : "no", when(c.last_seen), c.id]), "No shop computer has registered."));
  if (data.test_shops) parts.push(table("Your test shops", ["Shop ID"], data.test_shops.map((s) => [s]), "No test shop is assigned to you yet."));
  if (data.totals) parts.push(table("Use", ["Period", "Calls", "Errors", "Tokens in / out", "Cost (USD)"],
    data.totals.map((t) => [t.period, t.calls, t.errors, `${t.tokens_in} / ${t.tokens_out}`, t.cost_usd]), ""));
  parts.push(table("Latency, 7 days", ["Kind", "Calls", "Average ms", "95th percentile ms", "Errors"],
    data.latency.map((l) => [l.component, l.calls, l.average_ms, l.p95_ms, l.errors]), "No calls in the last 7 days."));
  parts.push(table("Errors, 7 days", ["When", "Shop ID", "Kind", "Model", "Status", "ms"],
    data.errors.map((e) => [when(e.created_at), e.shop_id, e.component, e.model, e.status, e.total_ms]), "No errors in the last 7 days."));
  if (data.requests) parts.push(table("Latest requests", ["When", "Shop ID", "Kind", "Model", "Status", "Tokens in / out", "ms", "Cost (USD)"],
    data.requests.map((r) => [when(r.created_at), r.shop_id, r.component, r.model, r.status, `${r.input_tokens} / ${r.output_tokens}`, r.total_ms, r.cost_usd]), "No requests in the last 7 days."));
  if (data.testers) parts.push(testers(data));
  $("sections").replaceChildren(...parts);
}

// what needs a person: a failed check, or a business asking for the assistant
function needs(board, data) {
  const items = [];
  for (const [name, value] of Object.entries(board.health ?? {})) {
    if (value === false) items.push({ text: name === "model key set" ? "Model key not set. The assistant cannot answer for any shop." : `${name}: not ok`, bad: true });
  }
  for (const business of data.businesses ?? []) {
    if (business.status === "pending") items.push({ text: `${business.name} asks for the assistant`, business, request: true });
  }
  for (const m of data.messages ?? []) items.push({ text: `Message from ${m.name || "someone"} (${m.contact}): ${m.message.slice(0, 300)}` });
  const box = $("needs");
  box.hidden = false;
  $("title").textContent = items.length ? `${items.length} ${items.length === 1 ? "thing needs" : "things need"} you` : "Nothing needs you right now";
  box.replaceChildren(...items.map((item) => {
    const row = Object.assign(document.createElement("div"), { className: "item" });
    row.append(Object.assign(document.createElement("span"), { textContent: item.text, className: item.bad ? "bad" : "" }));
    if (item.request && data.can_approve) {
      const actions = document.createElement("span");
      for (const [state, label, fill] of [["denied", "Deny", false], ["approved", "Approve", true]]) {
        const button = Object.assign(document.createElement("button"), { textContent: label, className: fill ? "fill" : "" });
        button.setAttribute("aria-label", `${label} ${item.business.name}`);
        button.onclick = async () => {
          try { await call(`shops/${encodeURIComponent(item.business.id)}/access`, { state }); await load(); }
          catch (error) { $("message").textContent = error.message; }
        };
        actions.append(button);
      }
      row.append(actions);
    }
    return row;
  }));
  box.hidden = items.length === 0;
}

// one link per section this account was actually given
function links() {
  const headings = [...$("board").querySelectorAll("h2")].filter((h) => h.offsetParent !== null);
  $("jump").replaceChildren(...headings.map((heading, i) => {
    heading.id = `part-${i}`;
    return Object.assign(document.createElement("a"), { href: `#part-${i}`, textContent: heading.textContent });
  }));
}

async function load() {
  try {
    const [data, board] = [await call("shops"), await call("dashboard")];
    sections(board);
    needs(board, data);
    $("updated").textContent = `· Updated ${new Date().toLocaleString([], { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })}`;
    $("businesses").hidden = !data.can_see_businesses;
    show(true);
    $("who").textContent = `${data.user.username} (${data.user.role})`;
    setTimeout(links, 0);
    $("empty").hidden = !data.can_see_businesses || data.businesses.length > 0;
    $("people").hidden = data.developers.length === 0;
    $("developers").replaceChildren(...data.developers.map((person) => {
      const item = document.createElement("li");
      const button = document.createElement("button");
      button.textContent = person.can_approve ? "Remove right" : "Let approve";
      button.setAttribute("aria-label", `${button.textContent}: ${person.username}`);
      button.onclick = async () => {
        try { await call(`developers/${encodeURIComponent(person.id)}/approver`, { allowed: !person.can_approve }); await load(); }
        catch (error) { $("message").textContent = error.message; }
      };
      item.append(`${person.username}${person.can_approve ? " (may approve) " : " "}`, button);
      return item;
    }));
    $("team").hidden = data.may_create.length === 0;
    const chosen = $("new-role").value;
    $("new-role").replaceChildren(...data.may_create.map((r) => new Option(r.name, r.role)));
    if (chosen) $("new-role").value = chosen;
    $("accounts").replaceChildren(...data.accounts.map((person) => {
      const item = document.createElement("li");
      const button = document.createElement("button");
      button.textContent = person.active ? "Switch off" : "Switch on";
      button.setAttribute("aria-label", `${button.textContent}: ${person.username}`);
      button.onclick = async () => {
        try { await call(`accounts/${encodeURIComponent(person.id)}/active`, { active: !person.active }); await load(); }
        catch (error) { $("message").textContent = error.message; }
      };
      item.append(`${person.username}, ${person.role}${person.active ? " " : " (off) "}`, button);
      return item;
    }));
    const line = (values, className) => {
      const row = document.createElement("tr");
      if (className) row.className = className;
      for (const value of values) row.insertCell().textContent = value;
      return row;
    };
    const figures = (x) => [x.calls, `${x.tokens_in} / ${x.tokens_out}`, Number(x.cost_usd).toFixed(4)];
    $("shops").replaceChildren(...data.businesses.flatMap((business) => {
      const row = line([business.name, business.status.replace("_", " "), ...figures(business.total)], "business");
      const cell = row.insertCell();
      if (data.can_approve) {
        // approving and denying are shown once, in "needs you", and only for a real request
        const choices = business.status === "approved" ? [["revoked", "Revoke"]] : [];
        for (const [state, label] of choices) {
          const button = document.createElement("button");
          button.textContent = label;
          button.setAttribute("aria-label", `${label} ${business.name}`);
          button.onclick = async () => {
            try { await call(`shops/${encodeURIComponent(business.id)}/access`, { state }); await load(); }
            catch (error) { $("message").textContent = error.message; }
          };
          cell.append(button);
        }
      }
      // each shop's own share of the bill, when the business has more than one
      const branches = business.shops.length < 2 ? [] : business.shops.map((shop) => {
        const detail = line([shop.name + (shop.main ? " (main shop)" : ""),
          shop.allowed ? "follows business" : "switched off by owner", ...figures(shop)], "branch");
        detail.insertCell();
        return detail;
      });
      return [row, ...branches];
    }));
  } catch (error) {
    show(false, error.status === 401 ? "" : error.message);
  }
}

$("login").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await call("login", { username: $("username").value, password: $("password").value });
    $("password").value = "";
    await load();
  } catch (error) {
    $("message").textContent = error.message;
  }
});
$("create").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await call("accounts", { username: $("new-name").value, password: $("new-password").value, role: $("new-role").value });
    $("create").reset();
    await load();
  } catch (error) {
    $("message").textContent = error.message;
  }
});
$("add-account").onclick = () => { $("create").hidden = !$("create").hidden; };
$("refresh").onclick = load;
$("logout").onclick = async () => { await call("logout", {}).catch(() => {}); show(false); };
load();

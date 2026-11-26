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

async function load() {
  try {
    const data = await call("shops");
    show(true);
    $("who").textContent = `${data.user.username} (${data.user.role})`;
    $("empty").hidden = data.shops.length > 0;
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
    $("shops").replaceChildren(...data.shops.map((shop) => {
      const row = document.createElement("tr");
      for (const value of [shop.name, shop.status.replace("_", " "), shop.calls,
        `${shop.tokens_in} / ${shop.tokens_out}`, Number(shop.cost_usd).toFixed(4)]) {
        row.insertCell().textContent = value;
      }
      const cell = row.insertCell();
      if (data.can_approve) {
        const choices = shop.status === "approved" ? [["revoked", "Revoke"]] : [["approved", "Approve"], ["denied", "Deny"]];
        for (const [state, label] of choices) {
          const button = document.createElement("button");
          button.textContent = label;
          button.setAttribute("aria-label", `${label} ${shop.name}`);
          button.onclick = async () => {
            try { await call(`shops/${encodeURIComponent(shop.id)}/access`, { state }); await load(); }
            catch (error) { $("message").textContent = error.message; }
          };
          cell.append(button);
        }
      }
      return row;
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
$("refresh").onclick = load;
$("logout").onclick = async () => { await call("logout", {}).catch(() => {}); show(false); };
load();

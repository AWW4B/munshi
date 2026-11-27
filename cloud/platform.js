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
    $("empty").hidden = data.businesses.length > 0;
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
        const choices = business.status === "approved" ? [["revoked", "Revoke"]] : [["approved", "Approve"], ["denied", "Deny"]];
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
$("refresh").onclick = load;
$("logout").onclick = async () => { await call("logout", {}).catch(() => {}); show(false); };
load();

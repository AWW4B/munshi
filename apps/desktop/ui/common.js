// Small helpers shared by the pages that ship inside Munshi Desktop. Text reaches the page only as text nodes, never as markup.
const { invoke } = window.__TAURI__.core;

export { invoke };

export function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (v === true) el.setAttribute(k, "");
    else if (v !== false && v != null) el.setAttribute(k, v);
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  return el;
}

export function toast(message, bad = false) {
  const t = h("div", { class: "toast", role: "status" }, message);
  if (bad) t.classList.add("error");
  document.body.append(t);
  setTimeout(() => t.remove(), 5000);
}

/** The shop server's state as the shell knows it: {running, starting, info: {local_port, secret, ...}, error}. */
export const hubStatus = () => invoke("hub_status");

/** Call the shop server's /local API (device management). Only these bundled pages hold the per-start secret. */
export async function hubCall(info, path, method = "GET", body) {
  let response;
  try {
    response = await fetch(`http://127.0.0.1:${info.local_port}${path}`, {
      method, headers: { Authorization: `Bearer ${info.secret}`, "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error("The shop server is not answering. It may be restarting; try again in a moment.");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw Object.assign(new Error(data.error || `Request failed (${response.status})`), { code: data.code, status: response.status });
  return data;
}

export function ago(seconds) {
  if (!seconds) return "never";
  const s = Math.max(0, Date.now() / 1000 - seconds);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return new Date(seconds * 1000).toLocaleDateString();
}

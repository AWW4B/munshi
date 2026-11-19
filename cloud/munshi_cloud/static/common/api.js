// JSON API client. One factory so the shop app and the staff console keep separate sessions.
export class ApiError extends Error {
  constructor(status, message, json = false) { super(message); this.status = status; this.json = json; }
}

/**
 * "This feature is not available" means one of two things, and only these two:
 *   - the server has no such route: 404 or 405 with a body that is not our JSON error shape (the router's plain-text reply);
 *   - the server has the route but the feature is not configured (for example no AI model): 501.
 * A 404 that carries our JSON {"error"} is a real answer ("customer not found") and must never make the app switch to sample data.
 */
export const isUnavailable = (error) => error instanceof ApiError && (error.status === 501 || ([404, 405].includes(error.status) && !error.json));
export const isOffline = (error) => error instanceof ApiError && (error.status === 503 || error.status === 502);

function tokenStore(storage, key) {
  return {
    get() { try { return storage.getItem(key); } catch { return null; } },
    set(value) { try { value ? storage.setItem(key, value) : storage.removeItem(key); } catch { /* storage unavailable */ } },
  };
}

/** A random id: one per user action, so a retried save is recognised by the server and recorded once. */
export function newId() {
  if (globalThis.crypto?.randomUUID) return crypto.randomUUID().replace(/-/g, "");
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

/** This window's id. Change hints carry it, so a device does not refresh for its own changes. */
export const CLIENT_ID = newId().slice(0, 16);
const RETRY_DELAYS = [700, 2000];
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export function createClient({ storage, key }) {
  const token = tokenStore(storage, key);

  async function request(method, path, body) {
    const headers = { Accept: "application/json", "X-Munshi-Client": CLIENT_ID };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (token.get()) headers.Authorization = `Bearer ${token.get()}`;
    // Every save carries an idempotency key. If the connection drops (a phone on shop Wi-Fi), the same request is sent again with
    // the same key, and the server records it once however many copies arrive.
    const key = method === "POST" && path !== "/api/auth/login" ? newId() : null;
    if (key) headers["Idempotency-Key"] = key;
    let response;
    for (let attempt = 0; ; attempt++) {
      try {
        response = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
      } catch {
        if (key && attempt < RETRY_DELAYS.length) { await wait(RETRY_DELAYS[attempt]); continue; }
        throw new ApiError(0, "You appear to be offline.");
      }
      // 409 for this key: the first copy is still being saved. Wait, then ask again for its result.
      if (key && response.status === 409 && attempt < RETRY_DELAYS.length) {
        const peek = await response.clone().json().catch(() => ({}));
        if ((peek.error || "").startsWith("This request is still being saved")) { await wait(RETRY_DELAYS[attempt]); continue; }
      }
      break;
    }
    const type = response.headers.get("content-type") || "";
    const data = type.includes("json") ? await response.json().catch(() => ({})) : {};
    if (response.status === 401 && path !== "/api/auth/login" && path !== "/api/auth/link/claim") {      // a refused sign-in is an answer, not an expired session
      token.set(null);
      window.dispatchEvent(new CustomEvent("munshi:unauthorized"));
    }
    if (!response.ok) throw new ApiError(response.status, data.error || `Request failed (${response.status})`, type.includes("json"));
    return data;
  }

  const authHeader = () => (token.get() ? { Authorization: `Bearer ${token.get()}` } : {});

  /** Multipart upload of one file. The size is checked before sending, so a huge file fails at once instead of after a long upload. */
  async function upload(path, file, { field = "file", maxBytes = 5 * 1024 * 1024 } = {}) {
    if (file.size > maxBytes) throw new ApiError(413, `That file is too large (the limit is ${Math.round(maxBytes / 1048576)} MB).`, true);
    const form = new FormData();
    form.append(field, file, file.name || "upload");
    let response;
    try {
      response = await fetch(path, { method: "POST", headers: { Accept: "application/json", ...authHeader() }, body: form });
    } catch {
      throw new ApiError(0, "You appear to be offline.");
    }
    const type = response.headers.get("content-type") || "";
    const data = type.includes("json") ? await response.json().catch(() => ({})) : {};
    if (response.status === 401) { token.set(null); window.dispatchEvent(new CustomEvent("munshi:unauthorized")); }
    if (!response.ok) throw new ApiError(response.status, data.error || `Request failed (${response.status})`, type.includes("json"));
    return data;
  }

  /** POST a JSON body and return the response as a Blob (spoken answers). */
  async function blob(path, body) {
    let response;
    try {
      response = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json", ...authHeader() }, body: JSON.stringify(body) });
    } catch {
      throw new ApiError(0, "You appear to be offline.");
    }
    if (response.status === 401) { token.set(null); window.dispatchEvent(new CustomEvent("munshi:unauthorized")); }
    if (!response.ok) {
      const data = (response.headers.get("content-type") || "").includes("json") ? await response.json().catch(() => ({})) : {};
      throw new ApiError(response.status, data.error || `Request failed (${response.status})`, Boolean(data.error));
    }
    return response.blob();
  }

  /**
   * Hints from the server that something changed on another device (GET /api/events, Server-Sent Events read with fetch so the
   * session token travels in a header, never in a URL). Reconnects by itself; returns a function that stops it.
   */
  function events(onChange) {
    let stopped = false;
    let controller = null;
    let delay = 1000;
    (async function run() {
      let connectedBefore = false;
      while (!stopped && token.get()) {
        controller = new AbortController();
        try {
          const response = await fetch("/api/events", { headers: { Accept: "text/event-stream", Authorization: `Bearer ${token.get()}` }, signal: controller.signal });
          if ([401, 403, 404, 405].includes(response.status)) return;      // signed out, or a server without change hints
          if (!response.ok || !response.body) throw new Error("no stream");
          if (connectedBefore) onChange({ type: "changed", topic: "reconnected" });     // something may have changed while we were away
          connectedBefore = true;
          delay = 1000;
          const reader = response.body.getReader();
          const decoder = new TextDecoder();
          let buffer = "";
          for (;;) {
            const { value, done } = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, { stream: true });
            let cut;
            while ((cut = buffer.indexOf("\n\n")) >= 0) {
              const block = buffer.slice(0, cut);
              buffer = buffer.slice(cut + 2);
              const data = block.split("\n").find((line) => line.startsWith("data:"));
              if (!block.startsWith("event: changed") || !data) continue;
              try {
                const event = JSON.parse(data.slice(5));
                if (event.by !== CLIENT_ID) onChange(event);
              } catch { /* not a change hint */ }
            }
          }
        } catch { /* dropped: try again below */ }
        if (stopped) return;
        await wait(delay);
        delay = Math.min(delay * 2, 30000);
      }
    })();
    return () => { stopped = true; controller?.abort(); };
  }

  return {
    token,
    events,
    get: (path) => request("GET", path),
    post: (path, body = {}) => request("POST", path, body),
    upload,
    blob,
    // allowedRoles: the roles this client is for (the staff console passes ["staff", "admin"]). Any other account is refused with the
    // same answer as a wrong password, its fresh session is ended on the server, and its token is never stored.
    login: async (username, password, { allowedRoles } = {}) => {
      const data = await request("POST", "/api/auth/login", { username, password });
      if (allowedRoles && !allowedRoles.includes(data.user?.role)) {
        try { await fetch("/api/auth/logout", { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${data.token}` }, body: "{}" }); } catch { /* the session expires by itself */ }
        throw new ApiError(401, "Wrong username or password.", true);
      }
      token.set(data.token);
      return data.user;
    },
    logout: async () => {
      try { await request("POST", "/api/auth/logout", {}); } catch { /* already gone */ }
      token.set(null);
    },
  };
}

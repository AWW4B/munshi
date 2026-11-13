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

export function createClient({ storage, key }) {
  const token = tokenStore(storage, key);

  async function request(method, path, body) {
    const headers = { Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (token.get()) headers.Authorization = `Bearer ${token.get()}`;
    let response;
    try {
      response = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
    } catch {
      throw new ApiError(0, "You appear to be offline.");
    }
    const type = response.headers.get("content-type") || "";
    const data = type.includes("json") ? await response.json().catch(() => ({})) : {};
    if (response.status === 401 && path !== "/api/auth/login") {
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

  return {
    token,
    get: (path) => request("GET", path),
    post: (path, body = {}) => request("POST", path, body),
    upload,
    blob,
    login: async (username, password) => {
      const data = await request("POST", "/api/auth/login", { username, password });
      token.set(data.token);
      return data.user;
    },
    logout: async () => {
      try { await request("POST", "/api/auth/logout", {}); } catch { /* already gone */ }
      token.set(null);
    },
  };
}

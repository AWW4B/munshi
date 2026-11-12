// JSON API client. One factory so the shop app and the staff console keep separate sessions.
export class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

/** 404 / 405 / 501 mean "this endpoint is not built yet"; callers fall back to sample data for those only. */
export const isUnavailable = (error) => error instanceof ApiError && [404, 405, 501].includes(error.status);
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
    if (!response.ok) throw new ApiError(response.status, data.error || `Request failed (${response.status})`);
    return data;
  }

  return {
    token,
    get: (path) => request("GET", path),
    post: (path, body = {}) => request("POST", path, body),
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

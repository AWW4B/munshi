// Shared by the phone app and the admin dashboard.

export function el(tag, text, attrs = {}) {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = text;
  Object.assign(node, attrs);
  return node;
}

// A token kept in Web Storage. Storage can be unavailable (private mode), so every access is guarded.
export function tokenStore(storage, key) {
  return {
    get() { try { return storage.getItem(key); } catch { return null; } },
    set(value) { try { value ? storage.setItem(key, value) : storage.removeItem(key); } catch { /* unavailable */ } },
  };
}

// JSON API client. GET without a body, POST with one. Calls onUnauthorized on a 401 (except for login itself).
export function createApi(token, onUnauthorized) {
  return async function api(path, body) {
    const headers = { "Content-Type": "application/json" };
    if (token.get()) headers.Authorization = `Bearer ${token.get()}`;
    const response = await fetch(path, { method: body ? "POST" : "GET", headers, body: body ? JSON.stringify(body) : undefined });
    const data = await response.json().catch(() => ({}));
    if (response.status === 401 && path !== "/api/auth/login") { token.set(null); onUnauthorized(); }
    if (!response.ok) throw new Error(data.error || `Request failed (${response.status})`);
    return data;
  };
}

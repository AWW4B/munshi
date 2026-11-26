/**
 * Low-level HTTP client for the UniversaPOS API.
 *
 * Authentication uses the session cookie set by the server on login
 * (HttpOnly — JavaScript can never read the token). Same-origin requests
 * include cookies automatically, so no Authorization header is needed here.
 *
 * Responsibilities:
 *  - normalise error payloads into `ApiError`
 *  - centrally handle 401 (session expiry) via a registered callback
 */

export class ApiError extends Error {
  constructor(status, message, payload = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.payload = payload; // full response body (e.g. 409 shop list)
  }
}

let handleUnauthorized = null;

/** Super admin "act as tenant": restore the saved scope before the first request. */
let actingBusinessId =
  Number(globalThis.localStorage?.getItem("actingBusiness")) || null;

/** Set/clear the acting tenant (super admin only effect). Pass null to reset. */
export function setActingBusiness(id) {
  actingBusinessId = id;
}

let agentActing = false;

/** Marks requests made while the assistant drives the screens; the server limits them. */
export function setAgentActing(on) {
  agentActing = on;
}

/** Register the callback invoked when the API rejects the session (401). */
export function setUnauthorizedHandler(fn) {
  handleUnauthorized = fn;
}

/**
 * Perform an API request.
 *
 * @param {string} method HTTP method
 * @param {string} path   API path, e.g. "/api/products"
 * @param {object} [options]
 * @param {unknown} [options.body]        JSON-serialisable payload (or FormData, passed through)
 * @param {AbortSignal} [options.signal]  abort signal for cancellation
 * @param {boolean} [options.raw]         return the response as a Blob instead of JSON
 * @returns {Promise<any>} parsed response body
 */
export async function request(method, path, { body, signal, raw } = {}) {
  const headers = {};
  if (body !== undefined && !(body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
  }
  if (agentActing) headers["X-Agent-Action"] = "1";
  if (actingBusinessId) {
    headers["X-Acting-Business"] = String(actingBusinessId);
  }

  let response;
  try {
    response = await fetch(path, {
      method,
      headers,
      signal,
      body:
        body === undefined
          ? undefined
          : body instanceof FormData
            ? body
            : JSON.stringify(body),
    });
  } catch (err) {
    if (err?.name === "AbortError") throw err;
    throw new ApiError(0, "Cannot reach the server. Is the POS running?");
  }

  // A rejected password is not an expired session: the sign-in and the
  // anonymous /api/auth/me probe must surface the server's own reason (e.g.
  // "This is an AI-only Agent account…"), not a fake logout message.
  const isAuthCall =
    path === "/api/auth/me" || path === "/api/auth/login" || path === "/api/auth/signup";

  if (response.status === 401 && handleUnauthorized && !isAuthCall) {
    handleUnauthorized();
    throw new ApiError(401, "Your session has expired. Please sign in again.");
  }

  if (raw) {
    if (!response.ok) throw new ApiError(response.status, `Request failed (${response.status})`);
    return response.blob();
  }

  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail =
      typeof payload?.detail === "string"
        ? payload.detail
        : typeof payload?.detail?.message === "string"
          ? payload.detail.message
          : `Request failed (${response.status})`;
    throw new ApiError(response.status, detail, payload);
  }
  return payload;
}

export const api = {
  get: (path, options) => request("GET", path, options),
  post: (path, body, options) => request("POST", path, { ...options, body }),
  put: (path, body, options) => request("PUT", path, { ...options, body }),
  patch: (path, body, options) => request("PATCH", path, { ...options, body }),
  delete: (path, options) => request("DELETE", path, options),
};

/** Build a query string from a plain object, skipping empty values. */
export function buildQuery(params = {}) {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, value);
    }
  }
  const qs = search.toString();
  return qs ? `?${qs}` : "";
}

// The staff console's login: an account that is not staff or admin is refused exactly like a wrong password, and its token is never kept.
import test from "node:test";
import assert from "node:assert/strict";

globalThis.window = { dispatchEvent() {} };
const { ApiError, createClient } = await import("../../cloud/munshi_cloud/static/common/api.js");

const OPERATORS = ["staff", "admin"];

function memoryStorage() {
  const items = new Map();
  return { getItem: (k) => (items.has(k) ? items.get(k) : null), setItem: (k, v) => items.set(k, String(v)), removeItem: (k) => items.delete(k), items };
}

function serverFor(role, { wrongPassword = false } = {}) {
  const calls = [];
  globalThis.fetch = async (url, options = {}) => {
    calls.push({ url, method: options.method, authorization: options.headers?.Authorization });
    const reply = (status, body) => ({ status, ok: status < 400, headers: { get: () => "application/json" }, json: async () => body });
    if (url === "/api/auth/login") return wrongPassword ? reply(401, { error: "Wrong username or password." }) : reply(200, { token: `token-of-${role}`, user: { username: "x", role } });
    if (url === "/api/auth/logout") return reply(200, { ok: true });
    return reply(404, { error: "no" });
  };
  return calls;
}

for (const role of OPERATORS) {
  test(`${role} gets in and its token is kept`, async () => {
    const calls = serverFor(role);
    const storage = memoryStorage();
    const api = createClient({ storage, key: "k" });
    const user = await api.login("x", "pw", { allowedRoles: OPERATORS });
    assert.equal(user.role, role);
    assert.equal(storage.getItem("k"), `token-of-${role}`);
    assert.equal(calls.filter((c) => c.url === "/api/auth/logout").length, 0);
  });
}

for (const role of ["owner", "accountant", "salesman", "viewer", "dev_admin", "anything-else"]) {
  test(`${role} is refused like a wrong password, ends its session, and no token is stored`, async () => {
    const calls = serverFor(role);
    const storage = memoryStorage();
    const api = createClient({ storage, key: "k" });
    await assert.rejects(() => api.login("x", "pw", { allowedRoles: OPERATORS }), (error) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.status, 401);
      assert.equal(error.message, "Wrong username or password.");
      return true;
    });
    assert.equal(storage.items.size, 0, "nothing was ever written to storage");
    const logout = calls.find((c) => c.url === "/api/auth/logout");
    assert.ok(logout, "the session the server just opened is ended");
    assert.equal(logout.authorization, `Bearer token-of-${role}`);
  });
}

test("a real wrong password gives the same status and the same words", async () => {
  serverFor("staff", { wrongPassword: true });
  const api = createClient({ storage: memoryStorage(), key: "k" });
  await assert.rejects(() => api.login("x", "bad", { allowedRoles: OPERATORS }), (error) => error.status === 401 && error.message === "Wrong username or password.");
});

test("the shop app's login (no role list) is unchanged: any account may sign in there", async () => {
  serverFor("owner");
  const storage = memoryStorage();
  const api = createClient({ storage, key: "k" });
  assert.equal((await api.login("x", "pw")).role, "owner");
  assert.equal(storage.getItem("k"), "token-of-owner");
});

// A quick-login code that is refused (expired, used) is an answer on the sign-in screen, not an expired session: the 401 handler would
// otherwise redraw the screen, find the code in the address again, and loop.
test("a refused quick-login code does not fire the session-expired handler", async () => {
  const fired = [];
  globalThis.window = { dispatchEvent: (event) => fired.push(event.type) };
  globalThis.fetch = async () => ({ status: 401, ok: false, headers: { get: () => "application/json" }, json: async () => ({ error: "This code has expired or was already used." }) });
  const api = createClient({ storage: memoryStorage(), key: "k" });
  await assert.rejects(() => api.post("/api/auth/link/claim", { code: "x" }), (error) => error.status === 401);
  assert.deepEqual(fired, []);
  await assert.rejects(() => api.get("/api/me"), (error) => error.status === 401);
  assert.deepEqual(fired, ["munshi:unauthorized"]);                       // a real expired session still does
});

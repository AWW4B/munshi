// Which app is this page in, and who may register there. The signals are the runtimes' own; see static/common/client.js.
import test from "node:test";
import assert from "node:assert/strict";
import { canRegister, clientKind } from "../../cloud/munshi_cloud/static/common/client.js";

const browser = { navigator: { userAgent: "Mozilla/5.0 (Windows NT 10.0) Chrome/130" } };

test("the desktop app (Tauri) is recognised by its injected runtime", () => {
  assert.equal(clientKind({ ...browser, __TAURI_INTERNALS__: {} }), "desktop");
  assert.equal(clientKind({ ...browser, __TAURI__: {} }), "desktop");
});

test("the phone app (Capacitor) is recognised by the bridge, or by the user agent when the bridge is missing", () => {
  assert.equal(clientKind({ ...browser, Capacitor: { isNativePlatform: () => true } }), "mobile");
  assert.equal(clientKind({ navigator: { userAgent: "Mozilla/5.0 (Linux; Android 14) Chrome/130 MunshiMobile/1" } }), "mobile");
});

test("a plain browser, a Capacitor web preview and an unknown page are 'browser'", () => {
  assert.equal(clientKind(browser), "browser");
  assert.equal(clientKind({ ...browser, Capacitor: { isNativePlatform: () => false } }), "browser");
  assert.equal(clientKind({}), "browser");
});

test("registration is offered in the desktop app and nowhere else", () => {
  assert.equal(canRegister({ ...browser, __TAURI_INTERNALS__: {} }), true);
  assert.equal(canRegister({ ...browser, Capacitor: { isNativePlatform: () => true } }), false);
  assert.equal(canRegister({ navigator: { userAgent: "MunshiMobile/1" } }), false);
  assert.equal(canRegister(browser), false);
  assert.equal(canRegister({}), false);
});

test("if both signals were somehow present the phone wins: a phone never registers", () => {
  assert.equal(canRegister({ ...browser, __TAURI_INTERNALS__: {}, Capacitor: { isNativePlatform: () => true } }), false);
});

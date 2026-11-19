// Which Munshi app is this page running in? The desktop app, the phone app and the staff console all load the same web UI, so the UI
// has to ask. The answer comes from the runtime the app is wrapped in, never from anything the user types:
//
//   desktop   Tauri injects window.__TAURI_INTERNALS__ (and window.__TAURI__, because withGlobalTauri is on) into the pages it opens
//   mobile    Capacitor injects window.Capacitor and reports isNativePlatform(); the Android shell also appends "MunshiMobile/" to the
//             user agent (capacitor.config.json: android.appendUserAgent), which survives even if the bridge is not injected
//   browser   everything else, including the website in a plain browser and a browser on the shop computer
//
// THIS IS A UI RULE, NOT A SECURITY BOUNDARY. A browser's developer tools can fake any of these signals, and POST /api/auth/signup is
// answered to anyone who knows the server's address. What it does is stop the product offering registration where it should not be
// offered. Enforcing "only the desktop app may register" needs the server to ask the caller for a credential only the desktop holds.
export function clientKind(win = globalThis) {
  if (win.Capacitor?.isNativePlatform?.()) return "mobile";
  if (win.__TAURI_INTERNALS__ || win.__TAURI__) return "desktop";
  if (/MunshiMobile\//.test(win.navigator?.userAgent || "")) return "mobile";
  return "browser";
}

/** Registration (a new shop account, or joining a shop with an invitation code) is offered in the desktop app only. */
export const canRegister = (win = globalThis) => clientKind(win) === "desktop";

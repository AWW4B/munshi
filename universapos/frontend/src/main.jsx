import React from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider } from "react-router-dom";
// Resolved per build in vite.config.js: website routes, or the desktop POS.
import { router } from "@router";
import { AuthProvider } from "./context/AuthContext";
import { SettingsProvider } from "./context/SettingsContext";
import { ToastProvider } from "./context/ToastContext";
import { ConfirmProvider } from "./context/ConfirmContext";
import { ErrorBoundary } from "./components/ui/ErrorBoundary";
import "./styles/global.css";

// The website keeps its heavy parts on the visitor's device (public/sw.js); the desktop app needs no such thing.
if (import.meta.env.PROD && import.meta.env.MODE !== "desktop" && "serviceWorker" in navigator) {
  window.addEventListener("load", () => { navigator.serviceWorker.register("/sw.js").catch(() => {}); });
}

// A new build replaces hashed chunk files. A tab that is still holding the
// previous build's index asks for files that no longer exist and React Router
// throws "Failed to fetch dynamically imported module". Reload once to pick
// up the fresh build (guarded so we can never enter a reload loop).
window.addEventListener("vite:preloadError", () => {
  const key = "chunkRecoveryAt";
  const last = Number(sessionStorage.getItem(key) || 0);
  if (Date.now() - last < 10000) return;
  sessionStorage.setItem(key, String(Date.now()));
  window.location.reload();
});

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <ErrorBoundary>
      <AuthProvider>
        <SettingsProvider>
          <ToastProvider>
            <ConfirmProvider>
              <RouterProvider router={router} />
            </ConfirmProvider>
          </ToastProvider>
        </SettingsProvider>
      </AuthProvider>
    </ErrorBoundary>
  </React.StrictMode>,
);

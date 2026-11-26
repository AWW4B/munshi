import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

/**
 * Dev server proxies API calls to the FastAPI backend so the SPA can be
 * developed with hot reload while the backend runs separately.
 *
 * `npm run build` emits a static bundle to `dist/`, which FastAPI serves
 * in production (see app/main.py).
 */
const file = (path) => fileURLToPath(new URL(path, import.meta.url));

// `--mode desktop` builds the POS for the Tauri app; the default build is the website.
export default defineConfig(({ mode }) => ({
  plugins: [react()],
  resolve: {
    alias: { "@router": file(`./src/app/router.${mode === "desktop" ? "desktop" : "web"}.jsx`) },
  },
  // public/ holds the installer the website serves; the app must not embed it.
  publicDir: mode === "desktop" ? false : "public",
  define: {
    __INSTALLER__: existsSync(file("./public/downloads/UniversaPOS-setup.exe")),
  },
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8600",
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: "dist",
    sourcemap: false,
    chunkSizeWarningLimit: 700,
  },
}));

import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

/**
 * Dev server proxies API calls to the FastAPI backend so the SPA can be
 * developed with hot reload while the backend runs separately.
 *
 * `npm run build` emits a static bundle to `dist/`, which FastAPI serves
 * in production (see app/main.py).
 */
export default defineConfig({
  plugins: [react()],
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
});

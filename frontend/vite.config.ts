import path from "node:path";

import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const DJANGO_BACKEND = process.env.VITE_BACKEND_URL || "http://localhost:8000";

// Vite proxies same-origin paths to Django so the browser sees the SPA and
// the API on the same origin during dev. That makes session cookies + CSRF
// work without CORS gymnastics. In prod the SPA is served by Django itself
// from `backend/static/spa/`.
export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  server: {
    port: 5173,
    proxy: {
      "/api": { target: DJANGO_BACKEND, changeOrigin: true },
      "/login": { target: DJANGO_BACKEND, changeOrigin: true },
      "/logout": { target: DJANGO_BACKEND, changeOrigin: true },
    },
  },
  test: {
    environment: "happy-dom",
    globals: true,
    setupFiles: ["./src/test-setup.ts"],
  },
});

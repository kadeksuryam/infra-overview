import path from "node:path";

import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";

const DJANGO_BACKEND = process.env.VITE_BACKEND_URL || "http://localhost:8000";

/**
 * Exposes /__vite_health — 200 {"status":"ok"} or 500 {"status":"error",...}.
 * Required by the service-handler platform for dev-session health checks.
 */
function viteHealthPlugin(): Plugin {
  let lastError: { message: string; file?: string } | null = null;

  return {
    name: "vite-health",
    configureServer(server) {
      const origSend = server.ws.send.bind(server.ws);
      server.ws.send = function (payload: unknown, ...args: unknown[]) {
        if (payload && typeof payload === "object") {
          const p = payload as { type?: string; err?: { message?: string; id?: string } };
          if (p.type === "error") {
            lastError = { message: p.err?.message || "Unknown error", file: p.err?.id };
          } else if (p.type === "update") {
            lastError = null;
          }
        }
        return (origSend as Function)(payload, ...args);
      };

      const origLogError = server.config.logger.error.bind(server.config.logger);
      server.config.logger.error = function (msg: string, options?: unknown) {
        if (typeof msg === "string" && msg.includes("Pre-transform error")) {
          const fileMatch = msg.match(/\(([^)]+)\)/);
          lastError = {
            message: msg.replace(/\x1b\[[0-9;]*m/g, "").trim(),
            file: fileMatch?.[1],
          };
        }
        return origLogError(msg, options);
      };

      server.middlewares.use((req, res, next) => {
        if (req.url !== "/__vite_health") return next();
        res.setHeader("Content-Type", "application/json");
        if (lastError) {
          res.writeHead(500);
          res.end(JSON.stringify({ status: "error", error: lastError }));
        } else {
          res.writeHead(200);
          res.end(JSON.stringify({ status: "ok" }));
        }
      });
    },
  };
}

export default defineConfig({
  plugins: [react(), viteHealthPlugin()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  server: {
    port: 3000,
    allowedHosts: process.env.ALLOWED_HOSTS
      ? process.env.ALLOWED_HOSTS.split(",")
      : true,
    proxy: {
      "/api": { target: DJANGO_BACKEND, changeOrigin: true },
      "/login": { target: DJANGO_BACKEND, changeOrigin: true },
      "/logout": { target: DJANGO_BACKEND, changeOrigin: true },
    },
    warmup: {
      clientFiles: ["./src/**/*.{ts,tsx}"],
    },
  },
  test: {
    environment: "happy-dom",
    globals: true,
    setupFiles: ["./src/test-setup.ts"],
  },
});

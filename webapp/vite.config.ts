import { fileURLToPath } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The Mini App is served from the site root by OpenLiteSpeed; /api is proxied to FastAPI.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: { "/api": process.env.API_PROXY ?? "http://127.0.0.1:8030" },
  },
  preview: {
    host: "127.0.0.1",
    port: 4173,
    proxy: { "/api": process.env.API_PROXY ?? "http://127.0.0.1:8030" },
  },
  build: {
    target: "es2020",
    sourcemap: false,
    chunkSizeWarningLimit: 600,
  },
  test: { environment: "jsdom", globals: false, include: ["src/**/*.test.{ts,tsx}"] },
});

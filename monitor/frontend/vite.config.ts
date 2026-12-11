import { defineConfig } from "vite";
import { fileURLToPath } from "node:url";
export default defineConfig({
  root: fileURLToPath(new URL(".", import.meta.url)),
  server: {
    port: 5174,
    strictPort: true,
    proxy: {
      "/api": "http://127.0.0.1:8002",
      "/ws": { target: "ws://127.0.0.1:8002", ws: true },
    },
  },
  build: { outDir: "dist" },
});

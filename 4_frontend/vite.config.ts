import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const apiProxy = {
  "/api/m1": {
    target: "http://127.0.0.1:8001",
    changeOrigin: true,
    rewrite: (p: string) => p.replace(/^\/api\/m1/, ""),
  },
  "/api/m2": {
    target: "http://127.0.0.1:8002",
    changeOrigin: true,
    rewrite: (p: string) => p.replace(/^\/api\/m2/, ""),
  },
  "/api/m3": {
    target: "http://127.0.0.1:8003",
    changeOrigin: true,
    rewrite: (p: string) => p.replace(/^\/api\/m3/, ""),
  },
};

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    allowedHosts: true,
    proxy: apiProxy,
  },
  preview: {
    host: "127.0.0.1",
    port: 5173,
    allowedHosts: true,
    proxy: apiProxy,
  },
});

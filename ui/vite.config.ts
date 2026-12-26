import path from "node:path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const SETTINGER = "http://127.0.0.1:7070";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": path.resolve(import.meta.dirname, "src") } },
  build: { outDir: "../dist", emptyOutDir: true },
  server: { host: "127.0.0.1", proxy: { "/api": { target: SETTINGER, changeOrigin: true, headers: { origin: SETTINGER } } } },
});

import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  // dev: `make dev-api` runs the backend on 8765
  server: { proxy: { "/api": "http://127.0.0.1:8765" } },
  // prod: the Python package serves the built UI
  build: { outDir: "../src/scholarflow/static", emptyOutDir: true },
});

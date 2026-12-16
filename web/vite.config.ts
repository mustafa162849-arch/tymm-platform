import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

const api = process.env.TYMM_API ?? "http://127.0.0.1:8000";
const prefixes = ["/learners", "/curriculum", "/healthz", "/editor", "/guardians"];

export default defineConfig({
  base: "/app/",
  plugins: [react()],
  server: { proxy: Object.fromEntries(prefixes.map((p) => [p, { target: api, changeOrigin: false }])) },
  build: { outDir: "dist", sourcemap: true, target: "es2022" },
  test: { environment: "jsdom", include: ["src/**/*.test.tsx", "src/**/*.test.ts"], restoreMocks: true, setupFiles: ["src/test-setup.ts"] },
});

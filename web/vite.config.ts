import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const envBase =
  (
    globalThis as {
      process?: { env?: Record<string, string | undefined> };
    }
  ).process?.env?.VITE_BASE ?? "/";

export default defineConfig({
  base: envBase,
  plugins: [react()],
  server: {
    proxy: {
      "/api": "http://127.0.0.1:8000",
    },
  },
});

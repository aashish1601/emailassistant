import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

const backendUrl = process.env.VITE_BACKEND_URL || "http://127.0.0.1:8000";

export default defineConfig({
  base: "./",
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      "/emails": backendUrl,
      "/ask": backendUrl,
      "/search": backendUrl,
      "/sync-excel": backendUrl,
      "/ingest-emails": backendUrl,
    },
  },
});

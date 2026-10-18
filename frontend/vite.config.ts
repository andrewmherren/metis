import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    // Same-origin /api calls in dev; the backend service is reachable by name inside compose.
    proxy: {
      "/api": process.env.API_PROXY_TARGET ?? "http://localhost:8000",
    },
    // File events don't cross Windows bind mounts into the container.
    watch: { usePolling: true },
    // The e2e container reaches the dev server by its compose service name.
    allowedHosts: ["frontend", "frontend-e2e"],
  },
});

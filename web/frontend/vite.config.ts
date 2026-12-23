import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    // Loopback development only; preserve Host and Origin for State admission.
    proxy: {
      "/api/v1": { target: "http://127.0.0.1:8000", changeOrigin: false },
      "/ws/v1/state": { target: "ws://127.0.0.1:8000", ws: true, changeOrigin: false },
    },
  },
});

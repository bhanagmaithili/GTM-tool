import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { fileURLToPath } from "node:url";

// The Chrome extension's side panel, built from the same components as the CRM. extension/build.mjs runs this with
// the target's addresses in VITE_API_URL and VITE_CRM_URL, then bundles the background and page scripts.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  base: "/",
  // The CRM's public files (its service worker, the data room page) don't belong in the extension.
  publicDir: false,
  build: {
    outDir: process.env.EXTENSION_OUT ?? "dist-extension/local",
    emptyOutDir: true,
    rollupOptions: { input: { panel: fileURLToPath(new URL("./extension/panel.html", import.meta.url)) } },
  },
});

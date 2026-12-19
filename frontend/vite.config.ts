import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { VitePWA } from "vite-plugin-pwa";

export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      // The application updates itself: on a device where it is installed on
      // the home screen, nobody thinks of "reloading the page".
      registerType: "autoUpdate",
      includeAssets: ["icons/apple-touch-icon.png"],
      manifest: {
        // StitchHaven: name and colours from the approved design (addendum §1).
        name: "StitchHaven",
        short_name: "StitchHaven",
        description: "Self-hosted cross-stitch chart tracker and pattern maker. Works offline.",
        lang: "en",
        start_url: "/",
        scope: "/",
        display: "standalone",
        orientation: "any",
        background_color: "#F7F6F3",
        theme_color: "#F7F6F3",
        icons: [
          { src: "icons/icon-192.png", sizes: "192x192", type: "image/png" },
          { src: "icons/icon-512.png", sizes: "512x512", type: "image/png" },
          {
            src: "icons/icon-512-maskable.png",
            sizes: "512x512",
            type: "image/png",
            purpose: "maskable",
          },
        ],
      },
      workbox: {
        // Fonts are self-hosted: they are part of the precache, which
        // guarantees identical rendering offline.
        globPatterns: ["**/*.{js,css,html,woff2,png,svg}"],
        // Application routes are served by the backend's SPA fallback.
        navigateFallback: "index.html",
        navigateFallbackDenylist: [/^\/api\//],
        cleanupOutdatedCaches: true,
      },
      devOptions: { enabled: false },
    }),
  ],
  server: {
    port: 5173,
    proxy: {
      // In development, the frontend is served by Vite and the API by uvicorn.
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: false,
      },
    },
  },
  build: {
    outDir: "dist",
    sourcemap: true,
  },
});

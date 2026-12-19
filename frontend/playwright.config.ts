import { defineConfig, devices } from "@playwright/test";

/**
 * e2e tests against a real instance (backend + frontend), not mocks — this is
 * what verifies the roadmap's "done when" criteria, in particular those
 * touching persistence and synchronisation (Lot 1).
 *
 * Starts no server itself: the backend (SQLite + seeded demo pattern) and the
 * frontend must already be running — see `e2e/README.md` for the local
 * procedure and `.github/workflows/ci.yml` for the CI one (against the built
 * Docker image).
 */
export default defineConfig({
  testDir: "./e2e",
  // StitchHaven: every test runs signed in (see e2e/global-setup.ts).
  globalSetup: "./e2e/global-setup.ts",
  fullyParallel: false,
  retries: process.env.CI ? 1 : 0,
  workers: 1,
  reporter: process.env.CI ? [["line"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: process.env.PLAYWRIGHT_BASE_URL ?? "http://127.0.0.1:7373",
    storageState: "e2e/.auth/state.json",
    extraHTTPHeaders: process.env.E2E_CSRF_TOKEN
      ? { "X-CSRF-Token": process.env.E2E_CSRF_TOKEN }
      : {},
    trace: "retain-on-failure",
    // The app picks its language from the browser's (FR/EN i18n, see
    // CLAUDE.md); the tests pin French so as not to depend on the default
    // locale of the machine running them.
    locale: "fr-FR",
    // StitchHaven: containers often have a tiny /dev/shm (64 MB) and Chromium
    // crashes on it (e.g. on file upload); use /tmp instead. Harmless in CI.
    launchOptions: { args: ["--disable-dev-shm-usage"] },
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});

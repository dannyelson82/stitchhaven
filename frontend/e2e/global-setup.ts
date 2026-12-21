/**
 * StitchHaven: sign the e2e tests in (ADR 0002).
 *
 * On a fresh instance it creates the admin account; otherwise it signs in with the
 * same credentials. The cookies are saved for every test (`storageState`), and the
 * CSRF token is passed to the workers through an environment variable, which
 * `playwright.config.ts` turns into an `X-CSRF-Token` header for API calls.
 */

import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";

import { type FullConfig, request } from "@playwright/test";

export const STORAGE_STATE = "e2e/.auth/state.json";

export default async function globalSetup(config: FullConfig): Promise<void> {
  const baseURL = config.projects[0]?.use.baseURL ?? "http://127.0.0.1:7373";
  const username = process.env.E2E_USERNAME ?? "e2e-admin";
  const password = process.env.E2E_PASSWORD ?? "e2e-password-123";
  const context = await request.newContext({ baseURL });
  const state = (await (await context.get("/api/auth/state")).json()) as {
    setup_required: boolean;
  };
  const response = state.setup_required
    ? await context.post("/api/setup", { data: { username, password } })
    : await context.post("/api/auth/login", { data: { username, password, remember: true } });
  if (!response.ok()) {
    throw new Error(`e2e sign-in failed: ${response.status()} ${await response.text()}`);
  }
  const body = (await response.json()) as { csrf_token: string };
  process.env.E2E_CSRF_TOKEN = body.csrf_token;
  mkdirSync(dirname(STORAGE_STATE), { recursive: true });
  await context.storageState({ path: STORAGE_STATE });
  await context.dispose();
  // The first-open walkthrough (phase 0.2) would cover every screen: mark it seen.
  const saved = JSON.parse(readFileSync(STORAGE_STATE, "utf8")) as {
    origins: Array<{ origin: string; localStorage: Array<{ name: string; value: string }> }>;
  };
  saved.origins = [
    {
      origin: new URL(baseURL).origin,
      localStorage: [
        { name: "sh.walkthroughDone", value: "1" },
        // StitchHaven: the app now starts in English; these tests were written against
        // the French texts, so they choose French (E2E_LANGUAGE=en for English).
        { name: "csh.language", value: process.env.E2E_LANGUAGE ?? "fr" },
      ],
    },
  ];
  writeFileSync(STORAGE_STATE, JSON.stringify(saved));
}

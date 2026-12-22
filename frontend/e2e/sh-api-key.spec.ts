// StitchHaven (ADR 0034): your own API key in Settings.
import { expect, test } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("csh.language", "en"));
});

test("create, use and remove your API key", async ({ page, request }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Settings" }).first().click();
  const panel = page.getByRole("region", { name: "API key for AI agents" });
  await expect(panel).toBeVisible();
  page.on("dialog", (dialog) => void dialog.accept());
  await panel.getByRole("button", { name: /Create API key|Replace API key/ }).click();
  const key = (await panel.locator(".sh-api-key-value").textContent()) ?? "";
  expect(key).toMatch(/^sth_[0-9a-f]{64}$/);
  await expect(panel.getByText(/You have an API key/)).toBeVisible();
  const ok = await request.get("/api/patterns", {
    headers: { Authorization: `Bearer ${key}` },
    storageState: { cookies: [], origins: [] },
  });
  expect(ok.status()).toBe(200);
  await panel.getByRole("button", { name: "Remove API key" }).click();
  await expect(panel.getByText("You don't have an API key.")).toBeVisible();
});

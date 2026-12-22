import { fileURLToPath } from "node:url";

import { expect, test } from "@playwright/test";

/**
 * Issue #44: importing an official DMC chart must propose exactly the
 * colours of its legend — not one entry per shade or symbol variant found on
 * the grid, and never a code the legend does not list. StitchHaven (ADR 0036):
 * checked on the free framed type C chart (`fixtures/free/type-c-framed.pdf`,
 * symbols on the colour page like the reporter's file), whose key lists 10 codes.
 */

const FIXTURE_PATH = fileURLToPath(
  new URL("../../fixtures/free/type-c-framed.pdf", import.meta.url),
);
const LEGEND_CODES = ["3753", "b5200", "726", "321", "700", "434", "310", "3865", "907", "809"];
const DETECTION_TIMEOUT = 120_000;

test.use({ viewport: { width: 375, height: 812 } });

test("a DMC-style chart's palette is exactly its legend's colours", async ({ page }) => {
  test.setTimeout(180_000);

  await page.goto("/import");
  await page.locator('input[type="file"][accept*="pdf"]').setInputFiles(FIXTURE_PATH);
  await expect(page.getByText(/Détection automatique : type C/)).toBeVisible({
    timeout: DETECTION_TIMEOUT,
  });
  await page.getByRole("button", { name: "Continuer", exact: true }).click();

  const codeFields = page.getByPlaceholder("Code");
  await expect(codeFields.first()).toBeVisible();
  const codes = (await codeFields.evaluateAll((inputs) =>
    inputs.map((input) => (input as HTMLInputElement).value.trim().toLowerCase()),
  )) as string[];

  expect(codes).toHaveLength(LEGEND_CODES.length);
  expect(new Set(codes).size).toBe(codes.length);
  expect([...codes].sort()).toEqual([...LEGEND_CODES].sort());
});

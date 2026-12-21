import { expect, test } from "@playwright/test";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

// StitchHaven (ADR 0018): one import brings a chart, its Pattern Keeper progress and the
// threads swapped in Pattern Keeper. All three files are made up
// (backend/tests/test_pk_import.py draws them): a 20 × 20 FlossCross-style chart with
// 112 squares done, and a thread list where 321 became 817 and 08 became 3787.
const FIXTURES = join(dirname(fileURLToPath(import.meta.url)), "fixtures");

test("a chart from Pattern Keeper arrives with its stitches and swapped threads", async ({ page }) => {
  test.setTimeout(120_000);
  await page.goto("/");
  await page.getByRole("button", { name: "Importer", exact: true }).click();
  await page.locator('input[type="file"][accept*="pdf"]').setInputFiles(join(FIXTURES, "synthetic-flosscross-20x20.pdf"));
  await expect(page.getByText(/Détection automatique : type A/)).toBeVisible({ timeout: 60_000 });
  await page.getByRole("button", { name: "Continuer", exact: true }).click();

  await page.getByRole("button", { name: /Cette grille était dans Pattern Keeper/ }).click();
  const inputs = page.locator(".sh-pk-import input[type=file]");
  await inputs.nth(0).setInputFiles(join(FIXTURES, "synthetic-flosscross-20x20.pk_progress"));
  await inputs.nth(1).setInputFiles(join(FIXTURES, "synthetic-pk-thread-list.png"));
  await page.getByRole("button", { name: "Reprendre" }).click();

  await expect(page.getByText("112 points seront cochés à l'enregistrement de la grille.")).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText("2 fil(s) remplacé(s), déjà changé(s) dans la palette ci-dessous :")).toBeVisible();
  await expect(page.getByText(/^321 → 817/)).toBeVisible();
  await expect(page.getByText(/^08 → 3787/)).toBeVisible();
  // Changed my mind about one: keep the chart's own 08.
  await page.getByRole("button", { name: "Garder 08" }).click();
  await expect(page.getByText("08 gardé")).toBeVisible();

  await page.getByRole("button", { name: "Continuer", exact: true }).click();
  await page.getByLabel("Nom du motif").fill(`e2e pattern keeper ${Date.now()}`);
  await page.getByRole("button", { name: "Ajouter et commencer" }).click();
  await expect(page.locator("canvas.track-canvas")).toBeVisible();
  await expect(page.getByText(/288\s*restants/).first()).toBeVisible();
  await expect(page.getByText(/DMC 817/).first()).toBeVisible();
  await expect(page.getByText(/DMC 08\b/).first()).toBeVisible();
});

import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

// StitchHaven phase 0.9: a photo of a printed symbol chart pre-fills the import
// wizard (engine D). The photo is made up (`backend/tests/synth_chart.py`): a
// 40 × 30 chart with 8 symbols, photographed at an angle.
const PHOTO = readFileSync(join(dirname(fileURLToPath(import.meta.url)), "fixtures", "synthetic-chart-photo.jpg"));

test("a photo of a chart is read into the import wizard", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Importer", exact: true }).click();
  await page.locator('input[type="file"][accept*="pdf"]').setInputFiles({
    name: "chart-photo.jpg",
    mimeType: "image/jpeg",
    buffer: PHOTO,
  });

  await expect(page.getByText(/Détection automatique : type D/)).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText("La feuille a été repérée sur la photo et redressée.")).toBeVisible();
  await expect(page.getByText("Grille de 40 × 30 cases trouvée, avec 8 symboles ou couleurs différents.")).toBeVisible();

  // StitchHaven (ADR 0022): the photo includes the chart's key, which is read too.
  await expect(page.getByText(/8 symboles sur 8 ont reçu leur numéro DMC/)).toBeVisible();

  await page.getByRole("button", { name: "Continuer", exact: true }).click();
  // One row per symbol, each with the DMC number the key gives it.
  for (const code of ["310", "321", "434", "444", "552", "703", "797", "3865"]) {
    await expect(page.locator(`input[value="${code}"]`)).toBeVisible();
  }
});

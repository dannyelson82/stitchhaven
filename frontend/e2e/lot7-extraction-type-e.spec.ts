import { fileURLToPath } from "node:url";

import { expect, test } from "@playwright/test";

/**
 * Checks Lot 7's "done when" criterion (docs/roadmap.md): a type E PDF (closed
 * catalogue of reused bitmap images) imports with its correct colours and symbols,
 * without its preview page (two picture sizes mixed) being taken for a grid page —
 * against a
 * real instance, with detection really running as a background task on the
 * server (`backend/app/api/imports.py`, `backend/app/type_e.py`).
 *
 * StitchHaven (ADR 0036): runs on the free chart `fixtures/free/type-e.pdf` (drawn
 * by `backend/app/fixtures_free/type_e.py`: 46 × 38, 10 threads, 2 × 2 grid pages)
 * instead of the copyrighted inherited one. See `backend/tests/test_free_fixtures.py`
 * for the exact check of what's read; this test checks the user journey.
 */

const TYPE_E_PATH = fileURLToPath(new URL("../../fixtures/free/type-e.pdf", import.meta.url));

// More generous than the Lot 4-5 DMC fixtures (90s): this file is the
// repository's heaviest fixture (18 pages, ~40,000 image placements on its
// cover page alone) and goes through the three detectors in sequence
// (detect_type_a and detect_type_bc must first return `None` on it) —
// measured at ~21s locally for the whole chain, but the "Docker image + e2e"
// CI job runs on a measurably slower runner (see the history: already the
// cause of a similar adjustment in Lot 5).
const DETECTION_TIMEOUT = 180_000;

test("a type E PDF (reused image catalogue) pre-fills the wizard with real colour+symbol icons", async ({
  page,
}) => {
  test.setTimeout(240_000);

  const pageErrors: Error[] = [];
  page.on("pageerror", (error) => pageErrors.push(error));

  await page.goto("/");
  await page.getByRole("button", { name: "Importer", exact: true }).click();
  await page
    .locator('input[type="file"][accept*="pdf"]')
    .setInputFiles(TYPE_E_PATH);

  await expect(page.getByText("Colonnes")).toBeVisible();
  await expect(page.getByText(/Détection automatique : type E/)).toBeVisible({
    timeout: DETECTION_TIMEOUT,
  });

  const [columnsInput, rowsInput] = await page.locator("input.input").all();
  // Dimensions stated plainly by the PDF's key: 46×38.
  await expect(columnsInput!).toHaveValue("46");
  await expect(rowsInput!).toHaveValue("38");

  await page.getByRole("button", { name: "Continuer", exact: true }).click();

  // Palette step: 10 real DMC colours, each with its real icon (colour +
  // symbol already combined) cut out of the PDF — never an empty swatch or
  // fallback text. `.count()` never retries on its own (unlike
  // `toBeVisible()`): first wait for a badge to be visible so the Palette step
  // can finish populating.
  const paletteSwatchImages = page.locator('button.badge img[src^="data:image/svg+xml;base64,"]');
  await expect(paletteSwatchImages.first()).toBeVisible();
  expect(await paletteSwatchImages.count()).toBe(10);
  expect(await page.getByPlaceholder("Code").count()).toBe(10);

  // Clean file (specification, Lot 7 "done when"): no cell should be
  // flagged uncertain here — the exact count is enough to identify the 10
  // colours unambiguously on this file.
  await expect(page.getByText(/case\(s\) marquée\(s\) de ce repère/)).toHaveCount(0);

  await page.getByRole("button", { name: "Continuer", exact: true }).click();

  const nameInput = page.getByLabel("Nom du motif");
  await nameInput.fill(`e2e type E ${Date.now()}`);
  await page.getByRole("button", { name: "Ajouter et commencer" }).click();

  // Must land on a real tracking screen, whole pattern assembled (mosaic of
  // 4 grid pages stitched back together by axis numbers).
  await expect(page.locator("canvas.track-canvas")).toBeVisible();
  const symbolImages = page.locator('img[src^="data:image/svg+xml;base64,"]');
  await expect(symbolImages.first()).toBeVisible();

  expect(pageErrors).toEqual([]);
});

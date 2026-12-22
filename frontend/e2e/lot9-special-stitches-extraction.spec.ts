import { fileURLToPath } from "node:url";

import { expect, test, type APIRequestContext } from "@playwright/test";

/**
 * Checks Lot 9's "done when" criterion (docs/roadmap.md): type A automatic
 * detection also extracts special stitches (1/2, 1/4, backstitch, knot) —
 * against a real instance, with the real reference file, all the way
 * through the real import journey (not just the unit tests in
 * `backend/tests/test_type_a.py`, which verify the extraction's correctness
 * itself but not the user journey).
 *
 * StitchHaven (ADR 0036): runs on the free type A chart `fixtures/free/type-a.pdf`
 * (drawn by `backend/app/fixtures_free/type_a.py`, which holds the ground truth)
 * instead of the copyrighted inherited one.
 */

const FIXTURE_PATH = fileURLToPath(
  new URL("../../fixtures/free/type-a.pdf", import.meta.url),
);

/** See the equivalent comment in `lot4-automatic-detection.spec.ts`. */
const DETECTION_TIMEOUT = 90_000;

interface PatternSummary {
  id: string;
  name: string;
}

interface PatternPaletteEntry {
  code: string;
  count_half: number;
  count_quarter: number;
  count_french: number;
  backstitch_length_cm: number | null;
}

interface PatternDetail {
  palette: PatternPaletteEntry[];
}

async function fetchPatternByName(
  request: APIRequestContext,
  name: string,
): Promise<PatternDetail> {
  const list = await request.get("/api/patterns");
  const patterns = (await list.json()) as PatternSummary[];
  const found = patterns.find((pattern) => pattern.name === name);
  if (found === undefined) throw new Error(`Pattern "${name}" not found in the database`);
  const detail = await request.get(`/api/patterns/${found.id}`);
  return (await detail.json()) as PatternDetail;
}

test("type A import pre-fills the fabric count and the special stitches end up in the created pattern", async ({
  page,
  request,
}) => {
  test.setTimeout(120_000);

  await page.goto("/");
  await page.getByRole("button", { name: "Importer", exact: true }).click();
  await page.locator('input[type="file"][accept*="pdf"]').setInputFiles(FIXTURE_PATH);

  await expect(page.getByText(/Détection automatique : type A/)).toBeVisible({
    timeout: DETECTION_TIMEOUT,
  });
  await page.getByRole("button", { name: "Continuer", exact: true }).click();

  await expect(page.getByPlaceholder("Code").first()).toBeVisible();
  await page.getByRole("button", { name: "Continuer", exact: true }).click();

  // Summary step: the fabric count (Aida 14, read from the PDF text) is
  // already filled in — never imposed, manual input would always win (see
  // `manualFabricEditRef` in `ImportScreen.tsx`), but here we precisely check
  // that nothing was typed.
  const fabricInput = page.getByLabel("Toile (fils au pouce)");
  await expect(fabricInput).toHaveValue("14");

  const patternName = `e2e points spéciaux ${Date.now()}`;
  await page.getByLabel("Nom du motif").fill(patternName);
  await page.getByRole("button", { name: "Ajouter et commencer" }).click();

  await expect(page.locator("canvas.track-canvas")).toBeVisible();

  const detail = await fetchPatternByName(request, patternName);
  const palette = Object.fromEntries(detail.palette.map((entry) => [entry.code, entry]));

  // DMC 310: the one quarter stitch (an off-centre glyph in a stitched square).
  expect(palette["310"]?.count_quarter).toBe(1);

  // DMC 3856: the 3 half stitches, with their own symbol in the key.
  expect(palette["3856"]?.count_half).toBe(3);

  // DMC 743: the 2 knots, one on each grid page.
  expect(palette["743"]?.count_french).toBe(2);

  // DMC 310: 25 squares of backstitch, converted to cm from the fabric count just
  // validated (14): 25 / 14 × 2.54 ≈ 4.5 cm — never `null` since the field was
  // filled in at validation.
  expect(palette["310"]?.backstitch_length_cm).not.toBeNull();
  expect(palette["310"]!.backstitch_length_cm!).toBeCloseTo(4.5, 0);
});

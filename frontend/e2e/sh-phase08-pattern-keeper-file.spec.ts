import { expect, test, type APIRequestContext } from "@playwright/test";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

// StitchHaven phase 0.8 (ADR 0017): progress from a Pattern Keeper `.pk_progress` file.
// The file is made up (`backend` msgpack, same layout as a real export): a 20 × 20
// chart where rows 1-6 and a scattered pattern are done, and a few squares were
// marked then unmarked.
const SIZE = 20;
const FILE = readFileSync(join(dirname(fileURLToPath(import.meta.url)), "fixtures", "synthetic-20x20.pk_progress"));
const isDone = (x: number, y: number): boolean => y < 6 || (x * 7 + y * 3) % 5 === 0;

function oxs(title: string): string {
  const stitches: string[] = [];
  for (let y = 0; y < SIZE; y++) {
    for (let x = 0; x < SIZE; x++) stitches.push(`<stitch x="${x}" y="${y}" palindex="${(x + y) % 3 === 0 ? 2 : 1}"/>`);
  }
  return `<chart><properties chartwidth="${SIZE}" chartheight="${SIZE}" charttitle="${title}"/>
<palette><palette_item index="0" number="cloth" color="FFFFFF"/>
<palette_item index="1" number="DMC 310" name="Black" color="000000"/>
<palette_item index="2" number="DMC 321" name="Red" color="C72B3B"/></palette>
<fullstitches>${stitches.join("")}</fullstitches></chart>`;
}

async function importChart(request: APIRequestContext, title: string): Promise<string> {
  const response = await request.post("/api/charts/import", {
    multipart: { file: { name: "pk.oxs", mimeType: "application/xml", buffer: Buffer.from(oxs(title)) } },
  });
  expect(response.ok()).toBe(true);
  return ((await response.json()) as { pattern_id: string }).pattern_id;
}

test("a Pattern Keeper progress file marks exactly its done squares", async ({ page, request }) => {
  const id = await importChart(request, `e2e pattern keeper ${Date.now()}`);
  let expected = 0;
  for (let y = 0; y < SIZE; y++) for (let x = 0; x < SIZE; x++) if (isDone(x, y)) expected++;

  await page.goto(`/import-progress/${id}`);
  await page.getByRole("button", { name: /Fichier de progression Pattern Keeper/ }).click();
  await page.locator('input[type="file"]').setInputFiles({
    name: "chart.pk_progress",
    mimeType: "application/octet-stream",
    buffer: FILE,
  });

  await expect(page.getByText(`${expected} points finis trouvés : ${expected} nouveaux, 0 déjà cochés.`)).toBeVisible();
  await expect(page.getByText(/Brodé dans l'autre application entre le 2026-09-01 et le 2026-09-02/)).toBeVisible();
  await expect(page.getByText(/case\(s\) ont été cochées puis décochées/)).toBeVisible();
  // A file is exact: no arrows to move the result.
  await expect(page.getByRole("button", { name: "Descendre d'une ligne" })).toHaveCount(0);

  await page.getByRole("button", { name: `Ajouter ${expected} points` }).click();
  await expect(page.getByRole("status")).toContainText(`${expected} points ajoutés`);
  const progress = (await (await request.get(`/api/patterns/${id}/progress`)).json()) as { stitched_count: number };
  expect(progress.stitched_count).toBe(expected);
});

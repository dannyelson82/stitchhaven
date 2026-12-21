import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

// StitchHaven phase 0.8: bring progress in from a screenshot of another app. The
// screenshot is drawn here; the chart fills 10-90 % of it, where the corners start.
const SIZE = 20;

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
    multipart: { file: { name: "progress.oxs", mimeType: "application/xml", buffer: Buffer.from(oxs(title)) } },
  });
  expect(response.ok()).toBe(true);
  return ((await response.json()) as { pattern_id: string }).pattern_id;
}

const isDone = (x: number, y: number): boolean => y < 6 || (x * 7 + y * 3) % 5 === 0;

/** A PNG "screenshot": unfinished squares show a cross, finished ones are filled. */
async function screenshot(page: Page): Promise<Buffer> {
  const dataUrl = await page.evaluate(
    ({ size, done }) => {
      const cell = 24;
      const chart = size * cell;
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = Math.round(chart / 0.8);
      const offset = (canvas.width - chart) / 2;
      const context = canvas.getContext("2d")!;
      context.fillStyle = "#ffffff";
      context.fillRect(0, 0, canvas.width, canvas.height);
      for (let y = 0; y < size; y++) {
        for (let x = 0; x < size; x++) {
          const left = offset + x * cell;
          const top = offset + y * cell;
          const red = (x + y) % 3 === 0;
          if (done[y * size + x]) {
            context.fillStyle = red ? "#c72b3b" : "#000000";
            context.fillRect(left, top, cell, cell);
          } else {
            context.strokeStyle = "#222222";
            context.lineWidth = 2;
            context.beginPath();
            context.moveTo(left + 7, top + 7);
            context.lineTo(left + cell - 7, top + cell - 7);
            context.moveTo(left + cell - 7, top + 7);
            context.lineTo(left + 7, top + cell - 7);
            context.stroke();
          }
          context.strokeStyle = "#999999";
          context.lineWidth = 1;
          context.strokeRect(left, top, cell, cell);
        }
      }
      return canvas.toDataURL("image/png");
    },
    {
      size: SIZE,
      done: Array.from({ length: SIZE * SIZE }, (_, i) => isDone(i % SIZE, Math.floor(i / SIZE))),
    },
  );
  return Buffer.from(dataUrl.split(",")[1]!, "base64");
}

async function stitched(request: APIRequestContext, id: string): Promise<number> {
  const progress = (await (await request.get(`/api/patterns/${id}/progress`)).json()) as { stitched_count: number };
  return progress.stitched_count;
}

test("a screenshot from another app adds progress in one step that can be undone", async ({ page, request }) => {
  const id = await importChart(request, `e2e progress import ${Date.now()}`);
  let expected = 0;
  for (let y = 0; y < SIZE; y++) for (let x = 0; x < SIZE; x++) if (isDone(x, y)) expected++;

  await page.goto(`/stats/${id}`);
  await page.getByRole("button", { name: "Importer l'avancement" }).click();
  await expect(page).toHaveURL(new RegExp(`/import-progress/${id}$`));
  // Other apps' files are listed as coming later; Pattern Keeper is ready.
  await expect(page.getByText("Markup R-XP")).toBeVisible();
  await page.getByRole("button", { name: /Capture d'écran d'une autre appli/ }).click();

  await page.locator('input[type="file"]').setInputFiles({
    name: "shot.png",
    mimeType: "image/png",
    buffer: await screenshot(page),
  });
  await expect(page.getByRole("button", { name: "Coin en haut à gauche" })).toBeVisible();
  // The whole 20 × 20 chart is in the picture (the default).
  await expect(page.getByLabel("À la ligne")).toHaveValue(String(SIZE));
  await page.getByRole("button", { name: "Trouver les cases finies" }).click();

  await expect(page.getByText(`${expected} points finis trouvés : ${expected} nouveaux, 0 déjà cochés.`)).toBeVisible();
  // Counts check: typing the other app's count for black shows whether it matches.
  const black = await page.locator("tr", { hasText: "DMC 310" }).locator("td.num").textContent();
  await page.getByLabel("Faits dans l'autre appli pour 310").fill(black!);
  await expect(page.locator("tr", { hasText: "DMC 310" })).toContainText("Identique");
  // Moving the result changes what lands where; moving back restores it.
  await page.getByRole("button", { name: "Descendre d'une ligne" }).click();
  await expect(page.getByText("Décalé de 1 lignes, 0 colonnes")).toBeVisible();
  await page.getByRole("button", { name: "Monter d'une ligne" }).click();

  await page.getByRole("button", { name: `Ajouter ${expected} points` }).click();
  await expect(page.getByRole("status")).toContainText(`${expected} points ajoutés`);
  expect(await stitched(request, id)).toBe(expected);

  // Not counted as today's stitching.
  const stats = (await (await request.get(`/api/patterns/${id}/stats`)).json()) as { today_stitches: number };
  expect(stats.today_stitches).toBe(0);

  await page.getByRole("button", { name: "Annuler l'import" }).click();
  await expect(page.getByRole("status")).toContainText("Import annulé");
  expect(await stitched(request, id)).toBe(0);

  await page.getByRole("button", { name: "Retour à la grille" }).first().click();
  await expect(page).toHaveURL(new RegExp(`/stats/${id}$`));
});

import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

// StitchHaven phase 0.7: edit a chart by hand. Squares that don't change keep their
// progress; the editor says how many marked stitches a save would unmark.
function oxs(title: string): string {
  const stitches: string[] = [];
  for (let y = 0; y < 10; y++) {
    for (let x = 0; x < 10; x++) stitches.push(`<stitch x="${x}" y="${y}" palindex="${x < 5 ? 1 : 2}"/>`);
  }
  return `<chart><properties chartwidth="10" chartheight="10" charttitle="${title}"/>
<palette><palette_item index="0" number="cloth" color="FFFFFF"/>
<palette_item index="1" number="DMC 310" name="Black" color="000000"/>
<palette_item index="2" number="DMC 321" name="Red" color="C72B3B"/></palette>
<fullstitches>${stitches.join("")}</fullstitches></chart>`;
}

async function importChart(request: APIRequestContext, title: string): Promise<string> {
  const response = await request.post("/api/charts/import", {
    multipart: { file: { name: "edit.oxs", mimeType: "application/xml", buffer: Buffer.from(oxs(title)) } },
  });
  expect(response.ok()).toBe(true);
  return ((await response.json()) as { pattern_id: string }).pattern_id;
}

async function mark(request: APIRequestContext, id: string, ...indices: number[]): Promise<void> {
  const version = ((await (await request.get(`/api/patterns/${id}/progress`)).json()) as { version: number }).version;
  const response = await request.post(`/api/patterns/${id}/progress`, {
    data: { base_version: version, ops: indices.map((index) => ({ layer: "full", index, stitched: true })) },
  });
  expect(response.ok()).toBe(true);
}

/** Where square (x, y) of the 10×10 test chart is on screen (the chart is centred). */
async function squareAt(page: Page, x: number, y: number): Promise<[number, number]> {
  const box = (await page.locator("canvas.sh-editor-canvas").boundingBox())!;
  const { cell, left, top } = await page.evaluate(() => {
    const c = document.querySelector("canvas.sh-editor-canvas") as HTMLCanvasElement;
    const size = Math.max(2, Math.min(24, Math.floor(Math.min(c.clientWidth / 10, c.clientHeight / 10))));
    return {
      cell: size,
      left: Math.max(0, (c.clientWidth - 10 * size) / 2),
      top: Math.max(0, (c.clientHeight - 10 * size) / 2),
    };
  });
  return [box.x + left + (x + 0.5) * cell, box.y + top + (y + 0.5) * cell];
}

/** Clicks the middle of square (x, y) on the editor canvas. */
async function tapSquare(page: Page, x: number, y: number): Promise<void> {
  await page.mouse.click(...(await squareAt(page, x, y)));
}

test("editing keeps progress on unchanged squares and warns first", async ({ page, request }) => {
  const title = `e2e edit ${Date.now()}`;
  const id = await importChart(request, title);
  await mark(request, id, 0, 1); // squares (0,0) and (1,0), both black

  await page.goto(`/edit/${id}`);
  await expect(page.getByRole("heading", { name: "Modifier la grille" })).toBeVisible();
  await expect(page.getByRole("button", { name: /^DMC 321/ })).toBeVisible();

  // Pencil in red over the marked square (0,0) and an unmarked one (0,1).
  await page.getByRole("button", { name: /^DMC 321/ }).click();
  await tapSquare(page, 0, 0);
  await tapSquare(page, 0, 1);
  // Undo and redo the last square.
  await page.getByRole("button", { name: "Annuler", exact: true }).click();
  await page.getByRole("button", { name: "Rétablir", exact: true }).click();

  await page.getByRole("button", { name: "Enregistrer", exact: true }).click();
  await expect(page.getByText("Vous avez modifié 2 cases.")).toBeVisible();
  await expect(page.getByText(/1 points déjà cochés/)).toBeVisible();
  await page.getByRole("button", { name: "Enregistrer quand même" }).click();
  await expect(page.locator("canvas.track-canvas")).toBeVisible();

  const progress = (await (await request.get(`/api/patterns/${id}/progress`)).json()) as { stitched_count: number };
  expect(progress.stitched_count).toBe(1); // (1,0) kept, (0,0) unmarked
  const detail = (await (await request.get(`/api/patterns/${id}`)).json()) as {
    palette: { code: string; count_full: number }[];
  };
  expect(detail.palette.find((p) => p.code === "321")?.count_full).toBe(52);
});

test("replace colour, a new thread, and leaving without saving", async ({ page, request }) => {
  const id = await importChart(request, `e2e replace ${Date.now()}`);
  await page.goto(`/edit/${id}`);
  await expect(page.locator("canvas.sh-editor-canvas")).toBeVisible();

  await page.getByLabel("Ajouter un fil DMC (numéro)").fill("3865");
  await page.getByRole("button", { name: "Ajouter", exact: true }).click();
  await expect(page.getByRole("button", { name: /^DMC 3865/ })).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Remplacer la couleur" }).click();
  await tapSquare(page, 0, 0); // every black stitch becomes 3865
  // Black is unused now, so it can come out of the key.
  await page.getByRole("button", { name: "Retirer" }).click();
  await expect(page.getByRole("button", { name: /^DMC 310/ })).toHaveCount(0);

  for (const mode of ["Couleur", "Brodé", "Symboles"]) {
    await page.getByRole("button", { name: mode, exact: true }).click();
  }

  await page.getByRole("button", { name: "Retour" }).click();
  await expect(page.getByText("Quitter sans enregistrer vos modifications ?")).toBeVisible();
  await page.getByRole("button", { name: "Continuer à modifier" }).click();

  await page.getByRole("button", { name: "Enregistrer", exact: true }).click(); // nothing marked: no question
  await expect(page.locator("canvas.track-canvas")).toBeVisible();
  const detail = (await (await request.get(`/api/patterns/${id}`)).json()) as {
    palette: { code: string; count_full: number }[];
  };
  expect(detail.palette.map((p) => p.code).sort()).toEqual(["321", "3865"]);
  expect(detail.palette.find((p) => p.code === "3865")?.count_full).toBe(50);
});

test("downloads are offered from Statistics", async ({ page, request }) => {
  const id = await importChart(request, `e2e downloads ${Date.now()}`);
  await page.goto(`/stats/${id}`);
  const link = page.getByRole("link", { name: "PDF pour Pattern Keeper" });
  await expect(link).toBeVisible();
  const href = (await link.getAttribute("href"))!;
  const pdf = await request.get(href);
  expect(pdf.headers()["content-type"]).toBe("application/pdf");
  for (const name of ["PDF à imprimer", "Image (PNG)", "Liste des fils (CSV)"]) {
    const other = await request.get((await page.getByRole("link", { name }).getAttribute("href"))!);
    expect(other.ok()).toBe(true);
  }
  await page.getByRole("button", { name: "Modifier la grille" }).click();
  await expect(page).toHaveURL(new RegExp(`/edit/${id}$`));
});

async function drag(page: Page, from: [number, number], to: [number, number]): Promise<void> {
  await page.mouse.move(...(await squareAt(page, ...from)));
  await page.mouse.down();
  await page.mouse.move(...(await squareAt(page, ...to)), { steps: 6 });
  await page.mouse.up();
}

async function fullLayer(request: APIRequestContext, id: string): Promise<number[]> {
  const grid = (await (await request.get(`/api/patterns/${id}/grid`)).json()) as { layer_full: string };
  const bytes = Buffer.from(grid.layer_full, "base64");
  return Array.from({ length: bytes.length / 2 }, (_, i) => bytes.readUInt16LE(i * 2));
}

test("symbols, protect, select and move, and layer locks", async ({ page, request }) => {
  const id = await importChart(request, `e2e tools ${Date.now()}`);
  await page.goto(`/edit/${id}`);
  await expect(page.locator("canvas.sh-editor-canvas")).toBeVisible();

  // Choose a symbol for DMC 321.
  await page.getByRole("button", { name: "Changer le symbole de DMC 321" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "♣", exact: true }).click();
  await expect(page.getByRole("button", { name: "Changer le symbole de DMC 321" })).toHaveText("♣");

  // Protect square (0,0), then paint a red row over it: (0,0) stays black.
  await page.getByRole("button", { name: "Protéger", exact: true }).first().click();
  await drag(page, [0, 0], [0, 0]);
  await page.getByRole("button", { name: /^DMC 321/ }).click();
  await page.getByRole("button", { name: "Crayon" }).click();
  await drag(page, [0, 0], [3, 0]);

  // Select the 2×2 box at (5,5)-(6,6) (red) and move it 2 squares left.
  await page.getByRole("button", { name: "Sélectionner et déplacer" }).click();
  await drag(page, [5, 5], [6, 6]);
  await drag(page, [5, 5], [3, 5]);

  // Lock full stitches: the fill tool can no longer change anything.
  await page.getByRole("group", { name: "Calques" }).getByRole("checkbox", { name: "Verrouiller" }).first().check();
  await page.getByRole("button", { name: "Remplir" }).click();
  await tapSquare(page, 9, 9);

  await page.getByRole("button", { name: "Enregistrer", exact: true }).click();
  await expect(page.locator("canvas.track-canvas")).toBeVisible();

  const full = await fullLayer(request, id);
  const detail = (await (await request.get(`/api/patterns/${id}`)).json()) as {
    palette: { code: string; index_in_grid: number; symbol_key: string }[];
  };
  const red = detail.palette.find((p) => p.code === "321")!;
  const black = detail.palette.find((p) => p.code === "310")!;
  expect(red.symbol_key).toBe("♣");
  expect(full[0]).toBe(black.index_in_grid); // protected
  expect(full[1]).toBe(red.index_in_grid); // painted
  expect(full[3 + 5 * 10]).toBe(red.index_in_grid); // moved in
  expect(full[6 + 5 * 10]).toBe(0); // moved out of, now empty
  expect(full[9 + 9 * 10]).toBe(red.index_in_grid); // locked layer: fill did nothing
});

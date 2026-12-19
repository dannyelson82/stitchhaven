import { expect, test } from "@playwright/test";

// StitchHaven phase 0.3: a chart file (here a tiny synthetic OXS) skips the
// PDF wizard, shows what to check, opens in the tracker and exports again.
const name = `e2e oxs ${Date.now()}`;
const OXS = `<?xml version="1.0" encoding="UTF-8"?>
<chart>
  <properties chartwidth="3" chartheight="2" charttitle="${name}" stitchesperinch="14"/>
  <palette>
    <palette_item index="0" number="cloth" name="cloth" color="FFFFFF"/>
    <palette_item index="1" number="DMC 310" name="Black" color="000000"/>
    <palette_item index="2" number="DMC 321" name="Red" color="C72B3B"/>
  </palette>
  <fullstitches>
    <stitch x="0" y="0" palindex="1"/>
    <stitch x="1" y="0" palindex="2"/>
    <stitch x="2" y="1" palindex="2"/>
  </fullstitches>
  <backstitches>
    <backstitch x1="0" y1="0" x2="3" y2="2" palindex="1"/>
  </backstitches>
  <ornaments_inc_knots_and_beads>
    <object objecttype="bead" x1="1" y1="1" palindex="1"/>
  </ornaments_inc_knots_and_beads>
</chart>`;

test("an OXS chart file imports straight into the library", async ({
  page,
  request,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Importer", exact: true }).click();
  await page.locator('input[type="file"][accept*=".oxs"]').setInputFiles({
    name: "tiny.oxs",
    mimeType: "application/xml",
    buffer: Buffer.from(OXS),
  });

  await expect(page.getByText(`« ${name} » est prêt`)).toBeVisible();
  await expect(page.getByText("3 × 2 points · 2 couleurs")).toBeVisible();
  // The bead can't be kept: it is listed, not silently dropped.
  await expect(page.getByText(/bead/)).toBeVisible();

  await page.getByRole("button", { name: "Ouvrir la grille" }).click();
  await expect(page.locator("canvas.track-canvas")).toBeVisible();

  const patterns = (await (await request.get("/api/patterns")).json()) as {
    id: string;
    name: string;
  }[];
  const pattern = patterns.find((p) => p.name === name);
  expect(pattern).toBeDefined();
  const exported = await request.get(`/api/patterns/${pattern?.id}/export/oxs`);
  expect(exported.ok()).toBe(true);
  expect(await exported.text()).toContain('number="DMC 321"');
});

function tinyOxs(title: string, code: string): string {
  return `<chart><properties chartwidth="2" chartheight="2" charttitle="${title}"/>
<palette><palette_item index="0" number="cloth" color="FFFFFF"/>
<palette_item index="1" number="DMC ${code}" color="112233"/></palette>
<fullstitches><stitch x="0" y="0" palindex="1"/><stitch x="1" y="1" palindex="1"/></fullstitches></chart>`;
}

test("a second file is added to a chart as a part", async ({
  page,
  request,
}) => {
  const stamp = Date.now();
  const ids: string[] = [];
  for (const [title, code] of [
    [`e2e part one ${stamp}`, "310"],
    [`e2e part two ${stamp}`, "321"],
  ] as const) {
    const response = await request.post("/api/charts/import", {
      multipart: {
        file: {
          name: "part.oxs",
          mimeType: "application/xml",
          buffer: Buffer.from(tinyOxs(title, code)),
        },
      },
    });
    expect(response.ok()).toBe(true);
    ids.push(((await response.json()) as { pattern_id: string }).pattern_id);
  }

  await page.goto("/");
  await page
    .locator(".library-card")
    .getByText(`e2e part one ${stamp}`)
    .click();
  await expect(page.locator("canvas.track-canvas")).toBeVisible();
  await page.getByRole("button", { name: "Retour" }).click();
  await page.getByRole("button", { name: "Statistiques" }).click();

  await page.getByRole("button", { name: "Ajouter une partie" }).click();
  await page
    .getByLabel("Partie à ajouter")
    .selectOption({ label: `e2e part two ${stamp} (2 × 2)` });
  await page.getByLabel("Position").selectOption("right");
  await page.getByRole("button", { name: "Ajouter", exact: true }).click();

  await expect(
    page.getByText(
      "Partie 2 ajoutée : 2 cases. La grille fait maintenant 4 × 2.",
    ),
  ).toBeVisible();
  const detail = (await (
    await request.get(`/api/patterns/${ids[0]}`)
  ).json()) as { width: number };
  expect(detail.width).toBe(4);
  expect((await request.get(`/api/patterns/${ids[1]}`)).status()).toBe(404);
});

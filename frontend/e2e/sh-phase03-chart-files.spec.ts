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

test("an OXS chart file imports straight into the library", async ({ page, request }) => {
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

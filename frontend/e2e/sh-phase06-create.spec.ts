import { expect, test, type Page } from "@playwright/test";

// StitchHaven phase 0.6: Create mode — picture → size & fabric → pick a
// version → Start stitching. The picture is drawn in the test (synthetic).
async function drawPicture(page: Page): Promise<Buffer> {
  const dataUrl = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 480;
    canvas.height = 360;
    const g = canvas.getContext("2d")!;
    const sky = g.createLinearGradient(0, 0, 0, 360);
    sky.addColorStop(0, "#7aaee0");
    sky.addColorStop(1, "#f6d3a8");
    g.fillStyle = sky;
    g.fillRect(0, 0, 480, 360);
    g.fillStyle = "#ffd36e";
    g.beginPath();
    g.arc(360, 90, 36, 0, Math.PI * 2);
    g.fill();
    g.fillStyle = "#4e7a3c";
    g.beginPath();
    g.moveTo(0, 360);
    for (let x = 0; x <= 480; x += 8) g.lineTo(x, 210 + 25 * Math.sin(x / 50));
    g.lineTo(480, 360);
    g.fill();
    g.fillStyle = "#3c6ea0";
    g.fillRect(0, 280, 480, 80);
    return canvas.toDataURL("image/png");
  });
  return Buffer.from(dataUrl.split(",")[1]!, "base64");
}

test("a picture becomes a chart in three steps", async ({ page }) => {
  test.setTimeout(90_000);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page
    .getByRole("navigation")
    .getByRole("button", { name: "Créer" })
    .or(page.getByRole("navigation").getByRole("link", { name: "Créer" }))
    .first()
    .click();
  await expect(page.getByRole("heading", { name: "Créer" })).toBeVisible();

  // Step 1: picture.
  const png = await drawPicture(page);
  await page.locator('input[type="file"]').setInputFiles({
    name: "Lac au couchant.png",
    mimeType: "image/png",
    buffer: png,
  });
  await expect(page.locator(".sh-crop img")).toBeVisible();
  await page.getByRole("textbox", { name: "Nom" }).fill("Lac au couchant");
  await page.getByRole("button", { name: "Carré au centre" }).click();
  await page.getByRole("button", { name: "Image entière" }).click();
  await page.getByRole("button", { name: "Suivant" }).click();

  // Step 2: size and fabric.
  await expect(
    page
      .getByRole("radiogroup", { name: "Toile", exact: true })
      .getByRole("radio"),
  ).toHaveCount(3);
  await page.getByRole("slider", { name: "Largeur" }).fill("80");
  await expect(page.getByText("80 × 60 points")).toBeVisible();
  await expect(page.getByText(/^Taille finie : 5,7 × 4,3 po/)).toBeVisible();
  await page.screenshot({
    path: "test-results/sh-create-size.png",
    fullPage: true,
  });
  await page.getByRole("button", { name: "Faire 3 versions" }).click();

  // Step 3: three versions with a report.
  const versions = page
    .getByRole("radiogroup", { name: "Choisir une version" })
    .getByRole("radio");
  await expect(versions).toHaveCount(3, { timeout: 60_000 });
  await expect(versions.nth(1)).toHaveAttribute("aria-checked", "true");
  await expect(page.getByText("Rapport de qualité · Classique")).toBeVisible();
  await versions.nth(2).click();
  await expect(page.getByText("Rapport de qualité · Détaillé")).toBeVisible();
  await page.screenshot({
    path: "test-results/sh-create-pick.png",
    fullPage: true,
  });
  const fix = page.getByRole("button", {
    name: /^Nettoyer les confettis \(\d+ points isolés\)$|^Rien à nettoyer$/,
  });
  await expect(fix).toBeVisible();
  await versions.nth(1).click();
  await page.getByRole("button", { name: "Commencer à broder" }).click();

  // The tracker opens the new chart.
  await expect(page.locator("canvas.track-canvas")).toBeVisible({
    timeout: 30_000,
  });
  await expect(page.getByText("Lac au couchant").first()).toBeVisible();
});

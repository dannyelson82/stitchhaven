import { expect, test, type Page } from "@playwright/test";

// StitchHaven (ADR 0025): Create mode's "Add outlines (backstitch)" switch turns
// a drawing's thin ink lines into backstitch, shown on the preview and in the
// chart made by Start stitching. The picture is drawn in the test (synthetic).
async function drawCartoon(page: Page): Promise<Buffer> {
  const dataUrl = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 400;
    canvas.height = 300;
    const g = canvas.getContext("2d")!;
    g.fillStyle = "#ffffff";
    g.fillRect(0, 0, 400, 300);
    g.lineWidth = 3;
    g.strokeStyle = "#141414";
    g.fillStyle = "#f0c428";
    g.beginPath();
    g.arc(120, 150, 80, 0, Math.PI * 2);
    g.fill();
    g.stroke();
    g.fillStyle = "#286ec8";
    g.fillRect(230, 70, 120, 160);
    g.strokeRect(230, 70, 120, 160);
    return canvas.toDataURL("image/png");
  });
  return Buffer.from(dataUrl.split(",")[1]!, "base64");
}

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("csh.language", "en"));
});

test("a drawing's outlines become backstitch", async ({ page }) => {
  test.setTimeout(90_000);
  await page.goto("/");
  await page
    .getByRole("navigation")
    .getByRole("button", { name: "Create" })
    .or(page.getByRole("navigation").getByRole("link", { name: "Create" }))
    .first()
    .click();
  await page.locator('input[type="file"]').setInputFiles({
    name: "Shapes.png",
    mimeType: "image/png",
    buffer: await drawCartoon(page),
  });
  await expect(page.locator(".sh-crop img")).toBeVisible();
  await page
    .getByRole("switch", { name: /Add outlines \(backstitch\)/ })
    .check();
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByRole("slider", { name: "Width" }).fill("60");
  await page.getByRole("button", { name: "Make 3 versions" }).click();

  await expect(
    page.getByRole("radiogroup", { name: "Pick a version" }).getByRole("radio"),
  ).toHaveCount(3, { timeout: 60_000 });
  await expect(
    page.getByText(/^Outlines: \d+ backstitch lines in DMC \d+\.$/),
  ).toBeVisible();
  await page.screenshot({
    path: "test-results/sh-create-outlines.png",
    fullPage: true,
  });
});

import { expect, test, type Page } from "@playwright/test";

// StitchHaven: Create lists every kind of fabric with its counts, and "over 1 / over
// 2" for evenweave, linen and Hardanger. The picture is drawn in the test (synthetic).
async function drawPicture(page: Page): Promise<Buffer> {
  const dataUrl = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 400;
    canvas.height = 400;
    const g = canvas.getContext("2d")!;
    g.fillStyle = "#f0c428";
    g.fillRect(0, 0, 400, 400);
    g.fillStyle = "#286ec8";
    g.fillRect(100, 100, 200, 200);
    return canvas.toDataURL("image/png");
  });
  return Buffer.from(dataUrl.split(",")[1]!, "base64");
}

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("csh.language", "en"));
});

test("every fabric type and count can be chosen", async ({ page }) => {
  await page.goto("/");
  await page
    .getByRole("navigation")
    .getByRole("button", { name: "Create" })
    .or(page.getByRole("navigation").getByRole("link", { name: "Create" }))
    .first()
    .click();
  await page.locator('input[type="file"]').setInputFiles({
    name: "Square.png",
    mimeType: "image/png",
    buffer: await drawPicture(page),
  });
  await expect(page.locator(".sh-crop img")).toBeVisible({ timeout: 20_000 });
  await page.getByRole("button", { name: "Next" }).click();

  const types = page.getByRole("radiogroup", { name: "Fabric type" });
  const counts = page.getByRole("radiogroup", { name: "Count" });
  // Every Aida count; no "over 2" for Aida.
  for (const c of [
    "6 ct",
    "8 ct",
    "11 ct",
    "14 ct",
    "16 ct",
    "18 ct",
    "20 ct",
  ]) {
    await expect(
      counts.getByRole("radio", { name: c, exact: true }),
    ).toBeVisible({ timeout: 20_000 });
  }
  await expect(
    page.getByRole("radiogroup", { name: "Stitch over" }),
  ).toHaveCount(0);

  // 32 ct linen over 2 is 16 stitches per inch.
  await page.getByRole("slider", { name: "Width" }).fill("64");
  await types.getByRole("radio", { name: "Linen" }).click();
  await counts.getByRole("radio", { name: "32 ct", exact: true }).click();
  const over = page.getByRole("radiogroup", { name: "Stitch over" });
  await expect(
    over.getByRole("radio", { name: "Over 2 threads" }),
  ).toBeChecked();
  await expect(page.getByText(/Finished size: 4 × 4 in/)).toBeVisible({
    timeout: 20_000,
  });
  await over.getByRole("radio", { name: "Over 1 thread" }).click();
  await expect(page.getByText(/Finished size: 2 × 2 in/)).toBeVisible({
    timeout: 20_000,
  });

  for (const name of [
    "Aida",
    "Hardanger",
    "Evenweave",
    "Plastic canvas",
    "Perforated paper",
    "Waste canvas",
    "Binca",
    "Klostern",
  ]) {
    await expect(types.getByRole("radio", { name, exact: true })).toBeVisible({
      timeout: 20_000,
    });
  }
});

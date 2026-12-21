import { expect, test, type Page } from "@playwright/test";

// StitchHaven (ADR 0027): "Crop to the subject" appears when StitchHaven finds a
// clear main subject. The subject answer is faked so the test doesn't depend on
// the model file; the picture is drawn in the test (synthetic).
async function drawBird(page: Page): Promise<Buffer> {
  const dataUrl = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 400;
    canvas.height = 300;
    const g = canvas.getContext("2d")!;
    g.fillStyle = "#d6dee6";
    g.fillRect(0, 0, 400, 300);
    g.fillStyle = "#c45c28";
    g.beginPath();
    g.ellipse(270, 180, 50, 28, 0, 0, Math.PI * 2);
    g.fill();
    return canvas.toDataURL("image/png");
  });
  return Buffer.from(dataUrl.split(",")[1]!, "base64");
}

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("csh.language", "en"));
});

async function upload(page: Page, found: boolean): Promise<void> {
  await page.route("**/api/create/designs/*/subject", (route) =>
    route.fulfill({
      json: found
        ? { found: true, crop: { x: 0.5, y: 0.45, w: 0.35, h: 0.3 } }
        : { found: false, crop: null },
    }),
  );
  await page.goto("/");
  await page
    .getByRole("navigation")
    .getByRole("button", { name: "Create" })
    .or(page.getByRole("navigation").getByRole("link", { name: "Create" }))
    .first()
    .click();
  await page.locator('input[type="file"]').setInputFiles({
    name: "Bird.png",
    mimeType: "image/png",
    buffer: await drawBird(page),
  });
  await expect(page.locator(".sh-crop img")).toBeVisible();
}

test("Crop to the subject shows when a subject is found", async ({ page }) => {
  await upload(page, true);
  const button = page.getByRole("button", { name: "Crop to the subject" });
  await expect(button).toBeVisible();
  await button.click();
  await expect(
    page.getByRole("switch", { name: "Leave the background unstitched" }),
  ).toBeVisible();
});

test("no Crop to the subject without a subject", async ({ page }) => {
  await upload(page, false);
  await expect(
    page.getByRole("button", { name: "Whole picture" }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Crop to the subject" }),
  ).toHaveCount(0);
});

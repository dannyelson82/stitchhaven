import { expect, test, type Page } from "@playwright/test";

// StitchHaven (ADR 0029): lettering in the picture is found and kept sharp, and the
// report says so. The picture is drawn in the test (synthetic).
async function drawSign(page: Page): Promise<Buffer> {
  const dataUrl = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 900;
    canvas.height = 400;
    const g = canvas.getContext("2d")!;
    g.fillStyle = "#d2783c";
    g.fillRect(0, 0, 900, 400);
    g.fillStyle = "#1e2846";
    g.fillRect(60, 140, 780, 90);
    g.fillStyle = "#f0e6d2";
    g.font = "bold 56px sans-serif";
    g.fillText("HELLO WORLD 2026", 90, 205);
    return canvas.toDataURL("image/png");
  });
  return Buffer.from(dataUrl.split(",")[1]!, "base64");
}

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("csh.language", "en"));
});

test("lettering is kept sharp and too-small letters ask for a wider chart", async ({
  page,
}) => {
  test.setTimeout(120_000);
  await page.goto("/");
  await page
    .getByRole("navigation")
    .getByRole("button", { name: "Create" })
    .or(page.getByRole("navigation").getByRole("link", { name: "Create" }))
    .first()
    .click();
  await page.locator('input[type="file"]').setInputFiles({
    name: "Sign.png",
    mimeType: "image/png",
    buffer: await drawSign(page),
  });
  await expect(page.locator(".sh-crop img")).toBeVisible();
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByRole("slider", { name: "Width" }).fill("60");
  await page.getByRole("button", { name: "Make 3 versions" }).click();
  await expect(
    page.getByRole("radiogroup", { name: "Pick a version" }).getByRole("radio"),
  ).toHaveCount(3, { timeout: 90_000 });
  await expect(page.getByText(/^Lettering kept sharp: 1 line/)).toBeVisible();
  await expect(
    page.getByText(
      /too small to read clearly at this size\. About \d+ stitches across/,
    ),
  ).toBeVisible();
});

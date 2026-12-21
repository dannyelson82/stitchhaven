import { expect, test, type Page } from "@playwright/test";

// StitchHaven: Pick a version → View full screen: zoom, switch versions, pick one.
// The picture is drawn in the test (synthetic).
async function drawPicture(page: Page): Promise<Buffer> {
  const dataUrl = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 400;
    canvas.height = 300;
    const g = canvas.getContext("2d")!;
    g.fillStyle = "#c7dbe9";
    g.fillRect(0, 0, 400, 300);
    g.fillStyle = "#e0782c";
    g.beginPath();
    g.arc(200, 150, 100, 0, Math.PI * 2);
    g.fill();
    return canvas.toDataURL("image/png");
  });
  return Buffer.from(dataUrl.split(",")[1]!, "base64");
}

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("csh.language", "en"));
});

test("a version can be viewed full screen, zoomed and picked", async ({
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
    name: "Orange.png",
    mimeType: "image/png",
    buffer: await drawPicture(page),
  });
  await expect(page.locator(".sh-crop img")).toBeVisible();
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByRole("slider", { name: "Width" }).fill("60");
  await page.getByRole("button", { name: "Make 3 versions" }).click();
  const versions = page
    .getByRole("radiogroup", { name: "Pick a version" })
    .first();
  await expect(versions.getByRole("radio")).toHaveCount(3, { timeout: 60_000 });

  await page.getByRole("button", { name: "View full screen" }).click();
  const viewer = page.getByRole("dialog", { name: /full screen/ });
  await expect(viewer).toBeVisible();
  await expect(
    viewer.getByRole("img", { name: "The chart, stitch by stitch" }),
  ).toBeVisible();
  await expect(viewer.getByText("100%")).toBeVisible();
  await viewer.getByRole("button", { name: "Zoom in" }).click();
  await expect(viewer.getByText("150%")).toBeVisible();
  await viewer.getByRole("button", { name: "Fit" }).click();
  await expect(viewer.getByText("100%")).toBeVisible();

  const tabs = viewer.getByRole("radiogroup", { name: "Pick a version" });
  await tabs.getByRole("radio", { name: "Detailed" }).click();
  await expect(tabs.getByRole("radio", { name: "Detailed" })).toHaveAttribute(
    "aria-checked",
    "true",
  );
  await viewer.getByRole("button", { name: "Use this version" }).click();
  await expect(viewer).toHaveCount(0);
  await expect(
    versions.getByRole("radio", { name: /Detailed/ }),
  ).toHaveAttribute("aria-checked", "true");

  await page.getByRole("button", { name: "View full screen" }).click();
  await expect(page.getByRole("dialog", { name: /full screen/ })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog", { name: /full screen/ })).toHaveCount(
    0,
  );
});

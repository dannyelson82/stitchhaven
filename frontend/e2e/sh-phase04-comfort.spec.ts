import { expect, test, type Page } from "@playwright/test";

// StitchHaven phase 0.4: parking marks sync between two devices, unpick
// flags, and the stats-by-day panel.
const DEMO_PATTERN_ID = "demo-perf-255x180";
const STORAGE = "e2e/.auth/state.json";

async function openChart(page: Page): Promise<void> {
  await page.goto(`/track/${DEMO_PATTERN_ID}`);
  await expect(page.locator("canvas.track-canvas")).toBeVisible();
}

async function tapCanvas(page: Page, fx: number, fy: number): Promise<void> {
  const box = await page.locator("canvas.track-canvas").boundingBox();
  if (box === null) throw new Error("no canvas");
  await page.mouse.click(box.x + box.width * fx, box.y + box.height * fy);
}

test.afterEach(async ({ request }) => {
  for (const path of ["parking", "unpick"]) {
    const items = (await (
      await request.get(`/api/patterns/${DEMO_PATTERN_ID}/${path}`)
    ).json()) as {
      id: string;
    }[];
    for (const item of items)
      await request.delete(
        `/api/patterns/${DEMO_PATTERN_ID}/${path}/${item.id}`,
      );
  }
});

test("a parked thread on the phone shows up on the tablet within seconds", async ({
  browser,
}) => {
  const phone = await browser.newContext({
    storageState: STORAGE,
    viewport: { width: 375, height: 812 },
  });
  const tablet = await browser.newContext({
    storageState: STORAGE,
    viewport: { width: 1024, height: 768 },
  });
  const phonePage = await phone.newPage();
  const tabletPage = await tablet.newPage();
  await openChart(phonePage);
  await openChart(tabletPage);

  await phonePage.getByRole("button", { name: "Parquer", exact: true }).click();
  await tapCanvas(phonePage, 0.5, 0.45);
  await expect(phonePage.getByText(/^DMC .+ parqué\.$/)).toBeVisible();
  const chip = phonePage.getByRole("button", { name: /^Aller à DMC / });
  await expect(chip).toBeVisible();
  const label = await chip.getAttribute("aria-label");

  const started = Date.now();
  await expect(
    tabletPage.getByRole("button", { name: label ?? "" }),
  ).toBeVisible({ timeout: 8000 });
  expect(Date.now() - started).toBeLessThan(8000);

  await phone.close();
  await tablet.close();
});

test("unpick flags a square and clears it on a second tap", async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await openChart(page);
  await page.getByRole("button", { name: "Découdre", exact: true }).click();
  await tapCanvas(page, 0.5, 0.45);
  await expect
    .poll(
      async () =>
        (
          (await (
            await request.get(`/api/patterns/${DEMO_PATTERN_ID}/unpick`)
          ).json()) as unknown[]
        ).length,
    )
    .toBe(1);
  await page.waitForTimeout(300);
  await tapCanvas(page, 0.5, 0.45);
  await expect
    .poll(
      async () =>
        (
          (await (
            await request.get(`/api/patterns/${DEMO_PATTERN_ID}/unpick`)
          ).json()) as unknown[]
        ).length,
    )
    .toBe(0);
});

test("stats show the day panel and a daily target", async ({ page }) => {
  await openChart(page);
  await page.getByRole("button", { name: "Retour" }).click();
  await page.getByRole("button", { name: "Statistiques" }).click();
  const panel = page.getByRole("region", { name: "Par jour" });
  await expect(panel).toBeVisible();
  await expect(panel.getByText("Aujourd'hui")).toBeVisible();
  await panel.getByLabel("Finir avant le").fill("2099-12-31");
  await expect(
    panel.getByText(/Brodez .+ points par jour pour finir à temps\./),
  ).toBeVisible();
});

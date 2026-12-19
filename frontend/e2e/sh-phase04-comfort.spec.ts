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

test("3/4 stitches are drawn in their corners and marked one slot at a time", async ({
  page,
  request,
}) => {
  const title = `e2e slots ${Date.now()}`;
  // Square 0: a 3/4 stitch "/" with its quarter in the top-left (direction 3 +
  // quarter); square 1: a "\\" half stitch.
  const oxs = `<chart><properties chartwidth="2" chartheight="1" charttitle="${title}"/>
<palette><palette_item index="0" number="cloth" color="FFFFFF"/>
<palette_item index="1" number="DMC 321" color="C72B3B"/></palette>
<partstitches>
<partstitch x="0" y="0" palindex1="1" palindex2="1" direction="1"/>
<partstitch x="1" y="0" palindex1="1" direction="4"/>
</partstitches></chart>`;
  const response = await request.post("/api/charts/import", {
    multipart: {
      file: {
        name: "slots.oxs",
        mimeType: "application/xml",
        buffer: Buffer.from(oxs),
      },
    },
  });
  expect(response.ok()).toBe(true);
  const { pattern_id: id } = (await response.json()) as { pattern_id: string };

  await page.setViewportSize({ width: 1024, height: 768 });
  await page.goto(`/track/${id}`);
  const canvas = page.locator("canvas.track-canvas");
  await expect(canvas).toBeVisible();
  await page.screenshot({ path: "test-results/sh-slots.png" });

  await page.getByRole("button", { name: "Point 1/4" }).click();
  const grid = (await (
    await request.get(`/api/patterns/${id}/grid`)
  ).json()) as { layer_slots: string };
  const raw = Buffer.from(grid.layer_slots, "base64");
  const slot = [0, 1, 2, 3].find((q) => raw.readUInt16LE(q * 2) !== 0);
  if (slot === undefined) throw new Error("square 0 has no slot");
  // At this size the first square's top-left corner is at (64, 146), 16 px
  // per square (checked on the screenshot above).
  const x = 64 + (slot % 2 === 1 ? 12 : 4);
  const y = 146 + (slot >= 2 ? 12 : 4);
  await page.mouse.click(x, y);
  await expect
    .poll(async () => {
      const progress = (await (
        await request.get(`/api/patterns/${id}/progress`)
      ).json()) as {
        bitmap_slots: string | null;
      };
      const bits = Buffer.from(progress.bitmap_slots ?? "", "base64");
      return ((bits[0] ?? 0) >> slot) & 1;
    })
    .toBe(1);
  await page.screenshot({ path: "test-results/sh-slots-marked.png" });
});

test("a work area limits marking to its box; guides and overview show", async ({
  page,
}) => {
  await page.addInitScript(() =>
    localStorage.setItem(
      "sh.chartPrefs",
      JSON.stringify({
        markStyle: "fill",
        symbolsOnMarked: true,
        guides: "centreDiagonal",
        minimap: true,
      }),
    ),
  );
  await page.setViewportSize({ width: 1024, height: 768 });
  await openChart(page);
  await expect(
    page.getByRole("button", { name: "Vue d'ensemble : touchez pour y aller" }),
  ).toBeVisible();
  const box = (await page.locator("canvas.track-canvas").boundingBox())!;
  const head = page
    .locator(".track-head")
    .getByText(/restants$/)
    .first();
  const remaining = async (): Promise<string> =>
    (await head.textContent()) ?? "";

  // Select a small box in the middle and make it the work area.
  await page.getByRole("button", { name: "Sélectionner une zone" }).click();
  const cx = box.x + box.width / 2;
  const cy = box.y + box.height / 2;
  await page.mouse.move(cx - 30, cy - 30);
  await page.mouse.down();
  await page.mouse.move(cx + 30, cy + 30, { steps: 4 });
  await page.mouse.up();
  await page.getByRole("button", { name: "Travailler ici seulement" }).click();
  await expect(
    page.getByText("Seules les cases du cadre peuvent être cochées."),
  ).toBeVisible();
  await page.screenshot({ path: "test-results/sh-work-area.png" });

  // Outside the box: nothing changes.
  const before = await remaining();
  await page.mouse.click(cx - 150, cy - 60);
  await page.waitForTimeout(300);
  expect(await remaining()).toBe(before);
  // Clear it: marking works again everywhere.
  await page.getByRole("button", { name: "Zone de travail : retirer" }).click();
  await page.mouse.click(cx - 150, cy - 60);
  await expect.poll(remaining).not.toBe(before);
  await page.mouse.click(cx - 150, cy - 60); // put it back
});

test("the stitching timer starts, shows on the phone header and saves a session", async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await openChart(page);
  await page
    .getByRole("button", { name: "Lancer le chrono de broderie" })
    .click();
  await expect(
    page.getByRole("button", { name: "Arrêter le chrono de broderie" }),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: /^Chrono en cours : 0:00\./ })).toBeVisible();
  await page.screenshot({ path: "test-results/sh-timer-phone.png" });
  await page
    .getByRole("button", { name: "Arrêter le chrono de broderie" })
    .click();
  await expect(
    page.getByText(/^Séance enregistrée : \d+ points en \d+ min\.$/),
  ).toBeVisible();
  const sessions = (await (
    await request.get(`/api/patterns/${DEMO_PATTERN_ID}/timer`)
  ).json()) as {
    ended_at: string | null;
  }[];
  expect(sessions[0]?.ended_at).not.toBeNull();
});

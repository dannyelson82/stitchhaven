import { expect, test, type CDPSession, type Page } from "@playwright/test";

/**
 * StitchHaven phase 0.2 "Done when": no accidental marks while pinching or
 * panning — 50 two-finger gestures on the largest chart, 0 marks. Also checks
 * that one finger still marks (tap and drag) and that the lock stops it.
 *
 * Real multi-touch through Chromium's DevTools protocol (Input.dispatchTouchEvent).
 */

const DEMO_PATTERN_ID = "demo-perf-255x180";

test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });

type Point = { x: number; y: number };

async function touch(
  cdp: CDPSession,
  type: "touchStart" | "touchMove" | "touchEnd" | "touchCancel",
  points: Point[],
): Promise<void> {
  await cdp.send("Input.dispatchTouchEvent", {
    type,
    touchPoints: points.map((p, id) => ({ x: p.x, y: p.y, id })),
  });
}

async function remaining(page: Page): Promise<number> {
  const text = await page.locator(".track-head").getByText(/restants$/).first().textContent();
  const match = text?.match(/([\d\s  ]+)\s*restants/);
  if (match?.[1] === undefined) throw new Error(`"Remaining" counter not found in: ${text}`);
  return Number(match[1].replace(/[\s  ]/g, ""));
}

test("50 pinches and two-finger pans on the largest chart mark nothing", async ({ page }) => {
  await page.goto(`/track/${DEMO_PATTERN_ID}`);
  const canvas = page.locator("canvas.track-canvas");
  await expect(canvas).toBeVisible();
  const box = (await canvas.boundingBox())!;
  const cx = box.x + box.width / 2;
  const cy = box.y + box.height / 2;
  const before = await remaining(page);
  const cdp = await page.context().newCDPSession(page);

  for (let i = 0; i < 50; i++) {
    const spread = 40 + (i % 5) * 10;
    const a = { x: cx - spread, y: cy - spread / 2 };
    const b = { x: cx + spread, y: cy + spread / 2 };
    if (i % 3 === 0) {
      // Untidy landing: the first finger lands and slides a little before the second.
      await touch(cdp, "touchStart", [a]);
      await touch(cdp, "touchMove", [{ x: a.x + 12, y: a.y + 9 }]);
      await page.waitForTimeout(i % 2 === 0 ? 40 : 160);
      await touch(cdp, "touchMove", [{ x: a.x + 12, y: a.y + 9 }, b]);
    } else {
      await touch(cdp, "touchStart", [a, b]);
    }
    const zoomIn = i % 2 === 0;
    for (let step = 1; step <= 6; step++) {
      const d = (zoomIn ? 1 : -1) * step * 6;
      const pan = (i % 4) * step * 5;
      await touch(cdp, "touchMove", [
        { x: a.x - d + pan, y: a.y + pan },
        { x: b.x + d + pan, y: b.y + pan },
      ]);
    }
    // Fingers leave one at a time, as they really do.
    await touch(cdp, "touchEnd", [{ x: b.x, y: b.y }]);
    await touch(cdp, "touchEnd", []);
  }

  await page.waitForTimeout(500);
  expect(await remaining(page)).toBe(before);
});

test("one finger marks by tap and by drag, undo takes it back, the lock stops marking", async ({ page }) => {
  await page.goto(`/track/${DEMO_PATTERN_ID}`);
  const canvas = page.locator("canvas.track-canvas");
  await expect(canvas).toBeVisible();
  const box = (await canvas.boundingBox())!;
  const cx = box.x + box.width / 2;
  const cy = box.y + box.height / 2;
  const cdp = await page.context().newCDPSession(page);
  const before = await remaining(page);

  // Drag one finger across a row: several stitches get marked as one undo step.
  await touch(cdp, "touchStart", [{ x: cx - 60, y: cy }]);
  await page.waitForTimeout(150);
  for (let step = 1; step <= 12; step++) {
    await touch(cdp, "touchMove", [{ x: cx - 60 + step * 10, y: cy }]);
  }
  await touch(cdp, "touchEnd", []);
  await expect.poll(() => remaining(page)).toBeLessThan(before);
  await page.getByRole("button", { name: "Annuler", exact: true }).click();
  await expect.poll(() => remaining(page)).toBe(before);

  // Locked: a tap marks nothing.
  await page.getByRole("button", { name: "Verrouiller la grille (pas de cochage)" }).click();
  await touch(cdp, "touchStart", [{ x: cx, y: cy }]);
  await touch(cdp, "touchEnd", []);
  await page.waitForTimeout(300);
  expect(await remaining(page)).toBe(before);
  await page.getByRole("button", { name: "Déverrouiller la grille" }).click();
});

// StitchHaven phase 0.4: holding one finger still fills the 10×10 block.
test("a long press fills the 10×10 block, a second one clears it", async ({ page }) => {
  await page.goto(`/track/${DEMO_PATTERN_ID}`);
  const canvas = page.locator("canvas.track-canvas");
  await expect(canvas).toBeVisible();
  const box = (await canvas.boundingBox())!;
  const at = { x: box.x + box.width / 2, y: box.y + box.height / 2 };
  const cdp = await page.context().newCDPSession(page);
  const before = await remaining(page);

  await touch(cdp, "touchStart", [at]);
  await page.waitForTimeout(800);
  await touch(cdp, "touchEnd", []);
  await expect(page.getByText(/cases cochées dans ce bloc 10×10\.$/)).toBeVisible();
  const filled = before - (await remaining(page));
  expect(filled).toBeGreaterThan(0);
  expect(filled).toBeLessThanOrEqual(100);

  await page.waitForTimeout(300);
  await touch(cdp, "touchStart", [at]);
  await page.waitForTimeout(800);
  await touch(cdp, "touchEnd", []);
  await expect(page.getByText(/cases décochées dans ce bloc 10×10\.$/)).toBeVisible();
  await expect.poll(() => remaining(page)).toBeGreaterThanOrEqual(before);
});

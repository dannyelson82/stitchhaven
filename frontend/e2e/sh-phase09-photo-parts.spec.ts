import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

// StitchHaven (ADR 0024): a chart in two photos, joined where they overlap. The photos
// are made up (`backend/tests/synth_chart.py`): the left 24 and right 24 columns of a
// 40 × 30 chart (8 columns overlap), each photographed at its own angle.
const here = dirname(fileURLToPath(import.meta.url));
const PART1 = readFileSync(join(here, "fixtures", "synthetic-chart-part1.jpg"));
const PART2 = readFileSync(join(here, "fixtures", "synthetic-chart-part2.jpg"));

test("two photos of one chart are joined, and a photo can be moved", async ({
  page,
}) => {
  await page.addInitScript(() => localStorage.setItem("csh.language", "en"));
  await page.goto("/");
  await page.getByRole("button", { name: "Import", exact: true }).click();
  await page.locator('input[type="file"][accept*="pdf"]').setInputFiles({
    name: "part1.jpg",
    mimeType: "image/jpeg",
    buffer: PART1,
  });
  await expect(page.getByText(/Found a grid of 24 × 30 squares/)).toBeVisible({
    timeout: 60_000,
  });
  await page.getByRole("button", { name: "Continue", exact: true }).click();

  await page
    .getByRole("button", { name: /Is the chart in more than one photo\?/ })
    .click();
  await page.locator('input[type="file"]').last().setInputFiles({
    name: "part2.jpg",
    mimeType: "image/jpeg",
    buffer: PART2,
  });
  await page.getByRole("button", { name: "Join the photos" }).click();
  await expect(
    page.getByText(/All 2 photos are joined: 40 × 30 squares/),
  ).toBeVisible({
    timeout: 60_000,
  });
  await expect(
    page.getByRole("img", { name: /Map of 2 photos/ }),
  ).toBeVisible();
  await page.screenshot({
    path: "test-results/sh-photo-parts.png",
    fullPage: true,
  });

  // Photo 2 one square to the right: the chart is a column wider; and back.
  await page
    .getByRole("combobox", { name: "Photo", exact: true })
    .selectOption("2");
  await page.getByRole("button", { name: "Move right" }).click();
  await expect(page.getByText(/41 × 30 squares/)).toBeVisible();
  await page.getByRole("button", { name: "Move left" }).click();
  await expect(page.getByText(/40 × 30 squares/)).toBeVisible();
});

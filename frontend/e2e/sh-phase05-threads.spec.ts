import { expect, test } from "@playwright/test";

// StitchHaven phase 0.5: shopping list, stash, calibration ("match to my
// card") changing the colour everywhere, and the brand converter.
const DEMO_PATTERN_ID = "demo-perf-255x180";

test.afterEach(async ({ request }) => {
  await request.delete("/api/threads/DMC/310/calibration");
  await request.put("/api/stash/DMC/310", { data: { skeins: 0 } });
});

test("threads: shopping list, stash, calibration and converter", async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page
    .getByRole("navigation")
    .getByRole("button", { name: "Fils" })
    .or(page.getByRole("navigation").getByRole("link", { name: "Fils" }))
    .first()
    .click();
  await expect(page.getByRole("heading", { name: "Fils" })).toBeVisible();

  // Shopping: the demo chart needs thread.
  await expect(page.getByText(/^Acheter \d+ échevettes$/)).toBeVisible();
  const shopping = page.getByRole("list", { name: "Courses" });
  const row310 = shopping.getByRole("listitem").filter({ hasText: "DMC 310" });
  await expect(row310).toContainText("en stock 0");
  await page.screenshot({ path: "test-results/sh-threads-shopping.png" });

  // Stash: add 310 twice; the shopping list now counts them.
  await page.getByRole("tab", { name: "Mon stock" }).click();
  await page
    .getByRole("textbox", { name: "Ajouter un fil DMC à votre stock" })
    .fill("310");
  await page.getByRole("button", { name: "Ajouter", exact: true }).click();
  await page
    .getByRole("button", { name: "Une échevette de plus de 310" })
    .click();
  await expect(page.getByLabel("2 échevettes")).toBeVisible();
  await page.getByRole("tab", { name: "Courses" }).click();
  await expect(
    shopping.getByRole("listitem").filter({ hasText: "DMC 310" }),
  ).toContainText("en stock 2");

  // Calibration: make 310 lighter and save; the chart's palette follows.
  const before = (
    (await (await request.get(`/api/patterns/${DEMO_PATTERN_ID}`)).json()) as {
      palette: { code: string; rgb_hex: string }[];
    }
  ).palette.find((entry) => entry.code === "310")!.rgb_hex;
  await page.getByRole("tab", { name: "Couleurs" }).click();
  await expect(page.getByText(/^0 couleurs vérifiées sur 525$/)).toBeVisible();
  await page.getByRole("listitem", { name: /^DMC 310 / }).click();
  const swatch = page.getByTestId("calibrate-swatch");
  const start = await swatch.getAttribute("data-hex");
  for (let i = 0; i < 6; i++)
    await page.getByRole("button", { name: "Plus clair" }).click();
  await expect(swatch).not.toHaveAttribute("data-hex", start ?? "");
  const chosen = await swatch.getAttribute("data-hex");
  await page.screenshot({ path: "test-results/sh-threads-calibrate.png" });
  await page
    .getByRole("button", { name: "C'est pareil : enregistrer" })
    .click();
  await expect(page.getByText(/^1 couleurs vérifiées sur 525$/)).toBeVisible();
  const after = (
    (await (await request.get(`/api/patterns/${DEMO_PATTERN_ID}`)).json()) as {
      palette: { code: string; rgb_hex: string }[];
    }
  ).palette.find((entry) => entry.code === "310")!.rgb_hex;
  expect(after).not.toBe(before);
  expect(after).toBe(chosen);

  // Converter: DMC 310 is Anchor 403.
  await page.getByRole("tab", { name: "Convertir" }).click();
  await page.getByRole("textbox", { name: "Numéro du fil DMC" }).fill("310");
  await page.getByRole("button", { name: "Convertir", exact: true }).click();
  await expect(
    page.getByRole("list", { name: "Fils correspondants" }),
  ).toContainText("Anchor 403");
});

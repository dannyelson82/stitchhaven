import { expect, test, type Page } from "@playwright/test";

// StitchHaven (ADR 0026): Settings → AI and "Ask AI for suggestions" in Create.
// No model in CI: the AI server's answers are faked here; the settings are real.
test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("csh.language", "en"));
});

async function openSettings(page: Page) {
  await page.goto("/");
  await page
    .getByRole("navigation")
    .getByRole("button", { name: "Settings" })
    .or(page.getByRole("navigation").getByRole("link", { name: "Settings" }))
    .first()
    .click();
}

const REVIEW = {
  source: "ai:qwen3-vl:4b-instruct",
  model: "qwen3-vl:4b-instruct",
  seconds: 6.2,
  cached: false,
  suggestions: [
    {
      kind: "colour",
      area: "top_right",
      text: "The sun is too pale; use a warmer yellow.",
    },
    { kind: "size", area: "whole", text: "Try 80 stitches wide." },
  ],
};

test("an admin sets up AI and gets suggestions in Create", async ({ page }) => {
  test.setTimeout(90_000);
  await openSettings(page);
  const panel = page.getByRole("region", { name: "AI (optional)" });
  await expect(panel).toBeVisible();
  // Start from AI off, whatever an earlier run saved.
  await panel.getByRole("radio", { name: "Off" }).click();
  const save = panel.getByRole("button", { name: "Save" });
  if (await save.isEnabled()) {
    await save.click();
    await expect(save).toBeDisabled();
  }
  await panel.getByRole("radio", { name: "Ollama" }).click();
  await panel
    .getByRole("textbox", { name: "Server address" })
    .fill("http://127.0.0.1:11434");
  await expect(
    panel.getByText("Save before checking or testing."),
  ).toBeVisible();
  await panel.getByRole("button", { name: "Save" }).click();
  await expect(panel.getByRole("button", { name: "Save" })).toBeDisabled();

  await page.route("**/api/ai/check", (route) =>
    route.fulfill({
      json: {
        reachable: true,
        error: null,
        message: null,
        models: ["glm-ocr:latest", "qwen3-vl:8b"],
        missing: ["qwen3-vl:4b-instruct"],
      },
    }),
  );
  await panel.getByRole("button", { name: "Check connection" }).click();
  await expect(
    panel.getByText("Connected. The server has 2 model(s)."),
  ).toBeVisible();
  await expect(
    panel.getByText("Not on the server yet: qwen3-vl:4b-instruct"),
  ).toBeVisible();
  await expect(panel.getByRole("button", { name: "Download" })).toBeVisible();

  await page.route("**/api/ai/test", (route) =>
    route.fulfill({ json: REVIEW }),
  );
  await panel.getByRole("button", { name: "Test on a sample" }).click();
  await expect(panel.getByText("AI · experimental")).toBeVisible();
  await page.screenshot({
    path: "test-results/sh-ai-settings.png",
    fullPage: true,
  });

  // Create: the button appears because AI is on.
  await page
    .getByRole("navigation")
    .getByRole("button", { name: "Create" })
    .or(page.getByRole("navigation").getByRole("link", { name: "Create" }))
    .first()
    .click();
  const png = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 320;
    canvas.height = 240;
    const g = canvas.getContext("2d")!;
    g.fillStyle = "#7aaee0";
    g.fillRect(0, 0, 320, 240);
    g.fillStyle = "#ffd36e";
    g.beginPath();
    g.arc(250, 60, 30, 0, Math.PI * 2);
    g.fill();
    g.fillStyle = "#4e7a3c";
    g.fillRect(0, 170, 320, 70);
    return canvas.toDataURL("image/png").split(",")[1]!;
  });
  await page.locator('input[type="file"]').setInputFiles({
    name: "Sun.png",
    mimeType: "image/png",
    buffer: Buffer.from(png, "base64"),
  });
  await expect(page.locator(".sh-crop img")).toBeVisible();
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByRole("button", { name: "Make 3 versions" }).click();
  await expect(
    page.getByRole("radiogroup", { name: "Pick a version" }).getByRole("radio"),
  ).toHaveCount(3, { timeout: 60_000 });

  let asked = 0;
  await page.route("**/api/create/designs/*/versions/*/review", (route) => {
    asked += 1;
    return route.fulfill({ json: REVIEW });
  });
  await page.getByRole("button", { name: "Ask AI for suggestions" }).click();
  const list = page.getByLabel("Suggestions");
  await expect(
    list.getByText("The sun is too pale; use a warmer yellow."),
  ).toBeVisible();
  await expect(list.getByText("Colour · top right")).toBeVisible();
  await expect(list.getByText(/only suggestions/)).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Ask AI for suggestions" }),
  ).toHaveCount(0);
  expect(asked).toBe(1);
  await page.screenshot({
    path: "test-results/sh-ai-create.png",
    fullPage: true,
  });

  // Turn AI off again so other tests see the default.
  await openSettings(page);
  await panel.getByRole("radio", { name: "Off" }).click();
  await panel.getByRole("button", { name: "Save" }).click();
  await expect(panel.getByRole("button", { name: "Save" })).toBeDisabled();
});

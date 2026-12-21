import { type APIRequestContext, expect, test } from "@playwright/test";

// StitchHaven (ADR 0011): an admin makes an invite link, someone uses it to create
// their own account, their library is private, and a shared chart arrives as their
// own copy marked "Partagé par".
const DEMO_PATTERN_ID = "demo-perf-255x180";
const GUEST = "e2e-guest";
const PASSWORD = "guest-password-123";

async function removeGuest(request: APIRequestContext): Promise<void> {
  const users = (await (await request.get("/api/admin/users")).json()) as Array<{
    id: string;
    username: string;
  }>;
  for (const user of users.filter((u) => u.username === GUEST)) {
    await request.delete(`/api/admin/users/${user.id}?charts=delete`);
  }
  const invites = (await (await request.get("/api/admin/invites")).json()) as Array<{
    id: string;
    note: string | null;
  }>;
  for (const invite of invites.filter((i) => i.note === "Invité e2e")) {
    await request.delete(`/api/admin/invites/${invite.id}`);
  }
}

test.beforeEach(async ({ request }) => removeGuest(request));
test.afterEach(async ({ request }) => removeGuest(request));

test("invite link, private library and sharing a chart", async ({ page, browser, request }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/settings");
  const people = page.getByTestId("sh-people");
  await expect(people.getByText("Personnes", { exact: true })).toBeVisible();
  await expect(people.getByText("e2e-admin")).toBeVisible();

  // Make an invite link.
  await people.getByLabel("Pour qui ? (facultatif)").fill("Invité e2e");
  await people.getByRole("button", { name: "Créer un lien" }).click();
  const linkBox = page.getByTestId("sh-invite-link").getByRole("textbox");
  await expect(linkBox).toHaveValue(/\/invite\/[A-Za-z0-9_-]{16,}$/);
  const link = await linkBox.inputValue();
  await expect(people.getByText("Invité e2e")).toBeVisible();
  await page.screenshot({ path: "test-results/sh-people-settings.png", fullPage: true });

  // The guest opens it in their own browser and creates an account.
  const guestContext = await browser.newContext({
    viewport: { width: 390, height: 844 },
    storageState: { cookies: [], origins: [] },
    extraHTTPHeaders: {},
  });
  await guestContext.addInitScript(() => localStorage.setItem("sh.walkthroughDone", "1"));
  // StitchHaven: the app starts in English; this test reads the French texts.
  await guestContext.addInitScript(() => localStorage.setItem("csh.language", "fr"));
  const guest = await guestContext.newPage();
  await guest.goto(new URL(link).pathname);
  await expect(guest.getByRole("heading", { name: "Créer votre compte" })).toBeVisible();
  await guest.screenshot({ path: "test-results/sh-people-invite.png" });
  await guest.locator('input[autocomplete="username"]').fill(GUEST);
  const passwords = guest.locator('input[autocomplete="new-password"]');
  await passwords.nth(0).fill(PASSWORD);
  await passwords.nth(1).fill(PASSWORD);
  await guest.getByRole("button", { name: "Créer le compte" }).click();
  await expect(guest).toHaveURL(/\/$/);

  // Their library doesn't show the admin's charts.
  const guestCharts = (await (await guest.request.get("/api/patterns")).json()) as unknown[];
  expect(guestCharts).toEqual([]);
  await guest.goto("/settings");
  await expect(guest.getByTestId("sh-people")).toHaveCount(0);


  // The admin shares the demo chart from the library menu.
  const demo = (await (await request.get(`/api/patterns/${DEMO_PATTERN_ID}`)).json()) as { name: string };
  await page.goto("/");
  await page.getByRole("button", { name: `Actions pour « ${demo.name} »` }).click();
  const sheet = page.getByRole("dialog", { name: `Actions pour « ${demo.name} »` });
  await sheet.getByRole("button", { name: "Partager avec…" }).click();
  await sheet.getByRole("button", { name: GUEST }).click();
  await expect(sheet.getByRole("button", { name: `Envoyé à ${GUEST}` })).toBeVisible();
  await page.screenshot({ path: "test-results/sh-people-share.png" });

  // The guest now has their own copy, marked as shared.
  await guest.goto("/");
  await expect(guest.getByText("Partagé par e2e-admin")).toBeVisible();
  await guest.screenshot({ path: "test-results/sh-people-shared-copy.png" });
  await guestContext.close();
});

// Ticket 067, `served` project: Django serves the built app with its real headers.
import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { flatWithOpenGuest, lookAtLink, tokenShown } from "./groupAccess";
import { HOME, loginAsFixtureUser, resetFixture, shot } from "./helpers";

/** Every policy violation of every page this context opens, from before its first script. */
async function watchPolicy(page: Page): Promise<string[]> {
  const seen: string[] = [];
  await page.exposeFunction("__violation", (text: string) => seen.push(text));
  await page.addInitScript(() => {
    document.addEventListener("securitypolicyviolation", (e) => {
      (window as unknown as { __violation: (t: string) => void }).__violation(`${location.pathname}: ${e.violatedDirective} ${e.blockedURI}`);
    });
  });
  return seen;
}

test("test_policy_stops_an_inline_script_and_the_watch_sees_it", async ({ page }) => {
  const seen = await watchPolicy(page);
  const response = await page.goto("/login");
  expect(response!.headers()["content-security-policy"]).toContain("default-src 'self'");
  await page.evaluate(() => {
    const s = document.createElement("script");
    s.textContent = "window.__ran = true";
    document.head.appendChild(s);
  });
  await expect.poll(() => seen).toHaveLength(1);
  expect(await page.evaluate(() => "__ran" in window)).toBe(false);
});

for (const [name, viewport] of [
  ["phone", { width: 390, height: 844 }],
  ["desktop", { width: 1440, height: 900 }],
] as const) {
  test(`test_no_page_breaks_the_policy_${name}`, async ({ browser }) => {
    test.setTimeout(120_000);
    resetFixture("--with-year-review", "--with-bank-formats");
    const context = await browser.newContext({ viewport, isMobile: false, hasTouch: false });
    const page = await context.newPage();
    const seen = await watchPolicy(page);
    for (const path of ["/login", "/forgot", "/reset/MQ/abc", "/verify/abc", "/confirm-email/abc", "/sign-up/abc","/join/abc"]) {
      await page.goto(path);
      await page.waitForLoadState("networkidle");
    }
    await loginAsFixtureUser(page);
    const g = `/g/${HOME}`;
    const paths = [
      "/groups",
      "/settings",
      "/import",
      "/settings/bank-formats/new",
      ...["expenses", "balances", "recurring", "insights", "insights/year?year=2025", "settings", "bank-import"].map((p) => `${g}/${p}`),
    ];
    for (const path of paths) {
      await page.goto(path);
      await page.waitForLoadState("networkidle");
      await expect(page.locator("#root")).not.toBeEmpty();
    }
    // The image is a canvas turned into a blob and downloaded; the print view brings its own styles.
    await page.goto(`${g}/insights/year?year=2025`);
    await page.getByRole("button", { name: "Share", exact: true }).click();
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: /image/i }).click();
    await download;
    await page.evaluate(() => (window.print = () => undefined));
    await page.getByRole("button", { name: "Print or save as PDF" }).click();
    await page.emulateMedia({ media: "print" });
    await expect(page.getByTestId("review-print")).toBeVisible();
    expect(seen).toEqual([]);
    await context.close();
  });
}

test("test_replace_link_on_the_phone", async ({ page, browser }, testInfo) => {
  resetFixture();
  await loginAsFixtureUser(page);
  const flat = await flatWithOpenGuest(page, browser, "Gil");
  await page.goto(`/g/${flat.id}/settings`);
  expect(await tokenShown(page)).toBe(flat.share_token);
  await shot(page, testInfo, "067", "-settings");
  await page.getByRole("button", { name: "Replace link" }).click();
  const sheet = page.getByRole("dialog", { name: "Replace the share link?" });
  await expect(sheet).toContainText("The old link stops working. People already in the group stay.");
  await shot(page, testInfo, "067", "-question");
  await sheet.getByRole("button", { name: "Replace link" }).click();
  await expect(sheet).toHaveCount(0);
  await expect(page.getByTestId("share-url")).not.toContainText(flat.share_token);
  const fresh = await tokenShown(page);
  expect(await lookAtLink(browser, flat.share_token)).toBe(404);
  expect(await lookAtLink(browser, fresh)).toBe(200);
  await flat.guest.reload();
  await expect(flat.guest.getByRole("heading", { name: "Flat" }).first()).toBeVisible();
  await flat.guest.goto(`/join/${flat.share_token}`);
  await expect(flat.guest.getByText(/not valid|not found|does not exist/i).first()).toBeVisible();
});

test("test_end_access_on_the_phone_closes_the_open_page", async ({ page, browser }, testInfo) => {
  resetFixture();
  await loginAsFixtureUser(page);
  const flat = await flatWithOpenGuest(page, browser, "Gil");
  await page.goto(`/g/${flat.id}/settings`);
  await page.getByRole("button", { name: "End access of Gil" }).click();
  const sheet = page.getByRole("dialog", { name: "End Gil's access?" });
  await expect(sheet).toContainText("Their name, expenses and balance stay.");
  await shot(page, testInfo, "067", "-question");
  await sheet.getByRole("button", { name: "End access" }).click();
  await expect(page.getByTestId(`member-${flat.memberId}`)).toContainText("Gil · access ended");
  await expect(page.getByRole("button", { name: "End access of Gil" })).toHaveCount(0);
  await shot(page, testInfo, "067", "-after");
  expect(await tokenShown(page)).not.toBe(flat.share_token);
  // The guest still has the page open: the next tap finds nothing.
  await flat.guest.getByRole("link", { name: "Balances" }).or(flat.guest.getByRole("link", { name: "Settings" })).first().click();
  await flat.guest.reload();
  await expect(flat.guest.getByRole("heading", { name: "Flat" })).toHaveCount(0);
  expect((await flat.guest.request.get(`/api/groups/${flat.id}/`)).status()).toBe(404);
  expect(await lookAtLink(browser, flat.share_token)).toBe(404);
});

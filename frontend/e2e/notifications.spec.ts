import path from "node:path";

import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { HOME, loginAsFixtureUser, resetFixture, seedExpense } from "./helpers";

// Ticket 033. Push is stubbed at the service-worker boundary: headless Chromium has no push
// service, so PushManager.subscribe/getSubscription return a fake subscription whose endpoint
// passes the server's allowlist. The server never sends in E2E mode.
test.beforeEach(() => resetFixture());

const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/033");
const FAKE_ENDPOINT = "https://fcm.googleapis.com/fcm/send/e2e-fake";

async function stubPush(page: Page) {
  await page.context().grantPermissions(["notifications"]);
  await page.addInitScript((endpoint) => {
    const KEY = "e2e-fake-push";
    const fake = () => ({
      endpoint,
      expirationTime: null,
      options: {},
      toJSON: () => ({ endpoint, keys: { p256dh: "BPk-e2e-p256dh", auth: "e2e-auth" } }),
      unsubscribe: async () => {
        localStorage.removeItem(KEY);
        return true;
      },
    });
    // CI's headless shell reports "denied" whatever grantPermissions says; a real browser that
    // was granted reports "granted", which is what the page is built against.
    Object.defineProperty(Notification, "permission", { configurable: true, get: () => "granted" });
    Notification.requestPermission = async () => "granted";
    PushManager.prototype.getSubscription = async function () {
      return (localStorage.getItem(KEY) ? fake() : null) as unknown as PushSubscription;
    };
    PushManager.prototype.subscribe = async function () {
      localStorage.setItem(KEY, "1");
      return fake() as unknown as PushSubscription;
    };
  }, FAKE_ENDPOINT);
}

const section = (page: Page) => page.getByTestId("notifications");

// 058: notifications are about you, not a group: they live in the app Settings.
async function openSettings(page: Page) {
  await page.goto("/settings");
  await page.evaluate(() => navigator.serviceWorker.ready);
  await expect(section(page)).toBeVisible();
}

test("test_enable_notifications_and_toggles_persist", async ({ page }) => {
  await stubPush(page);
  await loginAsFixtureUser(page);
  await openSettings(page);
  await expect(section(page).getByTestId("device-state")).toHaveText("Off for this device.");
  // Defaults from the ticket: all on except the weekly summary.
  await expect(page.getByTestId("pref-expenses")).toBeChecked();
  await expect(page.getByTestId("pref-payments")).toBeChecked();
  await expect(page.getByTestId("pref-budgets")).toBeChecked();
  await expect(page.getByTestId("pref-weekly")).not.toBeChecked();
  await section(page).scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(SHOTS, "settings-notifications.png") });

  const posted = page.waitForResponse((r) => r.url().endsWith("/api/push/subscriptions") && r.request().method() === "POST");
  await page.getByRole("button", { name: "Enable on this device" }).click();
  const response = await posted;
  expect(response.status()).toBe(201);
  expect(response.request().postDataJSON()).toEqual({ endpoint: FAKE_ENDPOINT, keys: { p256dh: "BPk-e2e-p256dh", auth: "e2e-auth" } });
  await expect(page.getByRole("button", { name: "Turn off on this device" })).toBeVisible();

  for (const key of ["weekly", "expenses"]) {
    const saved = page.waitForResponse((r) => r.url().endsWith("/api/notifications") && r.request().method() === "PATCH");
    await page.getByTestId(`pref-${key}`).click();
    expect((await saved).status()).toBe(200);
  }
  await page.reload();
  await expect(section(page)).toBeVisible();
  await expect(section(page).getByTestId("device-state")).toHaveText("On for this device.");
  await expect(page.getByTestId("pref-weekly")).toBeChecked();
  await expect(page.getByTestId("pref-expenses")).not.toBeChecked();
  await expect(page.getByTestId("pref-payments")).toBeChecked();
  await section(page).scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(SHOTS, "settings-notifications-enabled.png") });
});

test("test_sign_out_forgets_this_device", async ({ page }) => {
  await stubPush(page);
  await loginAsFixtureUser(page);
  await openSettings(page);
  await page.getByRole("button", { name: "Enable on this device" }).click();
  await expect(page.getByRole("button", { name: "Turn off on this device" })).toBeVisible();

  await page.goto("/groups");
  const deleted = page.waitForRequest((r) => r.url().endsWith("/api/push/subscriptions") && r.method() === "DELETE");
  await page.getByRole("button", { name: "Sign out" }).click();
  expect((await deleted).postDataJSON()).toEqual({ endpoint: FAKE_ENDPOINT });
  await expect(page).toHaveURL(/\/login$/);
  expect(await page.evaluate(() => localStorage.getItem("e2e-fake-push"))).toBeNull();
});

test("test_push_link_highlights_the_expense", async ({ page }) => {
  await loginAsFixtureUser(page);
  const made = await seedExpense(page, { description: "Pizza", amount_cents: 4210 });
  await page.goto(`/g/${HOME}/expenses#expense-${made.id}`);
  await expect(page.locator(`#expense-${made.id}`)).toHaveAttribute("data-highlight", "true");
  await expect(page.locator(`#expense-${made.id}`)).toContainText("Pizza");
});

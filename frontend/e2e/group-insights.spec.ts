// Ticket 051: Insights inside every group, the scope switch, the main group setting and the
// one-time "make it your main group" prompt. Seed: `e2e_reset --with-insights` (Home with
// literal 2024–2026 figures; "Rome trip" linked into Home: 900.00 on 1 Jul + 720.00 on 5 Jul).
import path from "node:path";

import type { Browser, Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { apiCall, expectNoHorizontalScroll, HOME, loginAsFixtureUser, resetFixture } from "./helpers";

test.beforeEach(() => resetFixture("--with-insights"));

const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/051");

async function snap(page: Page, name: string) {
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await page.screenshot({ path: path.join(SHOTS, `${name}-${mode}.png`) });
  }
  await page.emulateMedia({ colorScheme: "light" });
}

type Report = { total_cents: number; rows: { key: string; cents: number }[] };

async function romeId(page: Page): Promise<number> {
  const groups = (await apiCall(page, "GET", "/groups/")) as { id: number; name: string }[];
  return groups.find((g) => g.name === "Rome trip")!.id;
}

const card = (page: Page, name: string) => page.getByRole("region", { name });

test("test_trip_group_shows_by_day_and_home_scope_does_not", async ({ page }) => {
  await loginAsFixtureUser(page);
  const rome = await romeId(page);
  await page.goto(`/g/${rome}/insights`);
  await expect(page.getByTestId("insights-title")).toHaveText("Rome trip");
  // A past trip opens on the month of its last expense.
  await expect(page.getByTestId("period")).toHaveText("July 2026");
  const api = (await apiCall(page, "GET", `/groups/${rome}/analytics/?from=2026-07-01&to=2026-07-31`)) as Report;
  expect(api.total_cents).toBe(162000);
  await expect(page.getByTestId("hero-total")).toHaveText("1,620.00");
  const byDay = card(page, "By day");
  await expect(byDay.getByTestId("day-span")).toHaveText("5 days · 1 Jul – 5 Jul · 324.00 / day on average");
  await expect(byDay.getByTestId("tallest-day")).toHaveText(["1 Jul900.00", "5 Jul720.00"]);
  await expectNoHorizontalScroll(page);
  await snap(page, "trip-insights-by-day");

  await page.getByRole("group", { name: "Insights scope" }).getByRole("button", { name: "Home" }).click();
  // Home keeps today's period (plan §4): its own page, with no By day card.
  await expect(page.getByText(/Home \+ linked trips/)).toBeVisible();
  await expect(page.getByTestId("insights-title")).toHaveCount(0);
  await expect(card(page, "By day")).toHaveCount(0);
  await snap(page, "scope-switch-home");
  // Remembered on this device.
  await page.reload();
  await expect(page.getByText(/Home \+ linked trips/)).toBeVisible();
  await expect(page.getByRole("group", { name: "Insights scope" }).getByRole("button", { name: "Home" })).toHaveAttribute("aria-pressed", "true");
});

test("test_home_group_scope_shows_the_groups_own_numbers", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/insights?view=month&period=2026-11`);
  const api = (await apiCall(page, "GET", `/groups/${HOME}/analytics/?from=2026-11-01&to=2026-11-30`)) as Report;
  await expect(page.getByTestId("hero-total")).toHaveText("1,672.80");
  expect(api.total_cents).toBe(167280);
  // Home spans 2024–2026: Year over year shows, By day does not (> 60 days).
  await expect(card(page, "Year over year")).toBeVisible();
  await expect(card(page, "By day")).toHaveCount(0);
  // 063: "Who spent on what" is a link to Compare people, which shows the same share.
  await card(page, "Who spent on what").getByRole("button", { name: "Compare people" }).click();
  await expect(page.getByRole("link", { name: /^Alice spent: 836.40/ })).toBeVisible();
});

async function freshPage(browser: Browser) {
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  return context.newPage();
}

test("test_guest_sees_group_insights_without_home", async ({ page, browser }) => {
  await loginAsFixtureUser(page);
  const rome = await romeId(page);
  const detail = (await apiCall(page, "GET", `/groups/${rome}/`)) as { share_token: string };
  const guest = await freshPage(browser);
  await guest.goto(`/join/${detail.share_token}`);
  await guest.getByLabel("Your name").fill("Gus");
  await guest.getByRole("button", { name: "Join", exact: true }).click();
  await expect(guest).toHaveURL(/\/g\/\d+\/expenses$/);
  await guest.getByRole("navigation", { name: "Group" }).getByRole("link", { name: "Insights" }).click();
  await expect(guest.getByTestId("insights-title")).toHaveText("Rome trip");
  await expect(guest.getByRole("group", { name: "Insights scope" })).toHaveCount(0);
  await expect(guest.getByTestId("needs-main")).toHaveCount(0);
  await expect(card(guest, "By day")).toBeVisible();
});

test("test_cami_joins_home_by_link_and_says_yes_to_main_group", async ({ page, browser }) => {
  await loginAsFixtureUser(page);
  await apiCall(page, "POST", `/groups/${HOME}/members/`, { display_name: "Cami" });
  const home = (await apiCall(page, "GET", `/groups/${HOME}/`)) as { share_token: string };
  const cami = await freshPage(browser);
  await cami.goto(`/join/${home.share_token}`);
  await cami.getByRole("button", { name: "Cami", exact: true }).click();
  await expect(cami).toHaveURL(/\/g\/\d+\/expenses$/);
  await cami.getByRole("region", { name: "Guest" }).getByRole("button", { name: "Create account" }).click();
  const sheet = cami.getByRole("dialog", { name: "Create account" });
  await sheet.getByLabel("Your name").fill("Cami");
  await sheet.getByLabel("Email").fill("cami@example.com");
  await sheet.getByLabel("Password").fill("password1234cami");
  await sheet.getByRole("button", { name: "Create account" }).first().click();
  await expect(sheet).toHaveCount(0);

  const prompt = cami.getByRole("region", { name: "Main group" });
  await expect(prompt).toContainText("Make Home your main group (Home)?");
  await expectNoHorizontalScroll(cami);
  await snap(cami, "join-prompt");
  await prompt.getByRole("button", { name: "Yes" }).click();
  await expect(prompt).toHaveCount(0);
  const me = (await apiCall(cami, "GET", "/me")) as { profile: { main_group_id: number } };
  expect(me.profile.main_group_id).toBe(HOME);

  await cami.goto(`/g/${HOME}/insights?view=month&period=2026-11`);
  await cami.getByRole("group", { name: "Insights scope" }).getByRole("button", { name: "Home" }).click();
  await expect(cami.getByTestId("hero-total")).toHaveText("1,672.80");
});

test("test_not_now_hides_the_prompt_on_this_device", async ({ page, browser }) => {
  await loginAsFixtureUser(page);
  await apiCall(page, "POST", `/groups/${HOME}/members/`, { display_name: "Cami" });
  const home = (await apiCall(page, "GET", `/groups/${HOME}/`)) as { share_token: string };
  const cami = await freshPage(browser);
  await cami.goto(`/join/${home.share_token}`);
  await cami.getByRole("button", { name: "Cami", exact: true }).click();
  await cami.getByRole("region", { name: "Guest" }).getByRole("button", { name: "Create account" }).click();
  const sheet = cami.getByRole("dialog", { name: "Create account" });
  await sheet.getByLabel("Your name").fill("Cami");
  await sheet.getByLabel("Email").fill("cami@example.com");
  await sheet.getByLabel("Password").fill("password1234cami");
  await sheet.getByRole("button", { name: "Create account" }).first().click();
  const prompt = cami.getByRole("region", { name: "Main group" });
  await prompt.getByRole("button", { name: "Not now" }).click();
  await expect(prompt).toHaveCount(0);
  await cami.reload();
  await expect(cami.getByRole("navigation", { name: "Group" })).toBeVisible();
  await expect(cami.getByRole("region", { name: "Main group" })).toHaveCount(0);
  // Insights then point at the setting instead of an empty Home.
  await cami.getByRole("navigation", { name: "Group" }).getByRole("link", { name: "Insights" }).click();
  await expect(cami.getByTestId("needs-main")).toContainText("Choose your main group to see Home Insights");
});

test("test_changing_main_group_in_account_moves_home", async ({ page }) => {
  await loginAsFixtureUser(page);
  const rome = await romeId(page);
  await page.goto("/account");
  await page.getByTestId("main-group-select").selectOption({ label: "Rome trip" });
  await expect(page.getByTestId("main-group-sentence")).toHaveText("Your linked groups will feed Rome trip instead of Home; other people's Home doesn't change.");
  await expectNoHorizontalScroll(page);
  await snap(page, "main-group-setting");
  await page.getByTestId("main-group-confirm").click();
  await expect(page.getByTestId("main-group-sentence")).toHaveCount(0);
  await expect(page.getByTestId("main-group-select")).toHaveValue(String(rome));
  // Alice's Home is now Rome trip, with Home linked into it: only Alice's own Home shares count.
  await page.goto(`/g/${rome}/insights?view=month&period=2026-11`);
  await page.getByRole("group", { name: "Insights scope" }).getByRole("button", { name: "Home" }).click();
  await expect(page.getByTestId("hero-total")).toHaveText("836.40");
});

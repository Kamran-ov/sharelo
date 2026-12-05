import type { Page, TestInfo } from "@playwright/test";

import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, HOME, loginAsFixtureUser, resetFixture, shot } from "./helpers";

// Ticket 046. Splitwise is stubbed at the backend client (E2E mode: importers/splitwise/e2e_fake.py):
// key "e2e-good" serves "Casa" (7100) and "Lisbon trip" (7200), "e2e-bad" is refused.
test.beforeEach(() => resetFixture());

const snap = (page: Page, info: TestInfo, suffix: string) => shot(page, info, "046", suffix);

async function openFromSettings(page: Page) {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/settings`);
  await page.getByTestId("splitwise-api-import-link").click();
  await expect(page).toHaveURL(/\/import\/splitwise$/);
}

async function connect(page: Page, key: string) {
  await page.getByTestId("sw-key").fill(key);
  await page.getByTestId("sw-fetch").click();
}

test("test_wrong_key_shows_clear_message", async ({ page }) => {
  await openFromSettings(page);
  await connect(page, "e2e-bad");
  await expect(page.getByTestId("sw-connect")).toContainText("Splitwise did not accept this key");
  await expect(page.getByTestId("sw-choose")).toHaveCount(0);
});

test("test_connect_choose_match_preview_import_summary", async ({ page }, testInfo) => {
  await openFromSettings(page);
  await expect(page.getByTestId("sw-connect")).toContainText("it is never stored");
  await snap(page, testInfo, "-1-connect");
  await connect(page, "e2e-good");

  // Every card fills in, one request at a time.
  await expect(page.getByTestId("sw-stats-7100")).toContainText("3 expenses · 1 payment · 2026-09-02 to 2026-09-20 · EUR");
  await expect(page.getByTestId("sw-stats-7200")).toContainText("2 expenses · 0 payments · 2026-10-03 to 2026-10-04 · EUR");
  await page.getByTestId("sw-tick-7100").check();
  await page.getByTestId("sw-target-existing-7100").check();
  await page.getByTestId("sw-existing-7100").selectOption(String(HOME));
  await page.getByTestId("sw-tick-7200").check();
  await expect(page.getByTestId("sw-card-7200")).toContainText("Linked to your Home.");
  await expectNoHorizontalScroll(page);
  await snap(page, testInfo, "-2-choose");
  await page.getByTestId("sw-start").click();

  // Casa into Home: the key's owner is Me, Bea Bianchi matches Home's Bea by first name.
  await expect(page.getByTestId("sw-group")).toContainText("Group 1 of 2");
  await expect(page.getByLabel("Match Ann Rossi").locator("option:checked")).toHaveText("Me");
  await expect(page.getByLabel("Match Bea Bianchi").locator("option:checked")).toHaveText("Bea");
  await snap(page, testInfo, "-3-match");
  await page.getByTestId("sw-preview").click();
  const balances = page.getByTestId("sw-balances");
  await expect(balances).toContainText("✓ Equal");
  await expect(balances).not.toContainText("✗");
  await expect(page.getByTestId("sw-counts")).toContainText("1 deleted in Splitwise, skipped");
  await expect(page.getByTestId("sw-import")).toBeEnabled();
  await page.getByTestId("sw-preview-card").evaluate((el) => el.scrollIntoView({ block: "start" }));
  await snap(page, testInfo, "-4-preview");
  await page.getByTestId("sw-import").click();
  await expect(page.getByTestId("sw-result")).toContainText("Imported 3 expenses and 1 payment into Home.");
  await page.getByTestId("sw-next").click();

  // Lisbon trip into a new group: Bea and Luca are new people.
  await expect(page.getByTestId("sw-group")).toContainText("Group 2 of 2");
  await expect(page.getByLabel("Match Luca Verdi").locator("option:checked")).toHaveText("Add as new person");
  await page.getByTestId("sw-preview").click();
  await expect(page.getByTestId("sw-balances")).not.toContainText("✗");
  await page.getByTestId("sw-import").click();
  await expect(page.getByTestId("sw-result")).toContainText("Imported 2 expenses and 0 payments into Lisbon trip.");
  await page.getByTestId("sw-next").click();

  const summary = page.getByTestId("sw-summary");
  await expect(summary.getByRole("link")).toHaveCount(2);
  await expect(summary).toContainText("Casa: 3 expenses, 1 payment → Home");
  await expect(summary).toContainText("Lisbon trip: 2 expenses, 0 payments → Lisbon trip");
  await snap(page, testInfo, "-5-summary");

  // The key is gone after a reload and was never in browser storage.
  const stored = await page.evaluate(() => JSON.stringify({ ...localStorage }) + JSON.stringify({ ...sessionStorage }));
  expect(stored).not.toContain("e2e-good");
  await page.reload();
  await expect(page.getByTestId("sw-key")).toHaveValue("");

  // The imported trip opens like any group.
  await page.goto("/groups");
  await expect(page.getByText("Lisbon trip")).toBeVisible();
});

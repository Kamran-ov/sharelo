import type { Page, TestInfo } from "@playwright/test";

import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, HOME, loginAs, loginAsFixtureUser, resetFixture, shot } from "./helpers";

// Ticket 046. Splitwise is stubbed at the backend client (E2E mode: importers/splitwise/e2e_fake.py):
// key "e2e-good" serves "Casa" (7100) and "Lisbon trip" (7200), "e2e-bad" is refused.
test.beforeEach(() => resetFixture());

const snap = (page: Page, info: TestInfo, suffix: string) => shot(page, info, "046", suffix);

// 058: the import is app-level; it is reached from the groups header menu, not group settings.
async function openFromSettings(page: Page) {
  await loginAsFixtureUser(page);
  await page.goto("/groups");
  await page.getByTestId("groups-menu").click();
  await page.getByTestId("menu-import").click();
  await page.getByTestId("import-source-splitwise-api").click();
  await expect(page).toHaveURL(/\/import\?source=splitwise-api$/);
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

// Ticket 049. "Hanoi" (7300) has a VND row; under E2E no rate source is reached, so the preview
// asks for one rate, and the import stores it.
test("test_missing_rate_prompt_then_import_with_typed_rate", async ({ page }, testInfo) => {
  await openFromSettings(page);
  await connect(page, "e2e-good");
  await expect(page.getByTestId("sw-stats-7300")).toContainText("2 expenses");
  await page.getByTestId("sw-tick-7300").check();
  await page.getByTestId("sw-start").click();
  await page.getByTestId("sw-preview").click();

  const prompt = page.getByTestId("rate-prompt");
  await expect(prompt).toContainText("VND · 1 day, 10 Apr 2026");
  await expect(page.getByTestId("sw-import")).toBeDisabled();
  await page.getByTestId("rate-input-VND").fill("30000");
  await expectNoHorizontalScroll(page);
  await page.getByTestId("sw-preview-card").evaluate((el) => el.scrollIntoView({ block: "start" }));
  await shot(page, testInfo, "049", "-rates-missing");
  await page.getByTestId("rate-check").click();

  await expect(page.getByTestId("rate-prompt")).toHaveCount(0);
  await expect(page.getByTestId("sw-import")).toBeEnabled();
  await page.getByTestId("sw-import").click();
  await expect(page.getByTestId("sw-result")).toContainText("Imported 2 expenses and 0 payments into Hanoi.");
  await shot(page, testInfo, "049", "-imported");
});

// Ticket 050. Bea already shares Home with Alice. Casa (7100) is imported into a new group with
// Bea matched to her account; Lisbon trip (7200), the next group, opens with Bea pre-matched from
// that memory. (Neither group needs a typed rate, so the test does not depend on what another
// test stored in this worker's rate table.)
test("test_second_and_third_imports_are_prematched_to_accounts", async ({ page }, testInfo) => {
  await openFromSettings(page);
  await connect(page, "e2e-good");
  await expect(page.getByTestId("sw-stats-7200")).toContainText("2 expenses");
  await page.getByTestId("sw-tick-7100").check();
  await page.getByTestId("sw-tick-7200").check();
  await page.getByTestId("sw-start").click();

  // Casa: nothing remembered yet, so Bea starts as a new person; choose her account.
  await expect(page.getByTestId("sw-group")).toContainText("Group 1 of 2");
  const beaSelect = page.getByLabel("Match Bea Bianchi");
  await expect(beaSelect.locator("option:checked")).toHaveText("Add as new person");
  await expect(beaSelect.locator("optgroup option")).toHaveText(["Bea (account · Home)"]);
  await beaSelect.selectOption({ label: "Bea (account · Home)" });
  await expect(page.getByTestId("sw-remembered-9002")).toHaveCount(0);
  await shot(page, testInfo, "050", "-1-choose-account");
  await page.getByTestId("sw-preview").click();
  await expect(page.getByTestId("sw-balances")).toContainText("✓ Equal");
  await expect(page.getByTestId("sw-balances")).not.toContainText("✗");
  await page.getByTestId("sw-import").click();
  await expect(page.getByTestId("sw-result")).toContainText("Imported 3 expenses and 1 payment into Casa.");
  await expect(page.getByTestId("sw-accounts-added")).toHaveText("Added with their account: Bea");
  await page.getByTestId("sw-next").click();

  // Lisbon trip: Bea is pre-matched to her account and marked as remembered; Luca is new.
  await expect(page.getByTestId("sw-group")).toContainText("Group 2 of 2");
  await expect(page.getByLabel("Match Bea Bianchi").locator("option:checked")).toHaveText("Bea (account · Home)");
  await expect(page.getByTestId("sw-remembered-9002")).toHaveText("remembered from an earlier import");
  await expect(page.getByLabel("Match Luca Verdi").locator("option:checked")).toHaveText("Add as new person");
  await expectNoHorizontalScroll(page);
  await shot(page, testInfo, "050", "-2-prematched");
  await page.getByTestId("sw-preview").click();
  await expect(page.getByTestId("sw-balances")).not.toContainText("✗");
  await page.getByTestId("sw-import").click();
  await expect(page.getByTestId("sw-result")).toContainText("Imported 2 expenses and 0 payments into Lisbon trip.");
  await expect(page.getByTestId("sw-accounts-added")).toHaveText("Added with their account: Bea");

  // Both groups are in Bea's own list.
  await loginAs(page, "b@example.com");
  await page.goto("/groups");
  await expect(page.getByText("Casa")).toBeVisible();
  await expect(page.getByText("Lisbon trip")).toBeVisible();
  await shot(page, testInfo, "050", "-3-bea-groups");
});

test("test_preview_explains_a_foreign_balance_difference", async ({ page }) => {
  // Ticket 051: "Sofia" (7400) has BGN rows Ann −12.13 BGN and a EUR-coded conversion entry;
  // Splitwise says 0.00 BGN, the import holds −6.20 EUR from the BGN rows.
  await openFromSettings(page);
  await connect(page, "e2e-good");
  await page.getByTestId("sw-tick-7400").check();
  await page.getByTestId("sw-target-new-7400").check();
  await page.getByTestId("sw-currency-7400").fill("EUR");
  await page.getByTestId("sw-start").click();
  await page.getByTestId("sw-preview").click();
  const balances = page.getByTestId("sw-balances");
  await expect(balances).toContainText("Splitwise 0.00 BGN · after import −6.20 EUR");
  const why = page.getByTestId("sw-why-BGN-Alice");
  await expect(why).toContainText("Not in any BGN expense: +12.13 BGN");
  await expect(why).toContainText("Converted 12.13 BGN to 6.20 EUR: −6.20 EUR, 12 Mar · amount in BGN not given by Splitwise");
  await expect(why).toContainText("Rates and rounding: 0.00 EUR");
  await expectNoHorizontalScroll(page);
  await why.scrollIntoViewIfNeeded();
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await page.screenshot({ path: `../docs/screenshots/051/splitwise-why-it-differs-${mode}.png` });
  }
});

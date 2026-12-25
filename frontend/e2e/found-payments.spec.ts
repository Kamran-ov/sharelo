// Ticket 066 on the phone. Seed and checks: `foundPayments.ts`.
import { expect, test } from "./fixtures";
import { checkPriceChangeAndStopped, checkRuleFromSuggestion, checkSpeed, checkSpeedOfOneBigGroup, checkTrackDismissReload, foundShots, openPage, showAll } from "./foundPayments";
import { expectNoHorizontalScroll, loginAsFixtureUser, resetFixture } from "./helpers";

test.beforeEach(() => resetFixture("--with-found-payments"));

test("test_track_and_dismiss_survive_a_reload_and_insights_shows_the_same_total", async ({ page }) => {
  await loginAsFixtureUser(page);
  await checkTrackDismissReload(page, "phone");
});

test("test_a_rule_from_a_bank_payment_warns_and_records_nothing_today", async ({ page }) => {
  await loginAsFixtureUser(page);
  await openPage(page);
  await showAll(page, "phone");
  await expectNoHorizontalScroll(page);
  await checkRuleFromSuggestion(page);
});

test("test_price_change_and_stopped", async ({ page }) => {
  await loginAsFixtureUser(page);
  await checkPriceChangeAndStopped(page);
});

test("test_5000_expenses_load_within_the_limits", async ({ page }) => {
  await checkSpeed(page);
});

test("test_one_group_of_5000_expenses_loads_within_the_limits", async ({ page }) => {
  await checkSpeedOfOneBigGroup(page);
});

test("test_screens", async ({ page }) => {
  await loginAsFixtureUser(page);
  await foundShots(page, "phone");
  await openPage(page);
  await expect(page.getByTestId("found-row")).toHaveCount(3);
});

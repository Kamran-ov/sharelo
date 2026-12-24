// Ticket 066 on the desktop at 1440×900. Seed and checks: `foundPayments.ts`.
import { test } from "./fixtures";
import { checkPriceChangeAndStopped, checkRuleFromSuggestion, checkTrackDismissReload, foundShots } from "./foundPayments";
import { loginAsFixtureUser, resetFixture } from "./helpers";

test.use({ viewport: { width: 1440, height: 900 } });
test.beforeEach(async ({ page }) => {
  resetFixture("--with-found-payments");
  await loginAsFixtureUser(page);
});

test("test_track_and_dismiss_survive_a_reload_and_insights_shows_the_same_total", async ({ page }) => {
  await checkTrackDismissReload(page, "desktop");
});

test("test_a_rule_from_a_bank_payment_warns_and_records_nothing_today", async ({ page }) => {
  await checkRuleFromSuggestion(page);
});

test("test_price_change_and_stopped", async ({ page }) => {
  await checkPriceChangeAndStopped(page);
});

test("test_screens", async ({ page }) => {
  await foundShots(page, "desktop");
});

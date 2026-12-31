// Ticket 082 on the desktop at 1440×900. Seed and checks: `tripSummary.ts`.
import { expect, test } from "./fixtures";
import { loginAsFixtureUser, resetFixture } from "./helpers";
import { tripId } from "./trip";
import { checkCompare, checkEverythingHidden, checkJourney, openSummary, ROME, summaryOf, summaryShots } from "./tripSummary";
import { recordExports, writings } from "./yearReview";

test.use({ viewport: { width: 1440, height: 900 } });
test.beforeEach(async ({ page }) => {
  resetFixture("--with-finished-trip");
  await recordExports(page);
  await loginAsFixtureUser(page);
});

test("test_hidden_amounts_and_names_are_nowhere_in_the_file", async ({ page }) => {
  await checkEverythingHidden(page);
});

test("test_the_summary_shows_the_numbers_of_insights", async ({ page }) => {
  const id = await tripId(page, ROME);
  await openSummary(page, id);
  const [total] = writings((await summaryOf(page, id)).total_cents);
  await expect(page.getByTestId("review-headline")).toContainText(`The trip cost ${total} EUR`);
  const row = (label: string) => page.getByTestId("review-categories").getByTestId("review-row").filter({ hasText: label }).locator("b").innerText();
  const [food, transport] = [await row("Food and drink"), await row("Transportation")];
  await page.getByRole("link", { name: "See in Insights" }).click();
  await expect(page.getByTestId("kpi-total")).toContainText(total);
  const insights = page.locator("[data-desktop-screen=insights]");
  await expect(insights).toContainText(food);
  await expect(insights).toContainText(transport);
});

test("test_from_finished_to_settled_and_back_by_a_late_expense", async ({ page }) => {
  await checkJourney(page);
});

test("test_trips_are_compared_in_one_currency", async ({ page }) => {
  await checkCompare(page, "desktop");
});

test.describe("screens", () => {
  test.use({ deviceScaleFactor: 2 }); // for people to look at
  test("test_screens", async ({ page }) => {
    await summaryShots(page, "desktop");
  });
});

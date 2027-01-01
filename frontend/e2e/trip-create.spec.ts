// Ticket 091 on the phone. Checks: `tripCreate.ts`.
import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, loginAsFixtureUser, resetFixture } from "./helpers";
import { checkCreate, checkPlainTrip, checkWrongDates, createShots, fill, openForm } from "./tripCreate";

test.beforeEach(async ({ page }) => {
  resetFixture();
  await loginAsFixtureUser(page);
});

test("test_a_trip_is_created_with_its_dates_and_budgets", async ({ page }) => {
  await checkCreate(page);
  await expectNoHorizontalScroll(page);
});

test("test_a_trip_is_created_without_details", async ({ page }) => {
  await checkPlainTrip(page, "phone");
});

test("test_end_before_start_creates_no_group_and_loses_nothing", async ({ page }) => {
  await checkWrongDates(page);
});

test("test_all_fields_and_the_button_can_be_reached_on_a_small_phone", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 664 });
  const form = await openForm(page);
  await fill(form);
  await expectNoHorizontalScroll(page);
  for (const part of [form.getByRole("button", { name: "Create group" }), form.getByRole("button", { name: "Shared" })]) {
    await part.scrollIntoViewIfNeeded();
    await expect(part).toBeInViewport({ ratio: 1 });
  }
});

test.describe("screens", () => {
  test.use({ deviceScaleFactor: 2 }); // for people to look at
  test("test_screens", async ({ page }) => {
    await createShots(page, "phone");
  });
});

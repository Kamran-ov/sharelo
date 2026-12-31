// Ticket 081 on the phone. Seed and checks: `trip.ts`.
import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, loginAsFixtureUser, resetFixture } from "./helpers";
import { addByLine, backOnline, Device, openOnline, Server, waiting } from "./offline";
import { checkFigure, checkNothingSet, checkSetting, openTrip, tripId, tripShots } from "./trip";

test.beforeEach(() => resetFixture("--with-trip"));

test("test_the_figure_equals_the_api_and_follows_an_expense_and_its_choice", async ({ page }) => {
  await loginAsFixtureUser(page);
  await checkFigure(page, "phone");
  await expectNoHorizontalScroll(page);
});

test("test_dates_and_budgets_are_set_and_a_private_one_stays_private", async ({ page, browser }) => {
  await loginAsFixtureUser(page);
  const id = await checkSetting(page, "phone");
  await expectNoHorizontalScroll(page);
  // Bea in a browser of her own.
  const other = await browser.newContext();
  const bea = await other.newPage();
  await bea.goto(new URL("/login", page.url()).href);
  await bea.getByLabel("Email").fill("b@example.com");
  await bea.getByLabel("Password").fill("password1234");
  await bea.getByRole("button", { name: "Sign in" }).click();
  await expect(bea).toHaveURL(/\/groups$/);
  await bea.goto(new URL(`/g/${id}/expenses`, page.url()).href);
  await expect(bea.getByTestId("trip-headline")).toHaveText("You can still spend 88.00 EUR today");
  await expect(bea.getByRole("group", { name: "Whose budget" }).getByRole("button")).toHaveText(["Everyone", "Me"]);
  await bea.getByRole("button", { name: "Me", exact: true }).click();
  await expect(bea.getByRole("button", { name: "Set a budget" })).toBeVisible();
  await expect(bea.locator("body")).not.toContainText("43.21");
  await other.close();
});

test("test_a_trip_group_without_dates_or_budget_looks_as_before_except_its_settings", async ({ page }) => {
  await loginAsFixtureUser(page);
  await checkNothingSet(page, "phone");
});

test("test_offline_shows_the_last_figure_and_names_what_waits", async ({ page }) => {
  test.setTimeout(90_000);
  await loginAsFixtureUser(page);
  const id = await tripId(page, "Bali");
  const phone = new Device();
  const alice = await Server.as("a@example.com");
  try {
    await phone.line.up();
    const p = await phone.open();
    await openOnline(p, id);
    await expect(p.getByTestId("trip-headline")).toHaveText("You can still spend 30.00 EUR today");
    await phone.line.down();
    await p.reload();
    const card = p.getByTestId("trip-card");
    await expect(card.getByTestId("trip-headline")).toHaveText("You can still spend 30.00 EUR today");
    await expect(card.getByTestId("as-of")).toContainText("As of");
    await addByLine(p, "12 lunch");
    await expect(waiting(p)).toHaveCount(1);
    await expect(card.getByTestId("not-counted")).toHaveText("1 waiting expense is not counted here.");
    await expect(card.getByTestId("trip-headline")).toHaveText("You can still spend 30.00 EUR today");
    // The phone's clock passes midnight without a connection: the next day's row, from the same answer.
    const tomorrow = new Date();
    tomorrow.setDate(tomorrow.getDate() + 1);
    await p.clock.setFixedTime(tomorrow);
    await p.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
    await expect(card.getByTestId("trip-headline")).toHaveText("You can still spend 54.00 EUR today");
    await p.clock.setFixedTime(new Date());
    await backOnline(p, phone);
    await expect(waiting(p)).toHaveCount(0, { timeout: 45_000 });
    expect((await alice.rows(id)).filter((r) => r.description === "lunch")).toHaveLength(1);
  } finally {
    await phone.throwAway();
    await alice.close();
  }
});

test.describe("screens", () => {
  test.use({ deviceScaleFactor: 2 }); // for people to look at
  test("test_screens", async ({ page }) => {
    await loginAsFixtureUser(page);
    await tripShots(page, "phone");
    await openTrip(page, await tripId(page, "Bali"));
    await expectNoHorizontalScroll(page);
  });
});

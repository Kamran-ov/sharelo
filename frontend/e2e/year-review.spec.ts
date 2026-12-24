// Ticket 065 on the phone. Seed: `e2e_reset --with-year-review` (docs/e2e.md).
import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, HOME, loginAsFixtureUser, resetFixture } from "./helpers";
import { BEA, checkHiddenAmounts, checkShownAmounts, checkSpeed, openReview, recordExports, reviewShots } from "./yearReview";

test.beforeEach(() => resetFixture("--with-year-review"));

test("test_hidden_amounts_leave_no_amount_in_the_image_or_the_pdf", async ({ page }) => {
  await recordExports(page);
  await loginAsFixtureUser(page);
  await checkHiddenAmounts(page);
});

test("test_with_amounts_the_total_is_in_the_image_and_the_pdf", async ({ page }) => {
  await recordExports(page);
  await loginAsFixtureUser(page);
  await checkShownAmounts(page);
});

test("test_year_review_numbers_equal_the_insights_page", async ({ page }) => {
  await page.addInitScript(() => window.localStorage.setItem("sharelo.insights.trips", "spread"));
  await loginAsFixtureUser(page);
  for (const person of ["", `&person=${BEA}`]) {
    await page.goto(`/g/${HOME}/insights?view=year&period=2025&scope=home${person}`);
    const total = await page.getByTestId("hero-total").innerText();
    const food = await page.getByRole("link", { name: /^Food and drink/ }).first().innerText();
    const lisbon = await page.getByRole("region", { name: "Trips this year" }).getByRole("link", { name: /Lisbon/ }).innerText();
    const amount = (text: string) => /\d[\d,]*\.\d{2}/.exec(text)![0];
    await page.getByTestId("year-review-link").click();
    await expect(page.getByTestId("review-headline")).toContainText(` ${total} EUR in 2025`);
    const row = (section: string, label: string) => page.getByTestId(`review-${section}`).getByTestId("review-row").filter({ hasText: label });
    await expect(row("categories", "Food and drink")).toContainText(amount(food));
    await expect(row("trips", "Lisbon")).toContainText(amount(lisbon));
    if (person) await expect(row("people", "Bea")).toContainText(total);
  }
});

test("test_year_and_person_survive_reload_and_back", async ({ page }) => {
  await loginAsFixtureUser(page);
  await openReview(page);
  await page.getByRole("combobox", { name: "Year" }).selectOption("2023");
  await expect(page.getByTestId("review-headline")).toContainText("the first expense is from 14 March");
  await expect(page.getByTestId("review-headline")).toContainText("There is no earlier year to compare with.");
  await expect(page.getByTestId("review-changes")).toHaveCount(0);
  await page.getByRole("group", { name: "Person" }).getByRole("button", { name: "Bea" }).click();
  await expect(page.getByTestId("review-headline")).toContainText("Bea spent");
  await page.reload();
  await expect(page.getByTestId("review-headline")).toContainText("Bea spent");
  await expect(page.getByRole("combobox", { name: "Year" })).toHaveValue("2023");
  await expectNoHorizontalScroll(page);
  await page.getByRole("combobox", { name: "Year" }).selectOption("2024");
  await expect(page.getByTestId("review-headline")).toContainText("2023 starts on 14 March, so there is no comparison.");
  await page.getByRole("link", { name: "Back to Insights" }).click();
  await expect(page.getByTestId("period")).toHaveText("2024");
  await page.goBack();
  await expect(page.getByTestId("review-headline")).toContainText("2023 starts on 14 March");
});

test("test_print_from_dark_mode_uses_the_light_colours", async ({ page }) => {
  await recordExports(page);
  await loginAsFixtureUser(page);
  await openReview(page);
  await page.getByRole("button", { name: "Share", exact: true }).click();
  await page.getByRole("button", { name: "Print or save as PDF" }).click();
  const title = page.getByTestId("review-print").getByRole("heading", { level: 1, includeHidden: true });
  const color = () => title.evaluate((e) => getComputedStyle(e).color);
  await page.emulateMedia({ media: "print", colorScheme: "light" });
  await expect(title).toBeVisible();
  const light = await color();
  await page.emulateMedia({ media: "print", colorScheme: "dark" });
  expect(await color()).toBe(light);
  await page.emulateMedia({ media: "screen", colorScheme: "dark" });
  expect(await color()).not.toBe(light); // the comparison can tell them apart
});

test("test_5000_expenses_load_under_two_seconds", async ({ page }) => {
  resetFixture("--with-year-review", "--many-expenses", "5000");
  await loginAsFixtureUser(page);
  await checkSpeed(page);
});

test("test_screens", async ({ page }) => {
  await recordExports(page);
  await loginAsFixtureUser(page);
  await reviewShots(page, "phone");
});

// Ticket 065 on the desktop at 1440×900. Seed and checks: `yearReview.ts`.
import { expect, test } from "./fixtures";
import { drawnAt, HOME, loginAsFixtureUser, resetFixture } from "./helpers";
import { checkHiddenAmounts, openReview, recordExports, reviewShots } from "./yearReview";

test.use({ viewport: { width: 1440, height: 900 } });
test.beforeEach(() => resetFixture("--with-year-review"));

test("test_hidden_amounts_leave_no_amount_in_the_image_or_the_pdf", async ({ page }) => {
  await recordExports(page);
  await loginAsFixtureUser(page);
  await checkHiddenAmounts(page);
});

test("test_open_from_insights_and_change_the_year", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/insights?view=year&period=2025&scope=home`);
  const total = await page.getByTestId("kpi-total").innerText();
  await page.getByTestId("year-review-link").click();
  await expect(page.getByTestId("review-headline")).toContainText(`${total} EUR in 2025`);
  await page.getByRole("combobox", { name: "Year" }).selectOption(String(new Date().getFullYear()));
  await expect(page.getByTestId("review-headline")).toContainText("so far, until");
  await openReview(page);
  await page.getByTestId("review-month").first().getByRole("img").hover();
  await expect(page.getByRole("tooltip")).toContainText("January");
});

// KEY (088, issue #138): a full-page picture makes the window 1 px wide for a moment; a person makes it half a screen.
for (const width of [1, 960]) {
  test(`test_share_panel_stays_when_the_window_is_${width}_px_for_a_moment`, async ({ page }) => {
    await loginAsFixtureUser(page);
    await openReview(page);
    await page.getByRole("button", { name: "Share", exact: true }).click();
    const panel = page.getByRole("dialog", { name: "Share the year" });
    await panel.getByRole("button", { name: "With amounts" }).click();
    await drawnAt(page, width);
    await drawnAt(page, 1440);
    await expect(page.locator("[data-layout=desktop]")).toBeVisible();
    await expect(panel).toBeVisible();
    await expect(panel.getByRole("button", { name: "With amounts" })).toHaveAttribute("aria-pressed", "true");
  });
}

test("test_screens", async ({ page }) => {
  await recordExports(page);
  await loginAsFixtureUser(page);
  await reviewShots(page, "desktop");
});

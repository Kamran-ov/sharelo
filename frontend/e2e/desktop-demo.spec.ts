// Ticket 085 on the desktop. Checks: `demo.ts`.
import { checkDemoFromTheLandingPage, checkEnded, checkTwoVisitors, served, startDemo, takeAllShots } from "./demo";
import { expect, test } from "./fixtures";
import { resetFixture } from "./helpers";

test.beforeEach(() => resetFixture());

test("test_the_demo_from_the_landing_page", async ({ page }) => {
  await checkDemoFromTheLandingPage(page, "desktop");
});

test("test_two_visitors_have_demos_of_their_own", async ({ page, browser }) => {
  await checkTwoVisitors(page, browser, "desktop", { viewport: { width: 1280, height: 800 } });
});

test("test_an_ended_demo_offers_a_new_one", async ({ page }) => {
  await checkEnded(page);
});

test("test_blocked_sections_say_so", async ({ page }) => {
  await startDemo(page);
  for (const [section, said] of [
    ["account", "this belongs to a real account."],
    ["payment-details", "payment details need an account."],
    ["notifications", "notifications need an account."],
    ["danger", "this belongs to a real account."],
  ]) {
    await page.goto(served(`/demo/settings?section=${section}`));
    await expect(page.getByText(`Not in the demo: ${said}`).first()).toBeVisible();
  }
});

test.describe("screens", () => {
  test.use({ viewport: { width: 1440, height: 900 } });
  test("test_screens", async ({ page }) => {
    test.setTimeout(180_000);
    await takeAllShots(page, "desktop");
  });
});

// Ticket 085 on the phone. Checks: `demo.ts`.
import { bar, checkDemoFromTheLandingPage, checkEnded, checkTwoVisitors, served, startDemo, takeAllShots } from "./demo";
import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, loginAsFixtureUser, resetFixture } from "./helpers";

test.beforeEach(() => resetFixture());

test("test_the_demo_from_the_landing_page", async ({ page }) => {
  await checkDemoFromTheLandingPage(page, "phone");
});

test("test_two_visitors_have_demos_of_their_own", async ({ page, browser }) => {
  await checkTwoVisitors(page, browser, "phone", { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
});

test("test_an_ended_demo_offers_a_new_one", async ({ page }) => {
  await checkEnded(page);
});

test("test_a_real_session_and_a_demo_in_one_browser", async ({ page }) => {
  await startDemo(page);
  await page.goto(served("/login"));
  await page.getByLabel("Email").fill("a@example.com");
  await page.getByLabel("Password").fill("password1234");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("Home", { exact: true }).first()).toBeVisible();
  await expect(bar(page)).toHaveCount(0);

  await page.goto(served("/demo/groups"));
  await expect(bar(page)).toBeVisible();
  await expect(page.getByText("Lisbon").first()).toBeVisible();

  await page.goto(served("/groups"));
  await expect(page.getByText("Home", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("Lisbon")).toHaveCount(0);
  const names = await page.evaluate(async () => (await indexedDB.databases()).map((d) => d.name));
  expect(names).toEqual(expect.arrayContaining(["sharelo", "sharelo-demo"]));
});

test("test_blocked_places_say_so_and_the_way_out_is_the_sign_up_form", async ({ page }) => {
  const home = await startDemo(page);
  await page.goto(`${home}/settings`);
  await expect(page.getByText("Not in the demo: inviting people needs an account.")).toBeVisible();
  await page.goto(served("/demo/account"));
  await expect(page.getByText("Not in the demo: this belongs to a real account.")).toHaveCount(3);
  await expect(page.getByText("Not in the demo: payment details need an account.")).toBeVisible();
  await bar(page).getByRole("link", { name: "Create account" }).click();
  await expect(page).toHaveURL(served("/login?new"));
  await expect(page.getByRole("heading", { name: "Create account" })).toBeVisible();
});

test("test_nothing_is_wider_than_the_phone", async ({ page }) => {
  await page.goto(served("/"));
  await expect(page.getByRole("button", { name: "Try the demo" }).first()).toBeVisible();
  await expectNoHorizontalScroll(page);
  const home = await startDemo(page);
  for (const address of [`${home}/expenses`, `${home}/insights`, served("/demo/groups"), served("/demo/import")]) {
    await page.goto(address);
    await expect(bar(page)).toContainText("until");
    await page.waitForLoadState("networkidle");
    await expectNoHorizontalScroll(page);
    // One line, or it takes a tenth of the screen from the app.
    expect((await bar(page).boundingBox())!.height).toBeLessThan(50);
  }
});

test("test_the_demo_works_through_vite_too", async ({ page }) => {
  // The other phone specs use vite's server: its proxy has to know the demo's addresses.
  await loginAsFixtureUser(page);
  await page.goto("/demo/groups");
  await expect(page.getByRole("heading", { name: "This demo has ended" })).toBeVisible();
});

test.describe("screens", () => {
  test.use({ deviceScaleFactor: 2 }); // for people to look at
  test("test_screens", async ({ page }) => {
    test.setTimeout(180_000);
    await takeAllShots(page, "phone");
  });
});

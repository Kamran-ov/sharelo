import path from "node:path";

import type { Page } from "@playwright/test";

import { DESKTOP_ROUTES, type DesktopRoute } from "../src/desktop/routeList";
import { expect, test } from "./fixtures";
import { loginAsFixtureUser, resetFixture } from "./helpers";

// Ticket 055 KEY: every route of App.tsx (the list `src/desktop/routeList.ts`, kept complete by
// `routeList.test.ts`) at 1440×900 shows a desktop screen: its `data-desktop-screen` marker, never
// the phone bottom nav, never a phone-width column. The same pass writes the light and dark
// screenshots in docs/screenshots/055/.
test.use({ viewport: { width: 1440, height: 900 } });
test.beforeEach(() => resetFixture());

const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/055");

async function snap(page: Page, name: string) {
  await page.mouse.move(0, 0);
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await page.screenshot({ path: path.join(SHOTS, `${name}-${mode}.png`) });
  }
  await page.emulateMedia({ colorScheme: "light" });
}

async function expectDesktopScreen(page: Page, route: DesktopRoute) {
  const where = `${route.path} (${route.url})`;
  await expect(page.locator("[data-layout=desktop]"), where).toHaveCount(1);
  const screen = page.locator("[data-desktop-screen]");
  await expect(screen, where).toHaveCount(1);
  await expect(screen, where).toHaveAttribute("data-desktop-screen", route.screen!);
  await expect(page.getByRole("navigation", { name: "Group" }), `${where}: phone bottom nav`).toHaveCount(0);
  const box = await screen.boundingBox();
  expect(box, where).not.toBeNull();
  if (route.screen === "auth") {
    // centred form column, not the page stretched across the screen
    expect(box!.width, `${where}: auth column width`).toBeLessThanOrEqual(440);
    const centre = box!.x + box!.width / 2;
    expect(Math.abs(centre - 720), `${where}: centred`).toBeLessThanOrEqual(2);
  } else if (route.screen === "legal") {
    // 084: pages of text are a centred reading column, wider than a phone, never the whole screen
    expect(box!.width, `${where}: wider than a phone column`).toBeGreaterThan(600);
    expect(box!.width, `${where}: lines stay readable`).toBeLessThanOrEqual(760);
    const centre = box!.x + box!.width / 2;
    expect(Math.abs(centre - 720), `${where}: centred`).toBeLessThanOrEqual(2);
  } else {
    // shell screens use the main area; a phone column would be 480 px
    expect(box!.width, `${where}: screen width`).toBeGreaterThanOrEqual(900);
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth), `${where}: no horizontal scroll`).toBeLessThanOrEqual(1440);
}

test("test_every_route_at_1440_shows_a_desktop_screen", async ({ page }) => {
  test.setTimeout(180_000);
  const signedOut = DESKTOP_ROUTES.filter((r) => r.auth === "public");
  const signedIn = DESKTOP_ROUTES.filter((r) => r.auth === "signed-in");
  for (const route of signedOut) {
    await page.goto(route.url);
    await expectDesktopScreen(page, route);
    if (route.shot) await snap(page, route.shot);
  }
  await loginAsFixtureUser(page);
  for (const route of signedIn) {
    await page.goto(route.url);
    if (route.kind === "redirect") {
      await expect(page, route.path).toHaveURL(new RegExp(route.lands!));
      continue;
    }
    await expectDesktopScreen(page, route);
    if (route.shot) await snap(page, route.shot);
  }
});

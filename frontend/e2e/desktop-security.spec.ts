// Ticket 067 on the desktop: the same two actions in the Members section.
import { expect, test } from "./fixtures";
import { flatWithOpenGuest, lookAtLink, tokenShown } from "./groupAccess";
import { loginAsFixtureUser, resetFixture, shot } from "./helpers";

test("test_desktop_replace_link_and_end_access", async ({ page, browser }, testInfo) => {
  resetFixture();
  await loginAsFixtureUser(page);
  const flat = await flatWithOpenGuest(page, browser, "Gil");
  await page.goto(`/g/${flat.id}/settings?section=members`);
  await page.getByRole("button", { name: "Replace link" }).click();
  let question = page.getByRole("alertdialog", { name: "Replace the share link?" });
  await question.getByRole("button", { name: "Replace link" }).click();
  await expect(question).toHaveCount(0);
  await expect(page.getByTestId("share-url")).not.toContainText(flat.share_token);
  const second = await tokenShown(page);
  expect(await lookAtLink(browser, flat.share_token)).toBe(404);

  await shot(page, testInfo, "067", "-members");
  await page.getByRole("button", { name: "End access of Gil" }).click();
  question = page.getByRole("alertdialog", { name: "End Gil's access?" });
  await shot(page, testInfo, "067", "-question");
  await question.getByRole("button", { name: "End access" }).click();
  const row = page.getByRole("row").filter({ hasText: "Gil" });
  await expect(row).toContainText("Access ended");
  // Nothing left to end; since 076 the one button gives the access back.
  await expect(row.getByRole("button", { name: "End access of Gil" })).toHaveCount(0);
  await expect(row.getByRole("button")).toHaveText(["Give access again"]);
  await shot(page, testInfo, "067", "-after");
  expect(await lookAtLink(browser, second)).toBe(404);
  expect((await flat.guest.request.get(`/api/groups/${flat.id}/`)).status()).toBe(404);
});

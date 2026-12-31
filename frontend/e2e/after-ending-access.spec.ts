// Ticket 076 on the phone: undo, leaving, and a paused rule.
import { flatWithBea, rulePaidBy, token } from "./afterEnding";
import { expect, test } from "./fixtures";
import { apiCall, expectNoHorizontalScroll, shot } from "./helpers";

const PHONE = { width: 390, height: 844 };

test("test_after_undo_the_person_is_back_under_the_old_name_with_the_old_balance", async ({ page, browser }, testInfo) => {
  const flat = await flatWithBea(page, browser, PHONE);
  await page.goto(`/g/${flat.id}/settings`);
  await page.getByRole("button", { name: "End access of Bea" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "End access" }).click();
  await expect(page.getByTestId(`member-${flat.ids.Bea}`)).toContainText("Bea · access ended");
  await flat.bea.goto(`/g/${flat.id}/balances`);
  await expect(flat.bea.getByRole("heading", { name: "Group not found" })).toBeVisible();

  await page.getByRole("button", { name: "Give Bea access again" }).click();
  const question = page.getByRole("dialog", { name: "Give Bea access again?" });
  await expect(question).toContainText("with the same expenses and balance. Until then, anyone with the link can take it.");
  await shot(page, testInfo, "076", "-question");
  await question.getByRole("button", { name: "Give access again" }).click();
  await expect(page.getByTestId(`member-${flat.ids.Bea}`)).toContainText("Bea · not joined yet");
  const link = token(await page.getByTestId("share-url").innerText());

  await flat.bea.goto(`/join/${link}`);
  await expect(flat.bea.getByRole("heading", { name: "Are you one of these?" })).toBeVisible();
  await flat.bea.getByRole("button", { name: "Bea", exact: true }).click();
  await expect(flat.bea).toHaveURL(new RegExp(`/g/${flat.id}/expenses$`));
  await flat.bea.goto(`/g/${flat.id}/balances`);
  await expect(flat.bea.getByTestId("top-card")).toContainText("you owe 12.00");
  await shot(flat.bea, testInfo, "076", "-back");
  const seen = (await apiCall(flat.bea, "GET", `/groups/${flat.id}/`)) as { my_member_id: number };
  expect(seen.my_member_id).toBe(flat.ids.Bea);
});

test("test_leaving_with_an_open_balance_warns_and_the_balance_stays", async ({ page, browser }, testInfo) => {
  const flat = await flatWithBea(page, browser, PHONE);
  await flat.bea.goto(`/g/${flat.id}/settings`);
  await flat.bea.getByRole("button", { name: "Leave group" }).click();
  const question = flat.bea.getByRole("dialog", { name: "Leave Flat?" });
  await question.getByRole("button", { name: "Leave group" }).click();
  await expect(question).toContainText("You still owe 12.00 EUR. The balance stays in the group and can still be settled.");
  await expectNoHorizontalScroll(flat.bea);
  await shot(flat.bea, testInfo, "076", "-warning");
  await question.getByRole("button", { name: "Leave anyway" }).click();
  await expect(flat.bea).toHaveURL(/\/groups$/);
  await expect(flat.bea.getByRole("link", { name: /Home/ }).first()).toBeVisible();
  await expect(flat.bea.getByRole("link", { name: /Flat/ })).toHaveCount(0);

  await page.goto(`/g/${flat.id}/balances`);
  await expect(page.getByTestId("member-row").filter({ hasText: "Bea" })).toContainText("owes 12.00");
  // Alice is the last one with an account.
  await page.goto(`/g/${flat.id}/settings`);
  await page.getByRole("button", { name: "Leave group" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Leave group" }).click();
  await expect(page.getByRole("dialog")).toContainText("Nobody else in this group has an account");
});

test("test_a_rule_of_an_ended_person_asks_for_somebody_else_and_resumes", async ({ page, browser }, testInfo) => {
  const flat = await flatWithBea(page, browser, PHONE);
  await rulePaidBy(page, flat, "Bea");
  await apiCall(page, "POST", `/groups/${flat.id}/members/${flat.ids.Bea}/end-access`);
  await page.goto(`/g/${flat.id}/expenses`);
  const card = page.getByRole("region", { name: "Paused recurring expenses" });
  await expect(card).toContainText("Rent is paused: Bea no longer has access.");
  await shot(page, testInfo, "076", "-card");
  await card.getByRole("link", { name: "Open Recurring" }).click();
  await expect(page.getByTestId("paused-reason")).toContainText("Choose somebody else, then resume.");
  await page.getByRole("button", { name: "Resume" }).click();
  await expect(page.getByTestId("rule-row")).toContainText("Bea no longer has access. Choose somebody else first.");
  await expect(page.getByText("rule_needs_ended_member")).toHaveCount(0);
  await page.getByRole("button", { name: "Edit" }).click();
  await expect(page.getByLabel("Who paid")).toContainText("Bea (access ended)");
  await page.getByLabel("Who paid").selectOption({ label: "Me" });
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByTestId("paused-reason")).toContainText("You can resume it.");
  await expect(card).toContainText("Rent is still paused since Bea's access ended.");
  await expect(page.getByText("Choose somebody else first.")).toHaveCount(0);
  await shot(page, testInfo, "076", "-changed");
  await page.getByRole("button", { name: "Resume" }).click();
  await expect(card).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Pause", exact: true })).toBeVisible();
});

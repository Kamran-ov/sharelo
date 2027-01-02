// Ticket 076 on the desktop: undo and leaving in the Members section, and who a new expense is split between.
import { flatWithBea, token } from "./afterEnding";
import { expect, test } from "./fixtures";
import { apiCall, shot } from "./helpers";

const DESKTOP = { width: 1440, height: 900 };

test("test_desktop_after_undo_the_person_is_back_under_the_old_name_with_the_old_balance", async ({ page, browser }, testInfo) => {
  const flat = await flatWithBea(page, browser, DESKTOP);
  await page.goto(`/g/${flat.id}/settings?section=members`);
  await page.getByRole("button", { name: "End access of Bea" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "End access" }).click();
  const row = page.getByRole("row").filter({ hasText: "Bea" });
  await expect(row).toContainText("Access ended");
  await flat.bea.goto(`/g/${flat.id}/balances`);
  await expect(flat.bea.getByRole("heading", { name: "Group not found" })).toBeVisible();
  await row.getByRole("button", { name: "Give Bea access again" }).click();
  await shot(page, testInfo, "076", "-question");
  await page.getByRole("alertdialog").getByRole("button", { name: "Give access again" }).click();
  await expect(row).toContainText("not joined yet");
  const link = token(await page.getByTestId("share-url").innerText());
  await flat.bea.goto(`/join/${link}`);
  await flat.bea.getByRole("button", { name: "Bea", exact: true }).click();
  await expect(flat.bea).toHaveURL(new RegExp(`/g/${flat.id}/expenses$`));
  const { my_member_id } = (await apiCall(flat.bea, "GET", `/groups/${flat.id}/`)) as { my_member_id: number };
  const { nets } = (await apiCall(flat.bea, "GET", `/groups/${flat.id}/balances/`)) as { nets: Record<string, number> };
  expect([my_member_id, nets[String(my_member_id)]]).toEqual([flat.ids.Bea, -1200]);
  await flat.bea.goto(`/g/${flat.id}/balances`);
  await expect(flat.bea.getByText("12.00").first()).toBeVisible();
  await shot(flat.bea, testInfo, "076", "-back");
});

test("test_desktop_leave_and_a_new_expense_is_for_those_who_are_left", async ({ page, browser }, testInfo) => {
  const flat = await flatWithBea(page, browser, DESKTOP);
  await apiCall(page, "POST", `/groups/${flat.id}/members/`, { display_name: "Nora" });
  await flat.bea.goto(`/g/${flat.id}/settings?section=members`);
  await flat.bea.getByRole("button", { name: "Leave group" }).click();
  const question = flat.bea.getByRole("alertdialog", { name: "Leave Flat?" });
  await question.getByRole("button", { name: "Leave group" }).click();
  await expect(question).toContainText("You still owe 12.00 EUR.");
  await shot(flat.bea, testInfo, "076", "-warning");
  await question.getByRole("button", { name: "Leave anyway" }).click();
  await expect(flat.bea).toHaveURL(/\/groups$/);

  await page.goto(`/g/${flat.id}/expenses`);
  await page.getByRole("button", { name: "Add expense" }).first().click();
  await page.getByLabel(/^Amount/).last().fill("10");
  await page.getByLabel("Description").last().fill("Bread");
  // Two are left, so the choices for two people are back, and Bea is there only on purpose.
  await expect(page.getByRole("button", { name: "All Nora" })).toBeVisible();
  await expect(page.getByLabel("Who paid")).toContainText("Bea (access ended)");
  await page.getByRole("button", { name: "Split equally" }).click();
  await shot(page, testInfo, "076", "-form");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByTestId("expense-description").filter({ hasText: "Bread" })).toBeVisible();
  const { nets } = (await apiCall(page, "GET", `/groups/${flat.id}/balances/`)) as { nets: Record<string, number> };
  expect(nets).toEqual({ [flat.ids.Alice]: 1700, [flat.ids.Bea]: -1200, [Object.keys(nets).find((k) => ![flat.ids.Alice, flat.ids.Bea].includes(Number(k)))!]: -500 });
});

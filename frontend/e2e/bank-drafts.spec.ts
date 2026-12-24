import { revolut, shootBoth } from "./bankPolish";
import { expect, test } from "./fixtures";
import { HOME, loginAsFixtureUser, resetFixture, uploadBank } from "./helpers";

// Ticket 064 on the phone: choices on the cards are saved; disagreeing Remembers are settled.
test.beforeEach(() => resetFixture("--with-bank-formats"));

test("test_phone_edits_survive_a_reload", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/bank-import`);
  await uploadBank(page, revolut("phone.csv", ["Alpha", "Beta", "Gamma"]));
  await expect(page.getByTestId("bank-row")).toHaveCount(3);
  await page.getByRole("textbox", { name: "Description for Alpha" }).fill("A present");
  await page.getByRole("combobox", { name: "Category for Beta" }).selectOption({ label: "Dining out" });
  await page.getByRole("checkbox", { name: "Include Gamma" }).uncheck();
  await expect(page.getByTestId("draft-status")).toHaveText("Saved");
  await page.getByTestId("draft-status").scrollIntoViewIfNeeded();
  await shootBoth(page, "review-saved", "phone");
  await page.reload();
  await expect(page.getByRole("textbox", { name: "Description for Alpha" })).toHaveValue("A present");
  await expect(page.getByRole("combobox", { name: "Category for Beta" }).locator("option:checked")).toHaveText("Dining out");
  await expect(page.getByRole("checkbox", { name: "Include Gamma" })).not.toBeChecked();

  await page.route("**/bank-rows/drafts", (route) => route.abort());
  await page.getByRole("textbox", { name: "Description for Alpha" }).fill("Changed");
  await expect(page.getByTestId("draft-status")).toContainText("Not saved");
  await page.getByTestId("draft-status").scrollIntoViewIfNeeded();
  await shootBoth(page, "review-save-failed", "phone");
});

test("test_phone_disagreeing_remember_rows_are_settled", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/bank-import`);
  await uploadBank(page, revolut("phone.csv", ["Coop 11", "Coop 22"]));
  const cards = page.getByTestId("bank-row");
  await expect(cards).toHaveCount(2);
  for (const i of [0, 1]) await cards.nth(i).getByRole("checkbox", { name: "Remember for this shop" }).check();
  await cards.nth(1).getByRole("combobox").selectOption({ label: "Dining out" });
  await page.getByTestId("import-chosen").click();
  const sheet = page.getByRole("dialog", { name: "Which one should be remembered?" });
  await expect(sheet.getByRole("button", { name: "Import 2" })).toBeDisabled();
  await shootBoth(page, "remember-conflict", "phone");
  await sheet.getByRole("radio", { name: /Dining out/ }).check();
  await sheet.getByRole("button", { name: "Import 2" }).click();
  await expect(page.getByTestId("import-result")).toContainText("2 added");
});

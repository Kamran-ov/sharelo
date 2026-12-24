import { shootBoth, tipo, TIPO_SAMPLE } from "./bankPolish";
import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, HOME, loginAsFixtureUser, resetFixture, uploadBank } from "./helpers";

// Ticket 064 on the phone: skip rows by a column's value, and Save says what is missing.
test.beforeEach(() => resetFixture("--with-bank-formats"));

test("test_skip_by_tipo_then_a_new_value_reaches_review", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto("/settings/bank-formats/new");
  await page.getByLabel("Sample file").setInputFiles(TIPO_SAMPLE);
  await expect(page.getByTestId("skip-rules")).toBeVisible();
  await page.getByTestId("add-skip-rule").click();
  const blockers = page.getByTestId("save-blockers");
  await expect(page.getByTestId("save-format")).toBeDisabled();
  await expect(blockers).toContainText("column to skip rows by");
  await blockers.scrollIntoViewIfNeeded();
  await expectNoHorizontalScroll(page);
  await shootBoth(page, "save-blockers", "phone");
  await blockers.getByRole("button", { name: "column to skip rows by" }).click();
  await expect(page.getByRole("combobox", { name: "Skip column 1" })).toBeFocused();
  await page.getByRole("combobox", { name: "Skip column 1" }).selectOption("Tipo");
  await page.getByTestId("skip-Cambio valuta").click();
  await page.getByTestId("skip-rules").scrollIntoViewIfNeeded();
  await shootBoth(page, "skip-rule-editor", "phone");
  await blockers.getByRole("button", { name: "name", exact: true }).click();
  await page.keyboard.type("Tipo Bank");
  await expect(page.getByTestId("preview-summary")).toContainText("skipped: 1 Tipo: Cambio valuta");
  await page.getByTestId("save-format").click();
  await expect(page).toHaveURL(/\/settings\/bank-formats$/);

  await page.goto(`/g/${HOME}/bank-import`);
  const month = tipo("month.csv", [
    ["Pagamento", "Bakery", "-4.10"],
    ["Cambio valuta", "EUR GBP", "-80.00"],
    ["Prelievo", "Sportello", "-100.00"],
  ]);
  await uploadBank(page, month, "Tipo Bank");
  await expect(page.getByTestId("upload-result")).toContainText("2 new to review, 0 already imported, skipped: 1 Tipo: Cambio valuta");
  const cash = page.getByTestId("bank-row").filter({ hasText: "Sportello" });
  await expect(cash.getByTestId("new-value")).toHaveText("New value: Tipo = Prelievo");
  await expect(page.getByTestId("new-value")).toHaveCount(1);
  await cash.scrollIntoViewIfNeeded();
  await shootBoth(page, "new-value", "phone");
});

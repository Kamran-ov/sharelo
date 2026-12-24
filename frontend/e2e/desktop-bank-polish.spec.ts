import { revolut, shootBoth, tipo, TIPO_SAMPLE } from "./bankPolish";
import { expect, test } from "./fixtures";
import { HOME, loginAsFixtureUser, resetFixture, uploadBank } from "./helpers";

// Ticket 064 on desktop (1440×900): always skip, own names, skip rules and the Save list.
test.use({ viewport: { width: 1440, height: 900 } });
test.beforeEach(() => resetFixture("--with-bank-formats"));

test("test_desktop_always_skip_and_own_names", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto("/settings?section=account");
  await page.getByTestId("own-name-input").fill("To ALICE A");
  await page.getByTestId("own-names").getByRole("button", { name: "Add" }).click();
  await expect(page.getByTestId("own-name")).toHaveCount(1);
  await page.getByTestId("own-names").scrollIntoViewIfNeeded();
  await shootBoth(page, "own-names", "desktop");

  await page.goto(`/g/${HOME}/bank-import`);
  await uploadBank(page, revolut("one.csv", ["Satispay 11", "To Alice A", "Bakery"], 2));
  await expect(page.getByRole("combobox", { name: "Split for To Alice A" })).toHaveValue("skip");
  await expect(page.getByTestId("skip-hint")).toHaveText("Transfer between my own accounts");
  await page.getByRole("combobox", { name: "Split for Satispay 11" }).selectOption("skip");
  await page.getByRole("checkbox", { name: "Always skip Satispay 11" }).check();
  await page.getByTestId("import-chosen").click();
  await expect(page.getByTestId("import-result")).toContainText("1 added");
  await expect(page.getByTestId("import-result")).toContainText("2 skipped");
  await page.keyboard.press("Escape");

  await uploadBank(page, revolut("two.csv", ["Satispay 22", "Florist"], 6));
  await expect(page.getByTestId("upload-result")).toContainText("1 always skipped");
  await page.getByTestId("chip-skipped").click();
  await expect(page.getByRole("table", { name: "Decided bank rows" })).toContainText("Always skipped");
  await shootBoth(page, "always-skipped-row", "desktop");
  await page.goto(`/g/${HOME}/settings?section=shop-rules`);
  await expect(page.getByTestId("skipped-shop")).toHaveCount(1);
  await page.getByTestId("always-skipped").scrollIntoViewIfNeeded();
  await shootBoth(page, "always-skipped-list", "desktop");
});

test("test_desktop_skip_column_and_save_list", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto("/settings/bank-formats/new");
  await page.getByLabel("Sample file").setInputFiles(TIPO_SAMPLE);
  await page.getByTestId("add-skip-rule").click();
  await page.getByTestId("save-blockers").scrollIntoViewIfNeeded();
  await shootBoth(page, "save-blockers", "desktop");
  await page.getByRole("combobox", { name: "Skip column 1" }).selectOption("Tipo");
  await page.getByTestId("skip-Cambio valuta").click();
  await page.getByTestId("skip-rules").scrollIntoViewIfNeeded();
  await shootBoth(page, "skip-rule-editor", "desktop");
  await page.getByTestId("format-name").fill("Tipo Bank");
  await page.getByTestId("save-format").click();
  await expect(page).toHaveURL(/section=bank-formats/);
  await page.goto(`/g/${HOME}/bank-import`);
  await uploadBank(page, tipo("month.csv", [["Pagamento", "Bakery", "-4.10"], ["Prelievo", "Sportello", "-100.00"]]), "Tipo Bank");
  await expect(page.getByTestId("new-value")).toHaveText("New value: Tipo = Prelievo");
  await shootBoth(page, "new-value", "desktop");
});

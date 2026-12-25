import { revolut, shootBoth } from "./bankPolish";
import { expect, test } from "./fixtures";
import { HOME, loginAsFixtureUser, resetFixture, uploadBank } from "./helpers";

// Ticket 064 on the phone: Skip + Remember = always skip; own names are suggested as Skip.
test.beforeEach(() => resetFixture("--with-bank-formats"));

test("test_always_skip_then_stop_skipping", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/bank-import`);
  await uploadBank(page, revolut("one.csv", ["Satispay 11", "Bakery"], 2));
  const satispay = page.getByTestId("bank-row").filter({ hasText: "Satispay 11" });
  await satispay.getByRole("checkbox", { name: "Remember for this shop" }).check();
  await satispay.getByRole("button", { name: "Skip" }).click();
  await expect(satispay.getByTestId("result-line")).toHaveText("Skipped");

  await uploadBank(page, revolut("two.csv", ["Satispay 22", "Florist"], 5));
  await expect(page.getByTestId("upload-result")).toContainText("1 new to review");
  await expect(page.getByTestId("upload-result")).toContainText("1 always skipped");
  await page.getByTestId("chip-skipped").click();
  const skipped = page.getByTestId("bank-row").filter({ hasText: "Satispay 22" });
  await expect(skipped.getByTestId("result-line")).toHaveText("Always skipped");
  await skipped.scrollIntoViewIfNeeded();
  await shootBoth(page, "always-skipped-row", "phone");

  await page.goto(`/g/${HOME}/settings`);
  const list = page.getByTestId("always-skipped");
  await expect(list.getByTestId("skipped-shop")).toHaveCount(1);
  await list.scrollIntoViewIfNeeded();
  await shootBoth(page, "always-skipped-list", "phone");
  await list.getByRole("button", { name: "Stop skipping Satispay 11" }).click();
  await expect(list.getByTestId("skipped-shop")).toHaveCount(0);

  await page.goto(`/g/${HOME}/bank-import`);
  await uploadBank(page, revolut("three.csv", ["Satispay 33"], 9));
  await expect(page.getByTestId("bank-row").filter({ hasText: "Satispay 33" })).toHaveCount(1);
});

test("test_own_name_suggests_skip", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto("/account");
  await page.getByTestId("own-name-input").fill("To ALICE A");
  await page.getByTestId("own-names").getByRole("button", { name: "Add" }).click();
  await expect(page.getByTestId("own-name")).toHaveText(/To ALICE A/);
  await page.getByTestId("own-names").scrollIntoViewIfNeeded();
  await shootBoth(page, "own-names", "phone");
  await page.goto(`/g/${HOME}/bank-import`);
  await uploadBank(page, revolut("own.csv", ["To Alice A", "To Alice Adams"]));
  const own = page.getByTestId("bank-row").filter({ has: page.getByLabel("Include To Alice A", { exact: true }) });
  await expect(own.getByTestId("import-as")).toHaveText("Import skips it");
  await expect(own.getByTestId("history-hint")).toContainText("Transfer between my own accounts");
  const other = page.getByTestId("bank-row").filter({ has: page.getByLabel("Include To Alice Adams") });
  await expect(other.getByTestId("import-as")).toContainText("Shared");
});

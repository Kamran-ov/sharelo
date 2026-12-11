import { defaultTarget, importPath, legacyImportRedirect, readImport } from "./importRoute";

test("test_import_choice_lives_in_the_url", () => {
  expect(readImport(new URLSearchParams("source=splitwise-csv&group=7"))).toEqual({ source: "splitwise-csv", group: 7 });
  expect(readImport(new URLSearchParams("source=nope&group=-1"))).toEqual({ source: null, group: null });
  expect(readImport(new URLSearchParams("group=1e3"))).toEqual({ source: null, group: null });
  expect(importPath("bank", 3)).toBe("/import?source=bank&group=3");
  expect(importPath(null)).toBe("/import");
});

test("test_old_splitwise_urls_redirect_with_the_group", () => {
  expect(legacyImportRedirect("splitwise-csv", "7", "")).toBe("/import?source=splitwise-csv&group=7");
  expect(legacyImportRedirect("splitwise-api", undefined, "?x=1")).toBe("/import?x=1&source=splitwise-api");
});

test("test_group_in_the_url_preselects_into_an_existing_group", () => {
  expect(defaultTarget("Casa", "EUR", 7)).toEqual({ kind: "existing", groupId: 7 });
  expect(defaultTarget("Casa", "EUR", null)).toEqual({ kind: "new", name: "Casa", currency: "EUR" });
});

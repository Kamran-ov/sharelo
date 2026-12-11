import { DEFAULT_SORT, readStoredSort, resolveSort, sortOptions, storeSort, STORAGE_KEY } from "./expenseSort";

afterEach(() => {
  window.localStorage.clear();
  vi.restoreAllMocks();
});

test("Home scope offers no payer or share sort", () => {
  const home = sortOptions(true).map((o) => o.value);
  expect(home).not.toContain("payer");
  expect(home).not.toContain("-share");
  expect(sortOptions(false).map((o) => o.value)).toEqual(expect.arrayContaining(["payer", "-payer", "share", "-share"]));
  expect(sortOptions(false)).toHaveLength(16);
  expect(sortOptions(false)[0]).toEqual({ value: "-date", label: "Date — newest first" });
});

test("a stored sort survives a reload when the URL has none", () => {
  storeSort("-amount");
  expect(window.localStorage.getItem(STORAGE_KEY)).toBe("-amount");
  // "reload": nothing in memory, only what storage holds
  expect(resolveSort(null, readStoredSort(), false)).toBe("-amount");
});

test("the URL sort wins over the stored one", () => {
  storeSort("-amount");
  expect(resolveSort("description", readStoredSort(), false)).toBe("description");
  expect(resolveSort("bogus", readStoredSort(), false)).toBe("-amount");
});

test("a stored payer sort falls back to date on Home", () => {
  storeSort("payer");
  expect(resolveSort(null, readStoredSort(), true)).toBe(DEFAULT_SORT);
  expect(resolveSort(null, readStoredSort(), false)).toBe("payer");
});

test("choosing the default forgets the stored sort", () => {
  storeSort("amount");
  storeSort(DEFAULT_SORT);
  expect(window.localStorage.getItem(STORAGE_KEY)).toBeNull();
});

test("storage that throws leaves the default", () => {
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
    throw new Error("blocked");
  });
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new Error("blocked");
  });
  expect(() => storeSort("amount")).not.toThrow();
  expect(readStoredSort()).toBeNull();
  expect(resolveSort(null, readStoredSort(), false)).toBe(DEFAULT_SORT);
});

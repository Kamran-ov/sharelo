import { defaultSeparator, exportPath } from "./exportFile";
import { shareFile, shareImage } from "./share";

test.each([
  ["it-IT", "semicolon"],
  ["de", "semicolon"],
  ["fr-FR", "semicolon"],
  ["en-US", "comma"],
  ["en-GB", "comma"],
  ["not a language", "comma"],
])("test_the_separator_follows_the_decimal_mark_of_%s", (language, separator) => {
  expect(defaultSeparator(language)).toBe(separator);
});

test("test_the_file_is_asked_for_with_the_query_of_the_list", () => {
  const source = { route: "/groups/1/expenses/", query: "q=caf%C3%A9+bar&split_type=equal%2Cshares&sort=-amount" };
  const xlsx = new URL(exportPath(source, { file: "xlsx", separator: "semicolon", payments: true }), "http://x");
  expect(xlsx.pathname).toBe("/groups/1/expenses/export/");
  // An Excel file has neither a separator nor optional payments.
  expect(Object.fromEntries(xlsx.searchParams)).toEqual({ q: "café bar", split_type: "equal,shares", sort: "-amount", file: "xlsx" });
  const csv = new URL(exportPath(source, { file: "csv", separator: "semicolon", payments: true }), "http://x");
  expect(Object.fromEntries(csv.searchParams)).toEqual({ q: "café bar", split_type: "equal,shares", sort: "-amount", file: "csv", separator: "semicolon", payments: "1" });
  expect(exportPath({ route: "/home/expenses/", query: "" }, { file: "csv", separator: "comma", payments: false })).toBe("/home/expenses/export/?file=csv&separator=comma");
});

describe("sharing a file", () => {
  let clicked: string[];
  const share = vi.fn();
  const blob = new Blob(["x"], { type: "text/csv" });
  const setNavigator = (over: object) => Object.entries(over).forEach(([k, value]) => Object.defineProperty(navigator, k, { value, configurable: true }));

  beforeEach(() => {
    clicked = [];
    share.mockReset().mockResolvedValue(undefined);
    URL.createObjectURL = vi.fn(() => "blob:x");
    URL.revokeObjectURL = vi.fn();
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      clicked.push(this.download);
    });
  });
  afterEach(() => {
    setNavigator({ share: undefined, canShare: undefined });
    vi.restoreAllMocks();
  });

  test("test_a_phone_that_can_share_files_gets_the_share_sheet", async () => {
    setNavigator({ share, canShare: () => true });
    await expect(shareFile(blob, "a.csv")).resolves.toBe("shared");
    const [file] = share.mock.calls[0][0].files as File[];
    expect([file.name, file.type]).toEqual(["a.csv", "text/csv"]);
    expect(clicked).toEqual([]);
  });

  test("test_closing_the_share_sheet_saves_nothing", async () => {
    setNavigator({ share: share.mockRejectedValue(new DOMException("no", "AbortError")), canShare: () => true });
    await expect(shareFile(blob, "a.csv")).resolves.toBe("cancelled");
    expect(clicked).toEqual([]);
  });

  test("test_a_file_that_cannot_be_shared_is_downloaded", async () => {
    setNavigator({ share, canShare: () => false });
    await expect(shareFile(blob, "a.csv")).resolves.toBe("downloaded");
    expect(share).not.toHaveBeenCalled();
    // The browser lost the tap while the file was made: the file is still saved.
    setNavigator({ share: share.mockRejectedValue(new DOMException("late", "NotAllowedError")), canShare: () => true });
    await expect(shareFile(blob, "b.csv")).resolves.toBe("downloaded");
    expect(clicked).toEqual(["a.csv", "b.csv"]);
  });

  test("test_an_image_is_shared_as_a_png_as_before", async () => {
    setNavigator({ share, canShare: () => true });
    await expect(shareImage(new Blob(["x"]), "card.png")).resolves.toBe("shared");
    const [file] = share.mock.calls[0][0].files as File[];
    expect([file.name, file.type]).toEqual(["card.png", "image/png"]);
  });
});

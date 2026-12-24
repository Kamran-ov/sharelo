import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Outlet, Route, Routes } from "react-router-dom";

import type { GroupDetail } from "../../api";
import BankImport from "../../pages/BankImport";
import { mergedRow, reviewBody } from "../../lib/bankPaymentFixture";
import { resetWidth, setWidth } from "../testing";
import { makeGroup, mockApi, renderWith, tree, type Call, type Routes as ApiRoutes } from "../testkit";
import { useIsDesktop } from "../useIsDesktop";
import DesktopBankImport from "./DesktopBankImport";

const suggestion = { category: 12, category_name: "Groceries", decision: "shared", preset: "equal", params: {}, basis: "rule", rule: 3, description: "Esselunga", times_used: 0 };
const fresh = { ...suggestion, category: 21, category_name: "General", basis: "none", rule: null, description: "NEW SHOP" };
const recorded = { expense: 55, description: "Esselunga", date: "2026-11-12", amount_cents: 1000, currency: "EUR" };
const reimported = { row: 3, description: "FARMACIA", date: "2026-10-02", status: "personal", uploaded_on: "2026-10-05" };

function bankRow(id: number, over: Record<string, unknown> = {}) {
  return {
    id,
    date: `2026-11-${String(10 + id).padStart(2, "0")}`,
    amount_cents: 1000 * id,
    currency: "EUR",
    description: `SHOP ${id}`,
    merchant: `SHOP ${id}`,
    source: "bank",
    direction: "out",
    hints: [] as { column: string; value: string }[],
    status: "pending",
    suggestion,
    possibly_recorded: null,
    possibly_reimported: null,
    bulk_eligible: true,
    result: null,
    ...over,
  };
}

type Row = ReturnType<typeof bankRow>;

function listBody(rows: Row[]) {
  const eligible = rows.filter((r) => r.bulk_eligible);
  return {
    rows,
    counts: { to_review: rows.length, suggested: eligible.length, possibly_added: 0, done: 0, skipped: 0 },
    bulk: { count: eligible.length, totals: eligible.length ? [{ currency: "EUR", cents: eligible.reduce((s, r) => s + r.amount_cents, 0) }] : [] },
    category_splits: { "11": { preset: "full_for_other", params: { other: 2 } }, "12": { preset: "equal", params: {} }, "21": { preset: "equal", params: {} } },
  };
}

// 1: plain rule row · 2: possibly added by hand · 3: new shop (basis none) · 4: maybe imported before
const ROWS = [bankRow(1), bankRow(2, { possibly_recorded: recorded, bulk_eligible: false }), bankRow(3, { suggestion: fresh, bulk_eligible: false }), bankRow(4, { possibly_reimported: reimported, bulk_eligible: false })];

function Screen() {
  return useIsDesktop() ? <DesktopBankImport /> : <BankImport />;
}

function renderAt(width: number, rows: Row[] | (() => Row[]) = ROWS, extra: ApiRoutes = {}, group: GroupDetail = makeGroup()): Call[] {
  setWidth(width);
  const read = typeof rows === "function" ? rows : () => rows;
  const calls = mockApi({
    "GET /categories/": () => ({ json: tree }),
    "GET /groups/1/bank-rows/": () => ({ json: listBody(read()) }),
    ...extra,
  });
  renderWith(
    <Routes>
      <Route path="/g/1" element={<Outlet context={group} />}>
        <Route path="bank-import" element={<Screen />} />
      </Route>
    </Routes>,
    "/g/1/bank-import",
  );
  return calls;
}

const table = () => screen.findByRole("table", { name: "Bank rows to review" });
const dataRows = (t: HTMLElement) => within(t).getAllByRole("row").filter((r) => r.hasAttribute("data-row"));
const rowOf = (t: HTMLElement, shop: string) => dataRows(t).find((r) => r.getAttribute("aria-label")?.startsWith(`${shop} `))!;

afterEach(() => {
  resetWidth();
  vi.unstubAllGlobals();
});

test("test_desktop_review_is_one_table_and_no_cards", async () => {
  renderAt(1440);
  const t = await table();
  expect(screen.getAllByRole("table")).toHaveLength(1);
  expect(dataRows(t)).toHaveLength(ROWS.length);
  // Zero phone review cards: no card element, no per-card decision buttons.
  expect(screen.queryAllByTestId("bank-row")).toHaveLength(0);
  expect(screen.queryByRole("button", { name: "Shared" })).toBeNull();
  expect(screen.queryByTestId("possibly-recorded")).toBeNull();
  expect(within(t).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Select", "Include", "Date", "Bank text", "Amount", "Category", "Description", "Split", "Flag", "Remember"]);
});

test("test_phone_review_still_shows_cards", async () => {
  renderAt(390);
  const cards = await screen.findAllByTestId("bank-row");
  expect(cards).toHaveLength(ROWS.length);
  expect(within(cards[0]).getByRole("button", { name: "Shared" })).toBeInTheDocument();
  expect(screen.getByTestId("possibly-recorded")).toBeInTheDocument();
  expect(screen.queryByRole("table")).toBeNull();
});

test("test_flagged_rows_start_excluded", async () => {
  renderAt(1440);
  const t = await table();
  const included = (shop: string) => (within(rowOf(t, shop)).getByRole("checkbox", { name: `Include ${shop}` }) as HTMLInputElement).checked;
  expect(included("SHOP 1")).toBe(true);
  expect(included("SHOP 3")).toBe(true);
  expect(included("SHOP 2")).toBe(false);
  expect(included("SHOP 4")).toBe(false);
  expect(within(rowOf(t, "SHOP 2")).getByTestId("flag-recorded")).toHaveTextContent("Possibly added by hand: Esselunga · 12 Nov");
  expect(within(rowOf(t, "SHOP 2")).getByRole("link", { name: "Esselunga · 12 Nov" })).toHaveAttribute("href", "/g/1/expenses#expense-55");
  expect(within(rowOf(t, "SHOP 4")).getByTestId("flag-reimported")).toHaveTextContent("Maybe imported before · 2 Oct");
});

test("test_category_change_takes_the_category_split", async () => {
  const calls = renderAt(1440, [bankRow(1)], { "POST /groups/1/bank-rows/resolve-chosen": () => ({ json: { created: [{ row: 1, expense: 9 }], refused: [], skipped: [], totals: [] } }) });
  const t = await table();
  const r = rowOf(t, "SHOP 1");
  expect(within(r).getByTestId("split-label")).toHaveTextContent("50/50");
  fireEvent.doubleClick(within(r).getByRole("button", { name: "Edit Category of SHOP 1" }));
  const combo = within(r).getByRole("combobox", { name: "Category of SHOP 1" });
  fireEvent.change(combo, { target: { value: "Dining" } });
  fireEvent.mouseDown(within(r).getByRole("option", { name: "Food and drink › Dining out" }));
  await waitFor(() => expect(within(rowOf(t, "SHOP 1")).getByTestId("split-label")).toHaveTextContent("All the other"));
  fireEvent.click(screen.getByTestId("import-chosen"));
  await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
  expect(calls.find((c) => c.method === "POST")!.body).toEqual({
    items: [{ row: 1, decision: "shared", category: 11, preset: "full_for_other", params: { other: 2 }, remember: false, description: "Esselunga" }],
  });
});

test("test_bulk_set_category_on_selected_rows", async () => {
  renderAt(1440);
  const t = await table();
  fireEvent.click(within(rowOf(t, "SHOP 1")).getByRole("checkbox", { name: /^Select SHOP 1/ }));
  fireEvent.click(within(rowOf(t, "SHOP 3")).getByRole("checkbox", { name: /^Select SHOP 3/ }));
  const bar = screen.getByRole("region", { name: "Selection" });
  expect(within(bar).getByTestId("selected-count")).toHaveTextContent("2 selected");
  const combo = within(bar).getByRole("combobox", { name: "Set category" });
  fireEvent.change(combo, { target: { value: "Dining" } });
  fireEvent.mouseDown(within(bar).getByRole("option", { name: "Food and drink › Dining out" }));
  await waitFor(() => expect(within(rowOf(t, "SHOP 1")).getByRole("button", { name: "Edit Category of SHOP 1" })).toHaveTextContent("Food and drink › Dining out"));
  expect(within(rowOf(t, "SHOP 3")).getByRole("button", { name: "Edit Category of SHOP 3" })).toHaveTextContent("Food and drink › Dining out");
  expect(within(rowOf(t, "SHOP 2")).getByRole("button", { name: "Edit Category of SHOP 2" })).toHaveTextContent("Food and drink › Groceries");
  fireEvent.click(within(bar).getByRole("button", { name: "Mark personal" }));
  expect((within(rowOf(t, "SHOP 1")).getByRole("combobox", { name: "Split for SHOP 1" }) as HTMLSelectElement).value).toBe("personal");
  expect((within(rowOf(t, "SHOP 2")).getByRole("combobox", { name: "Split for SHOP 2" }) as HTMLSelectElement).value).toBe("shared");
});

test("test_import_sends_only_included_rows_with_their_choices", async () => {
  const calls = renderAt(1440, ROWS, { "POST /groups/1/bank-rows/resolve-chosen": () => ({ json: { created: [], refused: [], skipped: [], totals: [] } }) });
  const t = await table();
  // Row 1 excluded; flagged row 2 consciously included; row 3 personal with a new description and
  // remembered; flagged row 4 stays excluded.
  fireEvent.click(within(rowOf(t, "SHOP 1")).getByRole("checkbox", { name: "Include SHOP 1" }));
  fireEvent.click(within(rowOf(t, "SHOP 2")).getByRole("checkbox", { name: "Include SHOP 2" }));
  fireEvent.change(within(rowOf(t, "SHOP 3")).getByRole("combobox", { name: "Split for SHOP 3" }), { target: { value: "personal" } });
  fireEvent.click(within(rowOf(t, "SHOP 3")).getByRole("checkbox", { name: "Remember SHOP 3" }));
  fireEvent.doubleClick(within(rowOf(t, "SHOP 3")).getByRole("button", { name: "Edit Description of SHOP 3" }));
  const input = within(rowOf(t, "SHOP 3")).getByRole("textbox", { name: "Description of SHOP 3" });
  fireEvent.change(input, { target: { value: "Corner shop" } });
  fireEvent.keyDown(input, { key: "Enter" });
  await waitFor(() => expect(within(rowOf(t, "SHOP 3")).getByRole("button", { name: "Edit Description of SHOP 3" })).toHaveTextContent("Corner shop"));
  fireEvent.click(screen.getByTestId("import-chosen"));
  await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
  const posts = calls.filter((c) => c.method === "POST");
  expect(posts).toHaveLength(1);
  expect(posts[0].path).toBe("/groups/1/bank-rows/resolve-chosen");
  const items = posts[0].body!.items as Record<string, unknown>[];
  expect(items).toEqual([
    { row: 2, decision: "shared", category: 12, preset: "equal", params: {}, remember: false, description: "Esselunga", add_anyway: true },
    { row: 3, decision: "personal", category: 21, remember: true, description: "Corner shop" },
  ]);
  // add_anyway only on the row that was flagged when included; absent on every other item.
  expect(items.filter((i) => "add_anyway" in i).map((i) => i.row)).toEqual([2]);
});

test("test_filters_uncategorised_duplicates_new_shops", async () => {
  renderAt(1440);
  const t = await table();
  const shops = () => dataRows(t).map((r) => r.getAttribute("aria-label")!.split(" 2026")[0]);
  expect(shops()).toEqual(["SHOP 1", "SHOP 2", "SHOP 3", "SHOP 4"]);
  fireEvent.click(screen.getByTestId("filter-duplicates"));
  expect(shops()).toEqual(["SHOP 2", "SHOP 4"]);
  fireEvent.click(screen.getByTestId("filter-new_shops"));
  expect(shops()).toEqual(["SHOP 3"]);
  fireEvent.click(screen.getByTestId("filter-uncategorised"));
  expect(shops()).toEqual(["SHOP 3"]);
  // Giving the new shop a category takes it out of "uncategorised", not out of "new shops".
  fireEvent.doubleClick(within(rowOf(t, "SHOP 3")).getByRole("button", { name: "Edit Category of SHOP 3" }));
  fireEvent.change(screen.getByRole("combobox", { name: "Category of SHOP 3" }), { target: { value: "Groc" } });
  fireEvent.mouseDown(screen.getByRole("option", { name: "Food and drink › Groceries" }));
  await waitFor(() => expect(shops()).toEqual([]));
  expect(screen.getByText("No row matches this filter.")).toBeInTheDocument();
  fireEvent.click(screen.getByTestId("filter-new_shops"));
  expect(shops()).toEqual(["SHOP 3"]);
  fireEvent.click(screen.getByTestId("filter-all"));
  expect(shops()).toHaveLength(4);
});

test("test_summary_bar_counts_and_totals", async () => {
  renderAt(1440);
  await table();
  // 4 rows, 100.00 total; rows 1 and 3 included (10.00 + 30.00); 2 flagged.
  expect(screen.getByTestId("import-summary")).toHaveTextContent("4 rows · 100.00 total · 2 to import (40.00) · 2 duplicates");
  expect(screen.getByTestId("import-chosen")).toHaveTextContent("Import 2");
  const t = await table();
  fireEvent.change(within(rowOf(t, "SHOP 3")).getByRole("combobox", { name: "Split for SHOP 3" }), { target: { value: "skip" } });
  expect(screen.getByTestId("import-summary")).toHaveTextContent("4 rows · 100.00 total · 1 to import (10.00) · 1 to skip · 2 duplicates");
  expect(screen.getByText(/saved as you make them/)).toBeInTheDocument();
});

test("test_refused_rows_stay_with_their_reason", async () => {
  let posted = false;
  const refusedRow = bankRow(3, { suggestion: fresh, bulk_eligible: false });
  const calls = renderAt(1440, () => (posted ? [{ ...refusedRow, possibly_recorded: recorded } as unknown as Row] : [bankRow(1), refusedRow]), {
    "POST /groups/1/bank-rows/resolve-chosen": () => (
      (posted = true),
      { json: { created: [{ row: 1, expense: 70 }], refused: [{ row: 3, code: "possibly_recorded", detail: "" }], skipped: [], totals: [{ currency: "EUR", cents: 1000 }] } }
    ),
  });
  await table();
  fireEvent.click(screen.getByTestId("import-chosen"));
  const result = await screen.findByTestId("import-result");
  expect(result).toHaveTextContent("1 added · 10.00 · 1 not added");
  expect(within(result).getByTestId("import-refused")).toHaveTextContent("SHOP 3 · may already be added by hand");
  // The list refetched: the added row is gone, the refused one stays, flagged, excluded, with its reason.
  await waitFor(() => expect(calls.filter((c) => c.method === "GET" && c.path.startsWith("/groups/1/bank-rows/"))).toHaveLength(2));
  fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Close" }));
  const t = await table();
  await waitFor(() => expect(dataRows(t)).toHaveLength(1));
  const r = rowOf(t, "SHOP 3");
  expect(within(r).getByTestId("refused-reason")).toHaveTextContent("Not added: may already be added by hand");
  expect((within(r).getByRole("checkbox", { name: "Include SHOP 3" }) as HTMLInputElement).checked).toBe(false);
});

test("test_accept_all_suggestions_asks_then_sends_the_eligible_rows", async () => {
  const calls = renderAt(1440, ROWS, {
    "POST /groups/1/bank-rows/resolve-suggested": () => ({ json: { created: [{ row: 1, expense: 70 }], refused: [], totals: [{ currency: "EUR", cents: 1000 }] } }),
  });
  await table();
  fireEvent.click(screen.getByTestId("bulk-accept"));
  const confirm = screen.getByTestId("bulk-confirm");
  expect(confirm).toHaveTextContent("Add 1 expense, 10.00 in total");
  fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Add 1" }));
  expect(await screen.findByTestId("bulk-result")).toHaveTextContent("1 added · 10.00");
  expect(calls.find((c) => c.method === "POST")?.body).toEqual({ row_ids: [1] });
});

test("test_solo_group_offers_personal_and_skip_only", async () => {
  renderAt(1440, [bankRow(1)], {}, makeGroup({}, ["Ann"]));
  const t = await table();
  const select = within(rowOf(t, "SHOP 1")).getByRole("combobox", { name: "Split for SHOP 1" }) as HTMLSelectElement;
  expect([...select.options].map((o) => o.value)).toEqual(["personal", "skip"]);
  expect(select.value).toBe("personal");
});

const PROFILE = { id: 1, email: "ann@example.com", display_name: "Ann", main_group_id: 1, email_verified: true, has_password: true, google_linked: false };
const ME = { authenticated: true, profile: PROFILE, guest_memberships: [], time_zone: "Europe/Rome" };
const WISE_FORMAT = {
  id: 7,
  name: "Wise",
  file_type: "csv",
  columns: ["ID", "Status", "Direction"],
  column_keys: ["id", "status", "direction"],
  column_count: 3,
  imports_count: 1,
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-01T10:00:00Z",
  last_used_at: null,
  mapping: {
    file_type: "csv",
    sheet: null,
    encoding: null,
    delimiter: ",",
    date_column: "Created on",
    date_format: "YYYY-MM-DD HH:MM:SS",
    amount: { mode: "direction", column: "Amount", direction_column: "Direction", out: ["OUT"], in: ["IN"], skip: [] },
    decimal: ".",
    thousands: null,
    description_columns: ["ID"],
    merchant_column: null,
    reference_column: null,
    currency_column: null,
    fee_column: null,
    hint_columns: [],
    status: null,
    money_in: false,
  },
};

test("test_mismatch_shows_the_columns_and_edit_format_with_this_file_opens_the_editor_beside_the_table", async () => {
  setWidth(1440);
  const posts: string[] = [];
  // Upload and sniff send FormData, which the JSON mock cannot read: a stub of its own.
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const path = `${init?.method ?? "GET"} ${url.replace(/^\/api/, "")}`;
      const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
      if (path.startsWith("GET /me")) return json(200, ME);
      if (path.startsWith("GET /categories/")) return json(200, tree);
      if (path.startsWith("GET /bank-formats/")) return json(200, [WISE_FORMAT]);
      if (path.startsWith("GET /groups/1/bank-rows/")) return json(200, listBody([bankRow(1)]));
      if (path.startsWith("POST /groups/1/bank-imports/")) {
        posts.push(String((init?.body as FormData).get("format")));
        return json(400, {
          code: "bank_format_mismatch",
          detail: "bank_format_mismatch: This file doesn't match ‘Wise’",
          data: { format: { id: 7, name: "Wise" }, missing: ["Status"], added: ["Fee"], sheet_missing: false },
        });
      }
      if (path.startsWith("POST /bank-formats/sniff"))
        return json(200, {
          file_type: "csv",
          sheets: [],
          sheet: null,
          encoding: "utf-8",
          delimiter: ",",
          header_row: 1,
          columns: [
            { name: "ID", key: "id", values: [] },
            { name: "Direction", key: "direction", values: ["OUT"] },
            { name: "Fee", key: "fee", values: [] },
          ],
          guesses: { description_columns: [], direction_out: [], direction_in: [], status_keep: [], hint_columns: [] },
          lines: [],
          diff: { missing: ["Status"], added: ["Fee"] },
        });
      return json(404, { code: "not_found", detail: "" });
    }),
  );
  renderWith(
    <Routes>
      <Route path="/g/1" element={<Outlet context={makeGroup()} />}>
        <Route path="bank-import" element={<Screen />} />
      </Route>
    </Routes>,
    "/g/1/bank-import",
  );
  await table();
  expect(await screen.findByRole("combobox", { name: "Bank format" })).toHaveValue("7");
  fireEvent.change(screen.getByLabelText("Bank file"), { target: { files: [new File(["x"], "wise.csv", { type: "text/csv" })] } });
  fireEvent.click(screen.getByTestId("bank-import-file"));
  const mismatch = await screen.findByTestId("format-mismatch");
  expect(mismatch).toHaveTextContent("Missing columns: Status");
  expect(mismatch).toHaveTextContent("New columns: Fee");
  expect(posts).toEqual(["7"]);
  fireEvent.click(screen.getByRole("button", { name: "Edit format with this file" }));
  const editor = await screen.findByTestId("bank-format-editor");
  expect(await within(editor).findByTestId("column-diff")).toHaveTextContent("New columns in this file: Fee");
  expect(within(editor).getByTestId("diff-missing")).toHaveTextContent("Status");
  // The review table stays: the editor is a side panel, not a page swap.
  expect(screen.getByRole("table", { name: "Bank rows to review" })).toBeInTheDocument();
});


// ---- 061: one payment paid from several balances ----

function renderMerged(extra: ApiRoutes = {}): Call[] {
  setWidth(1440);
  const calls = mockApi({
    "GET /categories/": () => ({ json: tree }),
    "GET /groups/1/bank-rows/": () => ({ json: reviewBody([mergedRow()]) }),
    ...extra,
  });
  renderWith(
    <Routes>
      <Route path="/g/1" element={<Outlet context={makeGroup()} />}>
        <Route path="bank-import" element={<Screen />} />
      </Route>
    </Routes>,
    "/g/1/bank-import",
  );
  return calls;
}

test("shows the identical line skipped from last_upload", async () => {
  renderMerged();
  expect(await screen.findByTestId("last-upload")).toHaveTextContent("Last upload: 1 identical line skipped");
});

test("merged payment is one table row, collapsed and expanded; Split calls the route", async () => {
  const calls = renderMerged({ "POST /groups/1/bank-rows/7/split": () => ({ json: [] }) });
  const t = await table();
  expect(dataRows(t)).toHaveLength(1);
  const row = dataRows(t)[0];
  expect(within(row).getByTestId("row-amount")).toHaveTextContent("660,000.00 VND= 21.46 EUR");
  expect(within(row).getByTestId("payment-merged")).toHaveTextContent("Paid from 2 balances");
  expect(within(row).queryByTestId("payment-parts")).toBeNull();
  fireEvent.click(within(row).getByTestId("payment-toggle"));
  expect(within(row).getByTestId("payment-parts")).toHaveTextContent("Part 1 22,571.00 VNDPart 2 20.71 EUR");
  // The summary counts the payment once, as what the shop got.
  expect(screen.getByTestId("import-summary")).toHaveTextContent("1 rows · 660,000.00 VND total");
  fireEvent.click(within(row).getByRole("button", { name: "Split into 2 rows" }));
  await waitFor(() => expect(calls.some((c) => c.path === "/groups/1/bank-rows/7/split")).toBe(true));
});

// ---- 062: include / exclude every shown row at once ----

const includeBox = (t: HTMLElement, shop: string) => within(rowOf(t, shop)).getByRole("checkbox", { name: `Include ${shop}` }) as HTMLInputElement;
const headerBox = () => screen.getByTestId("include-all") as HTMLInputElement;
const importLabel = () => screen.getByTestId("import-chosen").textContent;

test("test_header_checkbox_with_a_filter_changes_only_the_filtered_rows", async () => {
  // SHOP 3 is the only new shop (basis none); rows 1/5 are rule rows.
  renderAt(1440, [bankRow(1), bankRow(3, { suggestion: fresh, bulk_eligible: false }), bankRow(5)]);
  await table();
  fireEvent.click(screen.getByTestId("filter-new_shops"));
  let t = await table();
  expect(dataRows(t)).toHaveLength(1);
  expect(headerBox().checked).toBe(true);
  fireEvent.click(headerBox());
  expect(includeBox(t, "SHOP 3").checked).toBe(false);
  fireEvent.click(screen.getByTestId("filter-all"));
  t = await table();
  expect(includeBox(t, "SHOP 1").checked).toBe(true);
  expect(includeBox(t, "SHOP 5").checked).toBe(true);
  expect(includeBox(t, "SHOP 3").checked).toBe(false);
  expect(importLabel()).toBe("Import 2");
});

test("test_header_checkbox_is_mixed_when_some_rows_are_included_and_excludes_all_on_click", async () => {
  renderAt(1440, [bankRow(1), bankRow(3), bankRow(5)]);
  const t = await table();
  fireEvent.click(includeBox(t, "SHOP 3"));
  expect(headerBox().checked).toBe(false);
  expect(headerBox().indeterminate).toBe(true);
  fireEvent.click(headerBox());
  for (const shop of ["SHOP 1", "SHOP 3", "SHOP 5"]) expect(includeBox(t, shop).checked).toBe(false);
  expect(headerBox().indeterminate).toBe(false);
  expect(importLabel()).toBe("Import 0");
  expect(screen.getByTestId("import-chosen")).toBeDisabled();
});

test("test_header_checkbox_disabled_when_nothing_shown_is_includable", async () => {
  // Only flagged rows shown and none ticked: "Include all" would tick nothing.
  renderAt(1440, ROWS);
  await table();
  fireEvent.click(screen.getByTestId("filter-duplicates"));
  await table();
  expect(headerBox().checked).toBe(false);
  expect(headerBox()).toBeDisabled();
});

test("test_header_checkbox_includes_after_exclude_all", async () => {
  renderAt(1440, ROWS);
  const t = await table();
  // Rows 1 and 3 start included, flagged 2 and 4 excluded: the counted set is all included.
  expect(headerBox().checked).toBe(true);
  fireEvent.click(headerBox());
  expect(importLabel()).toBe("Import 0");
  fireEvent.click(headerBox());
  expect(headerBox().checked).toBe(true);
  expect(includeBox(t, "SHOP 1").checked).toBe(true);
  expect(includeBox(t, "SHOP 3").checked).toBe(true);
  expect(includeBox(t, "SHOP 2").checked).toBe(false);
  expect(includeBox(t, "SHOP 4").checked).toBe(false);
  expect(importLabel()).toBe("Import 2");
});

test("test_header_checkbox_never_changes_the_split_or_skip", async () => {
  const calls = renderAt(1440, [bankRow(1), bankRow(3)], { "POST /groups/1/bank-rows/resolve-chosen": () => ({ json: { created: [], refused: [], skipped: [3], totals: [] } }) });
  const t = await table();
  fireEvent.change(within(rowOf(t, "SHOP 3")).getByRole("combobox", { name: "Split for SHOP 3" }), { target: { value: "skip" } });
  fireEvent.click(headerBox());
  fireEvent.click(headerBox());
  expect((within(rowOf(t, "SHOP 3")).getByRole("combobox", { name: "Split for SHOP 3" }) as HTMLSelectElement).value).toBe("skip");
  expect((within(rowOf(t, "SHOP 1")).getByRole("combobox", { name: "Split for SHOP 1" }) as HTMLSelectElement).value).toBe("shared");
  fireEvent.click(includeBox(t, "SHOP 1"));
  fireEvent.click(screen.getByTestId("import-chosen"));
  await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
  expect((calls.find((c) => c.method === "POST")!.body as { items: unknown[] }).items).toEqual([{ row: 3, decision: "skip" }]);
});

test("test_bulk_include_and_exclude_change_only_the_selected_rows", async () => {
  renderAt(1440, [bankRow(1), bankRow(3), bankRow(5)]);
  const t = await table();
  fireEvent.click(within(rowOf(t, "SHOP 1")).getByRole("checkbox", { name: /^Select SHOP 1/ }));
  fireEvent.click(within(rowOf(t, "SHOP 3")).getByRole("checkbox", { name: /^Select SHOP 3/ }));
  const bar = screen.getByRole("region", { name: "Selection" });
  fireEvent.click(within(bar).getByRole("button", { name: "Exclude (keep for later)" }));
  expect(includeBox(t, "SHOP 1").checked).toBe(false);
  expect(includeBox(t, "SHOP 3").checked).toBe(false);
  expect(includeBox(t, "SHOP 5").checked).toBe(true);
  expect(importLabel()).toBe("Import 1");
  fireEvent.click(within(bar).getByRole("button", { name: "Include" }));
  expect(includeBox(t, "SHOP 1").checked).toBe(true);
  expect(includeBox(t, "SHOP 3").checked).toBe(true);
  expect(importLabel()).toBe("Import 3");
});

test("test_select_column_header_reads_select", async () => {
  renderAt(1440);
  const t = await table();
  const headers = within(t).getAllByRole("columnheader");
  expect(headers[0]).toHaveTextContent("Select");
  expect(within(headers[0]).getByRole("checkbox", { name: "Select all rows" })).toBeInTheDocument();
  expect(within(headers[1]).getByTestId("include-all")).toBeInTheDocument();
});

test("test_header_checkbox_leaves_order_and_sort_unchanged", async () => {
  renderAt(1440, [bankRow(1), bankRow(3), bankRow(5)]);
  const t = await table();
  const amount = within(t).getByRole("columnheader", { name: /Amount/ });
  fireEvent.click(within(amount).getByRole("button"));
  fireEvent.click(within(amount).getByRole("button"));
  const order = () => dataRows(t).map((r) => r.getAttribute("aria-label"));
  const before = order();
  expect(before[0]).toMatch(/^SHOP 5 /);
  expect(amount).toHaveAttribute("aria-sort", "descending");
  const includeHeader = within(t).getAllByRole("columnheader")[1];
  expect(includeHeader).not.toHaveAttribute("aria-sort");
  expect(includeHeader.querySelector("button")).toBeNull();
  fireEvent.click(headerBox());
  expect(order()).toEqual(before);
  expect(amount).toHaveAttribute("aria-sort", "descending");
});

test("test_header_exclude_all_reaches_rows_on_page_two", async () => {
  const many = Array.from({ length: 150 }, (_, i) => bankRow(i + 1, { date: "2026-11-15" }));
  renderAt(1440, many);
  const t = await table();
  expect(dataRows(t)).toHaveLength(100);
  expect(importLabel()).toBe("Import 150");
  fireEvent.click(headerBox());
  expect(importLabel()).toBe("Import 0");
  fireEvent.click(screen.getByRole("button", { name: /Next/ }));
  const second = dataRows(t);
  expect(second).toHaveLength(50);
  const shop = second[0].getAttribute("aria-label")!.replace(/ 2026-.*$/, "");
  expect(includeBox(t, shop).checked).toBe(false);
  fireEvent.click(headerBox());
  expect(importLabel()).toBe("Import 150");
});

test("test_header_absent_on_the_skipped_chip", async () => {
  renderAt(1440, [bankRow(1, { status: "skipped", suggestion: null })]);
  await screen.findByRole("table", { name: "Bank rows to review" });
  fireEvent.click(screen.getByTestId("chip-skipped"));
  await screen.findByRole("table", { name: "Decided bank rows" });
  expect(screen.queryByTestId("include-all")).toBeNull();
  expect(screen.queryByTestId("import-chosen")).toBeNull();
});

test("test_header_present_on_to_review", async () => {
  renderAt(1440);
  await table();
  expect(screen.getByTestId("include-all")).toBeEnabled();
});

test("test_header_aria_label_follows_the_action", async () => {
  renderAt(1440, [bankRow(1)]);
  await table();
  expect(screen.getByRole("checkbox", { name: "Exclude all shown rows" })).toBeChecked();
  fireEvent.click(headerBox());
  expect(screen.getByRole("checkbox", { name: "Include all shown rows" })).not.toBeChecked();
});

// ---- 064: saved choices, always skip, Remember conflicts, new values ----

const IMPORT_OK = { "POST /groups/1/bank-rows/resolve-chosen": () => ({ json: { created: [], refused: [], skipped: [], totals: [] } }) };
const sameShop = (id: number, over: Record<string, unknown> = {}) => bankRow(id, { shop_key: "coop", shop_text: "Coop", saved_rule: null, ...over });
const box = (t: HTMLElement, name: string) => within(t).getByRole("checkbox", { name }) as HTMLInputElement;
const splitOf = (t: HTMLElement, shop: string) => within(t).getByRole("combobox", { name: `Split for ${shop}` }) as HTMLSelectElement;
const sent = (calls: Call[]) => calls.find((c) => c.path.endsWith("/resolve-chosen"))?.body as { items: Record<string, unknown>[] } | undefined;

test("test_saved_draft_is_shown_and_sent", async () => {
  const draft = { include: null, category: 11, description: "Dinner", decision: "personal", remember: true };
  const calls = renderAt(1440, [bankRow(1, { draft })], IMPORT_OK);
  const t = await table();
  expect(rowOf(t, "SHOP 1")).toHaveTextContent("Dinner");
  expect(splitOf(t, "SHOP 1").value).toBe("personal");
  expect(box(t, "Remember SHOP 1").checked).toBe(true);
  fireEvent.click(screen.getByTestId("import-chosen"));
  await waitFor(() => expect(sent(calls)).toBeDefined());
  expect(sent(calls)!.items).toEqual([{ row: 1, decision: "personal", category: 11, remember: true, description: "Dinner" }]);
});

test("test_skip_enables_always_skip", async () => {
  const calls = renderAt(1440, [sameShop(1)], IMPORT_OK);
  const t = await table();
  fireEvent.change(splitOf(t, "SHOP 1"), { target: { value: "skip" } });
  const always = box(t, "Always skip SHOP 1");
  expect(always.disabled).toBe(false);
  expect(rowOf(t, "SHOP 1")).toHaveTextContent("Always skip ‘coop’");
  fireEvent.click(always);
  fireEvent.click(screen.getByTestId("import-chosen"));
  await waitFor(() => expect(sent(calls)?.items).toEqual([{ row: 1, decision: "skip", remember: true }]));
});

test("test_money_in_has_no_remember", async () => {
  renderAt(1440, [sameShop(1, { direction: "in" }), sameShop(2, { shop_key: "" }), sameShop(3)]);
  const t = await table();
  expect(box(t, "Always skip SHOP 1").disabled).toBe(true);
  expect(box(t, "Remember SHOP 2").disabled).toBe(true);
  expect(box(t, "Remember SHOP 3").disabled).toBe(false);
});

test("test_new_value_badge", async () => {
  renderAt(1440, [bankRow(1, { new_values: [{ column: "Tipo", value: "Prelievo" }] }), bankRow(2, { new_values: [] })]);
  const t = await table();
  expect(within(rowOf(t, "SHOP 1")).getByTestId("new-value")).toHaveTextContent("New value: Tipo = Prelievo");
  expect(within(rowOf(t, "SHOP 2")).queryByTestId("new-value")).toBeNull();
});

test("test_remember_says_what_it_would_change", async () => {
  const saved = { match_text: "Coop", action: "add", category: 12, category_name: "Groceries", preset: "equal", params: {}, exact: true, same_shop: true, outranks: false };
  renderAt(1440, [sameShop(1, { saved_rule: saved })]);
  const t = await table();
  fireEvent.click(box(t, "Remember SHOP 1"));
  expect(screen.queryByTestId("remember-change")).toBeNull(); // the same answer as the rule
  fireEvent.change(splitOf(t, "SHOP 1"), { target: { value: "personal" } });
  expect(screen.getByTestId("remember-change")).toHaveTextContent("Will change the saved rule: Shared → Personal");
});

test("test_import_waits_for_the_conflict_choice", async () => {
  const calls = renderAt(1440, [sameShop(1), sameShop(2)], IMPORT_OK);
  const t = await table();
  fireEvent.click(box(t, "Remember SHOP 1"));
  fireEvent.click(box(t, "Remember SHOP 2"));
  fireEvent.change(splitOf(t, "SHOP 2"), { target: { value: "personal" } });
  expect(screen.getAllByTestId("remember-conflict")).toHaveLength(2);
  fireEvent.click(screen.getByTestId("import-chosen"));
  const dialog = await screen.findByRole("alertdialog", { name: "Which one should be remembered?" });
  expect(sent(calls)).toBeUndefined();
  const go = within(dialog).getByRole("button", { name: "Import 2" }) as HTMLButtonElement;
  expect(go.disabled).toBe(true);
  expect(within(dialog).getAllByRole("radio").some((r) => (r as HTMLInputElement).checked)).toBe(false);
  fireEvent.click(within(dialog).getByRole("radio", { name: /^Personal/ }));
  fireEvent.click(go);
  await waitFor(() => expect(sent(calls)).toBeDefined());
  expect(sent(calls)!.items.map((i) => [i.row, i.decision, i.remember])).toEqual([
    [1, "shared", false],
    [2, "personal", true],
  ]);
});

test("test_import_without_conflict_goes_straight", async () => {
  const calls = renderAt(1440, [sameShop(1), sameShop(2)], IMPORT_OK);
  const t = await table();
  fireEvent.click(box(t, "Remember SHOP 1"));
  fireEvent.click(box(t, "Remember SHOP 2"));
  fireEvent.click(screen.getByTestId("import-chosen"));
  await waitFor(() => expect(sent(calls)?.items).toHaveLength(2));
  expect(screen.queryByTestId("remember-conflicts")).toBeNull();
});

test("test_row_says_when_remember_will_not_take_effect", async () => {
  const longer = { match_text: "issued by coop", action: "add", category: 12, category_name: "Groceries", preset: "equal", params: {}, exact: false, same_shop: false, outranks: true };
  renderAt(1440, [sameShop(1, { saved_rule: longer })]);
  const t = await table();
  fireEvent.change(splitOf(t, "SHOP 1"), { target: { value: "personal" } });
  fireEvent.click(box(t, "Remember SHOP 1"));
  expect(screen.getByTestId("remember-change")).toHaveTextContent("The saved rule ‘issued by coop’ is longer, so it will still decide this shop");
});

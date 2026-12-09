import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Outlet, Route, Routes, useLocation } from "react-router-dom";

import type { ExpenseRow, GroupDetail } from "../../api";
import { EXACT_REASON, FOREIGN_REASON, PAYERS_REASON } from "../../lib/inlineAmount";
import { formatMoney } from "../../lib/money";
import Expenses from "../../pages/Expenses";
import { resetWidth, setWidth } from "../testing";
import { makeGroup, mockApi, renderWith, row, tree, type Call, type Routes as ApiRoutes } from "../testkit";
import { useIsDesktop } from "../useIsDesktop";
import DesktopExpenses from "./DesktopExpenses";

const ME = { authenticated: true, time_zone: "Europe/Rome", profile: { id: 1, main_group_id: 1 } };

function page(results: unknown[], over: Record<string, unknown> = {}) {
  const total = (results as ExpenseRow[]).reduce((n, r) => n + r.amount_cents, 0);
  return { count: results.length, page: 1, month_totals: {}, summary: { count: results.length, total_cents: total, our_share_cents: total }, results, ...over };
}

const three = [
  row({ id: 5, description: "Rent", amount_cents: 4210 }),
  row({ id: 6, description: "Pizza", amount_cents: 2000, date: "2026-09-30", category: 11, payers: [{ member: 2, paid_cents: 2000 }], splits: [{ member: 1, owed_cents: 1000 }, { member: 2, owed_cents: 1000 }] }),
  row({ id: 7, description: "Milk", amount_cents: 300, date: "2026-09-29", split_type: "personal", source: "bank", payers: [{ member: 1, paid_cents: 300 }], splits: [{ member: 1, owed_cents: 300 }] }),
];

function routes(list: (call: Call) => unknown, extra: ApiRoutes = {}): ApiRoutes {
  return {
    "GET /me": () => ({ json: ME }),
    "GET /categories/": () => ({ json: tree }),
    "GET /groups/1/category-defaults/": () => ({ json: {} }),
    "GET /groups/1/expenses/": (c) => ({ json: list(c) }),
    "GET /groups/1/bank-rows/": () => ({ json: { rows: [], counts: {}, category_splits: {} } }),
    "GET /groups/1/balances/": () => ({ json: { currency: "EUR", members: [], transfers: [] } }),
    "PATCH /groups/1/expenses/": () => ({ json: row() }),
    "POST /groups/1/expenses/bulk/": () => ({ json: { updated: 2 } }),
    ...extra,
  };
}

function Where() {
  const { search } = useLocation();
  return <output data-testid="where">{search}</output>;
}

function Screen() {
  return useIsDesktop() ? <DesktopExpenses /> : <Expenses />;
}

function renderScreen(api: ApiRoutes, { path = "/g/1/expenses", group = makeGroup(), width = 1440 }: { path?: string; group?: GroupDetail; width?: number } = {}): Call[] {
  setWidth(width);
  const calls = mockApi(api);
  renderWith(
    <Routes>
      <Route path="/g/1" element={<Outlet context={group} />}>
        <Route
          path="expenses"
          element={
            <>
              <Screen />
              <Where />
            </>
          }
        />
      </Route>
    </Routes>,
    path,
  );
  return calls;
}

const table = () => screen.findByRole("table", { name: "Expenses" });
const bodyRows = (t: HTMLElement) => within(t).getAllByRole("row").filter((r) => r.closest("tbody") && r.hasAttribute("data-row"));
const lists = (calls: Call[]) => calls.filter((c) => c.method === "GET" && /expenses\/\?/.test(c.path));

async function editCell(name: string) {
  fireEvent.doubleClick(await screen.findByRole("button", { name: `Edit ${name}` }));
}

afterEach(() => {
  resetWidth();
  vi.unstubAllGlobals();
});

test("test_columns_and_one_row_per_expense", async () => {
  renderScreen(routes(() => page(three)));
  const t = await table();
  await waitFor(() => expect(bodyRows(t)).toHaveLength(3));
  const headers = within(t)
    .getAllByRole("columnheader")
    .map((h) => h.textContent?.replace(/[▲▼]/g, "").trim())
    .filter(Boolean);
  expect(headers).toEqual(["Date", "Description", "Category", "Paid by", "Amount (EUR)", "My share", "Split", "Source"]);
  const milk = bodyRows(t)[2];
  expect(milk).toHaveTextContent("Food and drink › Groceries");
  expect(milk).toHaveTextContent("Personal");
  expect(milk).toHaveTextContent("Bank");
  expect(bodyRows(t)[1]).toHaveTextContent("Bea");
  expect(bodyRows(t)[1]).toHaveTextContent("you owe 10.00");
});

test("test_totals_row_equals_the_sum_of_the_filtered_rows", async () => {
  renderScreen(routes(() => page(three)));
  const t = await table();
  await waitFor(() => expect(bodyRows(t)).toHaveLength(3));
  const sum = three.reduce((n, r) => n + r.amount_cents, 0);
  expect(screen.getByTestId("footer-total")).toHaveTextContent(`Total ${formatMoney(sum)} EUR`);
  expect(screen.getByTestId("footer-count")).toHaveTextContent("All 3 filtered");
  expect(screen.getByTestId("footer-count")).not.toHaveTextContent("loaded");
});

test("test_footer_our_share_is_the_household_figure_not_the_my_share_column", async () => {
  // Ann and Bea both have profiles: "our share" = both their owed parts; my share = Ann's only.
  const rows = [row({ id: 5, amount_cents: 4210 }), row({ id: 6, description: "Gas", amount_cents: 1000, splits: [{ member: 1, owed_cents: 500 }, { member: 2, owed_cents: 500 }], payers: [{ member: 1, paid_cents: 1000 }] })];
  renderScreen(routes(() => page(rows, { summary: { count: 2, total_cents: 5210, our_share_cents: 5210 } })));
  const t = await table();
  await waitFor(() => expect(bodyRows(t)).toHaveLength(2));
  const our = screen.getByTestId("footer-our-share");
  expect(our).toHaveTextContent(`Our share ${formatMoney(5210)} EUR`);
  // The My share column says "you lent 21.05" / "you lent 5.00": its sum (26.05) is not the footer figure.
  expect(bodyRows(t)[0]).toHaveTextContent("you lent 21.05");
  expect(our).not.toHaveTextContent(formatMoney(2105 + 500));
  const foot = t.querySelector("tfoot")!;
  expect(foot).not.toHaveTextContent(/you (owe|lent)|My share/);
});

test("test_home_footer_uses_home_currency_and_home_amounts", async () => {
  const main = makeGroup({ currency: "CHF" });
  const homeRows = [
    { ...row({ id: 5, amount_cents: 1000, currency: "EUR" }), group_id: 9, group_name: "Lisbon", home_amount_cents: 950 },
    { ...row({ id: 6, description: "Bread", amount_cents: 400, currency: "CHF" }), group_id: 1, group_name: "Home", home_amount_cents: 400 },
  ];
  const calls = renderScreen(
    routes(() => page([]), { "GET /home/expenses/": () => ({ json: { ...page(homeRows), currency: "CHF", summary: { count: 2, total_cents: 1350, our_share_cents: 1350 } } }) }),
    { path: "/g/1/expenses?home=1", group: main },
  );
  const t = await table();
  await waitFor(() => expect(bodyRows(t)).toHaveLength(2));
  expect(calls.some((c) => c.path.startsWith("/home/expenses/?"))).toBe(true);
  const total = homeRows.reduce((n, r) => n + r.home_amount_cents, 0);
  expect(screen.getByTestId("footer-total")).toHaveTextContent(`Total ${formatMoney(total)} CHF`);
  expect(screen.getByTestId("footer-our-share")).toHaveTextContent("CHF");
  expect(bodyRows(t)[0]).toHaveTextContent("9.50");
  expect(bodyRows(t)[0]).toHaveTextContent("10.00 EUR");
  expect(bodyRows(t)[0]).toHaveTextContent("Lisbon");
});

test("test_home_scope_has_no_selection_and_no_bulk_bar", async () => {
  const homeRows = [{ ...row(), group_id: 1, group_name: "Home", home_amount_cents: 4210 }];
  renderScreen(routes(() => page([]), { "GET /home/expenses/": () => ({ json: { ...page(homeRows), currency: "EUR" } }) }), { path: "/g/1/expenses?home=1" });
  const t = await table();
  await waitFor(() => expect(bodyRows(t)).toHaveLength(1));
  expect(within(t).queryAllByRole("checkbox")).toHaveLength(0);
  expect(screen.queryByRole("region", { name: "Selection" })).toBeNull();
  expect(screen.queryByRole("button", { name: /^Edit / })).toBeNull();
});

test("test_group_scope_has_selection_and_bulk_bar", async () => {
  renderScreen(routes(() => page(three)));
  const t = await table();
  await waitFor(() => expect(bodyRows(t)).toHaveLength(3));
  fireEvent.click(within(t).getByRole("checkbox", { name: "Select Rent, 2026-10-01" }));
  const bar = screen.getByRole("region", { name: "Selection" });
  expect(bar).toHaveTextContent("1 selected");
  expect(within(bar).getByRole("combobox", { name: "Change category" })).toBeInTheDocument();
  expect(within(bar).getByRole("button", { name: "Delete" })).toBeInTheDocument();
});

test("test_totals_row_says_all_filtered_when_more_pages_exist", async () => {
  const fifty = Array.from({ length: 50 }, (_, i) => row({ id: 100 + i, description: `Row ${i}` }));
  renderScreen(routes(() => page(fifty, { count: 312, summary: { count: 312, total_cents: 999999, our_share_cents: 500000 } })));
  const t = await table();
  await waitFor(() => expect(bodyRows(t)).toHaveLength(50));
  expect(screen.getByTestId("footer-count")).toHaveTextContent("All 312 filtered · 50 of 312 loaded");
  expect(screen.getByTestId("footer-total")).toHaveTextContent(`Total ${formatMoney(999999)} EUR`);
  expect(screen.getByRole("button", { name: "Load more" })).toBeInTheDocument();
});

test("test_amount_header_sorts_on_the_server", async () => {
  const calls = renderScreen(routes(() => page(three)));
  const t = await table();
  await waitFor(() => expect(bodyRows(t)).toHaveLength(3));
  expect(lists(calls)[0].path).not.toContain("sort=");
  fireEvent.click(within(t).getByRole("button", { name: /Amount \(EUR\)/ }));
  await waitFor(() => expect(lists(calls).some((c) => c.path.includes("sort=-amount"))).toBe(true));
  expect(screen.getByTestId("where")).toHaveTextContent("sort=-amount");
  fireEvent.click(within(await table()).getByRole("button", { name: /Amount \(EUR\)/ }));
  await waitFor(() => expect(lists(calls).some((c) => /sort=amount(&|$)/.test(c.path))).toBe(true));
  expect(within(await table()).getByRole("columnheader", { name: /Amount/ })).toHaveAttribute("aria-sort", "ascending");
});

test("test_inline_category_edit_sends_the_patch_body", async () => {
  const calls = renderScreen(routes(() => page(three)));
  await editCell("Category of Rent");
  const combo = screen.getByRole("combobox", { name: "Category of Rent" });
  fireEvent.change(combo, { target: { value: "Dining" } });
  fireEvent.keyDown(combo, { key: "Enter" });
  await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
  const patches = calls.filter((c) => c.method === "PATCH");
  expect(patches).toHaveLength(1);
  expect(patches[0].path).toBe("/groups/1/expenses/5/");
  expect(patches[0].body).toEqual({ description: "Rent", date: "2026-10-01", category: 11 });
});

test("test_inline_amount_refused_in_the_cell_for_exact_multi_payer_and_foreign", async () => {
  const refused = [
    row({ id: 5, description: "Exact", split_type: "exact" }),
    row({ id: 6, description: "Two", payers: [{ member: 1, paid_cents: 2105 }, { member: 2, paid_cents: 2105 }] }),
    row({ id: 7, description: "Abroad", original_amount_cents: 5000, original_currency: "USD" }),
  ];
  const calls = renderScreen(routes(() => page(refused)));
  for (const [name, reason] of [["Exact", EXACT_REASON], ["Two", PAYERS_REASON], ["Abroad", FOREIGN_REASON]]) {
    await editCell(`Amount of ${name}`);
    const input = screen.getByRole("textbox", { name: `Amount of ${name}` });
    fireEvent.change(input, { target: { value: "10.00" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(await screen.findByRole("alert")).toHaveTextContent(reason);
    fireEvent.keyDown(screen.getByRole("textbox", { name: `Amount of ${name}` }), { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
  }
  expect(calls.filter((c) => c.method !== "GET")).toEqual([]);
});

test("test_inline_amount_on_an_equal_split_sends_the_patch", async () => {
  const calls = renderScreen(routes(() => page(three)));
  await editCell("Amount of Rent");
  const input = screen.getByRole("textbox", { name: "Amount of Rent" });
  fireEvent.change(input, { target: { value: "50.00" } });
  fireEvent.keyDown(input, { key: "Enter" });
  await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
  const patch = calls.find((c) => c.method === "PATCH")!;
  expect(patch.path).toBe("/groups/1/expenses/5/");
  expect(patch.body).toMatchObject({ description: "Rent", date: "2026-10-01", category: 12, amount_cents: 5000 });
  expect(patch.body).not.toHaveProperty("payers");
  expect(screen.queryByRole("alert")).toBeNull();
});

test("test_bulk_change_category_asks_then_sends_one_request", async () => {
  const calls = renderScreen(routes(() => page(three)));
  const t = await table();
  await waitFor(() => expect(bodyRows(t)).toHaveLength(3));
  fireEvent.click(within(t).getByRole("checkbox", { name: "Select Rent, 2026-10-01" }));
  fireEvent.click(within(t).getByRole("checkbox", { name: "Select Pizza, 2026-09-30" }));
  const combo = within(screen.getByRole("region", { name: "Selection" })).getByRole("combobox", { name: "Change category" });
  fireEvent.change(combo, { target: { value: "Dining" } });
  fireEvent.keyDown(combo, { key: "Enter" });
  const dialog = screen.getByRole("alertdialog", { name: "Change category of 2 expenses to Food and drink › Dining out?" });
  expect(calls.filter((c) => c.method === "POST")).toEqual([]);
  fireEvent.click(within(dialog).getByRole("button", { name: "Change category" }));
  await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
  const posts = calls.filter((c) => c.method === "POST");
  expect(posts).toHaveLength(1);
  expect(posts[0]).toEqual({ method: "POST", path: "/groups/1/expenses/bulk/", body: { ids: [5, 6], action: "set_category", category: 11 } });
  expect(calls.filter((c) => c.method === "PATCH")).toEqual([]);
  await waitFor(() => expect(screen.queryByRole("region", { name: "Selection" })).toBeNull());
});

test("test_bulk_delete_cancel_sends_nothing", async () => {
  const calls = renderScreen(routes(() => page(three)));
  const t = await table();
  await waitFor(() => expect(bodyRows(t)).toHaveLength(3));
  fireEvent.click(within(t).getByRole("checkbox", { name: "Select all rows" }));
  fireEvent.click(within(screen.getByRole("region", { name: "Selection" })).getByRole("button", { name: "Delete" }));
  const dialog = screen.getByRole("alertdialog", { name: "Delete 3 expenses?" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("alertdialog")).toBeNull();
  expect(screen.getByRole("region", { name: "Selection" })).toHaveTextContent("3 selected");
  expect(calls.filter((c) => c.method !== "GET")).toEqual([]);
});

test("test_filter_bar_writes_the_url", async () => {
  const calls = renderScreen(routes(() => page(three)), { path: "/g/1/expenses?sort=-amount" });
  await table();
  const bar = screen.getByRole("search", { name: "Filters" });
  fireEvent.change(within(bar).getByLabelText("From"), { target: { value: "2026-09-01" } });
  await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("from=2026-09-01"));
  // The chosen sort survives a filter change.
  expect(screen.getByTestId("where")).toHaveTextContent("sort=-amount");
  await waitFor(() => expect(lists(calls).some((c) => c.path.includes("from=2026-09-01") && c.path.includes("sort=-amount"))).toBe(true));
  fireEvent.change(within(bar).getByLabelText("Paid by"), { target: { value: "2" } });
  await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("payer=2"));
});

test("test_phone_width_still_renders_the_phone_list", async () => {
  const calls = renderScreen(routes(() => page(three)), { width: 390 });
  expect(await screen.findAllByTestId("expense-row")).toHaveLength(3);
  expect(screen.queryByRole("table")).toBeNull();
  expect(lists(calls).every((c) => !c.path.includes("sort="))).toBe(true);
});

describe("search results (055)", () => {
  it("DesktopExpenses with q marks the match in the description", async () => {
    renderScreen(routes(() => page(three)), { path: "/g/1/expenses?q=PIZ" });
    const t = await table();
    await waitFor(() => expect(within(t).getAllByTestId("expense-description")).toHaveLength(3));
    const marks = t.querySelectorAll("mark");
    expect([...marks].map((m) => m.textContent)).toEqual(["Piz"]);
  });

  it("without q no description is marked", async () => {
    renderScreen(routes(() => page(three)));
    const t = await table();
    await waitFor(() => expect(within(t).getAllByTestId("expense-description")).toHaveLength(3));
    expect(t.querySelectorAll("mark")).toHaveLength(0);
  });
});

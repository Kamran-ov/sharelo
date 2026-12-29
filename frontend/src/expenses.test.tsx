import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Outlet, Route, Routes } from "react-router-dom";

import type { CategoryNode, ExpenseRow, GroupDetail } from "./api";
import CategoryPicker from "./components/CategoryPicker";
import Toast from "./components/Toast";
import { MemoryStore, setStoreForTests } from "./lib/deviceStore";
import Expenses from "./pages/Expenses";
import Settings from "./pages/Settings";

const group = {
  id: 1,
  name: "Home",
  currency: "EUR",
  is_main: true,
  link_active: null,
  share_token: "tok",
  my_member_id: 1,
  members: [
    { id: 1, display_name: "Ann", profile_id: 1, is_guest: false },
    { id: 2, display_name: "Bea", profile_id: 2, is_guest: false },
  ],
} as unknown as GroupDetail;

const tree = [
  { id: 10, name: "Food and drink", children: [{ id: 11, name: "Dining out" }, { id: 12, name: "Groceries" }] },
  { id: 20, name: "Uncategorized", children: [{ id: 21, name: "General" }] },
] as unknown as CategoryNode[]; // pre-058 shape: no flags = pickable

const row = (over: Partial<ExpenseRow> = {}): ExpenseRow =>
  ({
    id: 5,
    description: "Rent",
    amount_cents: 4210,
    currency: "EUR",
    original_amount_cents: null,
    original_currency: null,
    rate_used: "1.00000000",
    date: "2026-10-01",
    category: 12,
    split_type: "equal",
    source: "manual",
    notes: "",
    payers: [{ member: 1, paid_cents: 4210 }],
    splits: [{ member: 1, owed_cents: 2105 }, { member: 2, owed_cents: 2105 }],
    created_at: "",
    ...over,
  }) as ExpenseRow;

interface Call {
  method: string;
  path: string;
  body: Record<string, unknown> | null;
}

/** Routes `/api/...` to canned JSON; records every call. */
function mockApi(routes: Record<string, (call: Call) => { status?: number; json?: unknown }>) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      const call: Call = { method: init?.method ?? "GET", path, body: init?.body ? JSON.parse(init.body as string) : null };
      calls.push(call);
      const key = Object.keys(routes).find((k) => `${call.method} ${path}`.startsWith(k));
      const res = key ? routes[key](call) : { status: 404, json: { code: "not_found", detail: "no route" } };
      const status = res.status ?? 200;
      return new Response(status === 204 ? null : JSON.stringify(res.json ?? {}), { status });
    }),
  );
  return calls;
}

function baseRoutes(rows: ExpenseRow[] = [], extra: Parameters<typeof mockApi>[0] = {}) {
  return {
    "GET /me": () => ({ json: {} }),
    "GET /categories/": () => ({ json: tree }),
    "GET /groups/1/category-defaults/": () => ({ json: {} }),
    // 069: what the server says each description was last filed as.
    "GET /groups/1/descriptions/": () => ({ json: rows.map((r) => ({ description: r.description, category: r.category, split: { preset: "equal", params: {} }, payer: 1, last_date: r.date })) }),
    "GET /groups/1/expenses/": () => ({ json: { count: rows.length, page: 1, month_totals: { "2026-10": 4210 }, results: rows } }),
    ...extra,
  };
}

function renderPage(page: string = "expenses", g: GroupDetail = group) {
  document.cookie = "csrftoken=tok";
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/g/1/" + page]}>
        <Routes>
          <Route path="/g/1" element={<Outlet context={g} />}>
            <Route path="expenses" element={<Expenses />} />
            <Route path="settings" element={<Settings />} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function openAdd() {
  const plus = await screen.findByLabelText("Add expense");
  await waitFor(() => expect(plus).toBeEnabled());
  fireEvent.click(plus);
  return screen.findByRole("dialog", { name: "New expense" });
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

test("test_amount_sent_to_api_is_an_integer_from_the_sheet", async () => {
  const calls = mockApi(baseRoutes([], { "POST /groups/1/expenses/": () => ({ status: 201, json: row({ id: 77 }) }) }));
  renderPage();
  await openAdd();
  fireEvent.change(screen.getByLabelText(/Amount/), { target: { value: "42,10" } });
  fireEvent.change(screen.getByLabelText("Description"), { target: { value: "Pizza" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
  const post = calls.find((c) => c.method === "POST")!;
  expect(post.body).toMatchObject({ amount_cents: 4210, preset: "half", category: 21, payer_member: 1, description: "Pizza" });
  expect(Number.isInteger(post.body!.amount_cents)).toBe(true);
});

test("test_undo_sends_delete_within_ten_seconds", async () => {
  const calls = mockApi(
    baseRoutes([], {
      "POST /groups/1/expenses/": () => ({ status: 201, json: row({ id: 77 }) }),
      "DELETE /groups/1/expenses/77/": () => ({ status: 204 }),
    }),
  );
  renderPage();
  await openAdd();
  fireEvent.change(screen.getByLabelText(/Amount/), { target: { value: "5" } });
  fireEvent.change(screen.getByLabelText("Description"), { target: { value: "Tea" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE")).toBe(true));
  expect(calls.find((c) => c.method === "DELETE")!.path).toBe("/groups/1/expenses/77/");
  expect(calls.some((c) => c.path.includes("/-"))).toBe(false);
});

test("test_pending_row_is_not_tappable_and_toast_waits_for_server_id", async () => {
  // 087: the row shows once the expense is stored; a browser that stores nothing keeps the form instead.
  setStoreForTests(new MemoryStore());
  onTestFinished(() => setStoreForTests(null));
  let release!: () => void;
  const gate = new Promise<void>((r) => (release = r));
  const calls = mockApi(baseRoutes([], { "POST /groups/1/expenses/": () => ({ status: 201, json: row({ id: 77 }) }) }));
  const real = globalThis.fetch;
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (init?.method === "POST" && url.endsWith("/expenses/")) await gate;
    return real(url, init);
  });
  renderPage();
  await openAdd();
  fireEvent.change(screen.getByLabelText(/Amount/), { target: { value: "5" } });
  fireEvent.change(screen.getByLabelText("Description"), { target: { value: "Tea" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  const pending = await screen.findByText("saving…");
  expect(pending.closest("li")).toHaveAttribute("aria-busy", "true");
  expect(within(pending.closest("li")!).queryByRole("button")).toBeNull();
  expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
  await act(async () => release());
  expect(await screen.findByRole("button", { name: "Undo" })).toBeInTheDocument();
  expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
});

test("test_notice_with_undo_stays_ten_seconds_and_a_plain_one_five", () => {
  vi.useFakeTimers();
  const onUndo = vi.fn();
  const onDone = vi.fn();
  render(<Toast message="Saved" onUndo={onUndo} onDone={onDone} />);
  act(() => void vi.advanceTimersByTime(9900));
  expect(onDone).not.toHaveBeenCalled();
  act(() => void vi.advanceTimersByTime(200));
  expect(onDone).toHaveBeenCalledTimes(1);
  expect(onUndo).not.toHaveBeenCalled();

  const plainDone = vi.fn();
  render(<Toast message="Copied" onDone={plainDone} />);
  act(() => void vi.advanceTimersByTime(4900));
  expect(plainDone).not.toHaveBeenCalled();
  act(() => void vi.advanceTimersByTime(200));
  expect(plainDone).toHaveBeenCalledTimes(1);
});

test("test_save_disabled_without_rate_until_manual_rate_typed", async () => {
  mockApi(
    baseRoutes([], {
      "GET /groups/1/rate/": () => ({ status: 400, json: { code: "no_rate", detail: "GBP" } }),
    }),
  );
  renderPage();
  await openAdd();
  fireEvent.change(screen.getByLabelText(/Amount/), { target: { value: "10" } });
  fireEvent.change(screen.getByLabelText("Description"), { target: { value: "Tea" } });
  fireEvent.click(screen.getByText("More"));
  fireEvent.change(screen.getByLabelText("Currency"), { target: { value: "GBP" } });
  expect(await screen.findByRole("alert")).toHaveTextContent("No rate for GBP");
  expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Manual rate"), { target: { value: "1,17" } });
  expect(screen.getByRole("button", { name: "Save" })).toBeEnabled();
  expect(screen.getByTestId("converted")).toHaveTextContent("≈ 11.70 EUR");
});

test("test_save_enabled_with_rate_shows_converted_preview", async () => {
  mockApi(baseRoutes([], { "GET /groups/1/rate/": () => ({ json: { currency: "USD", date: "x", rate: "0.90909091" } }) }));
  renderPage();
  await openAdd();
  fireEvent.change(screen.getByLabelText(/Amount/), { target: { value: "100" } });
  fireEvent.change(screen.getByLabelText("Description"), { target: { value: "Tea" } });
  fireEvent.click(screen.getByText("More"));
  fireEvent.change(screen.getByLabelText("Currency"), { target: { value: "USD" } });
  expect(await screen.findByText("≈ 90.91 EUR")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Save" })).toBeEnabled();
});

test("test_row_with_two_payers_opens_read_only_and_sends_no_patch", async () => {
  const multi = row({ payers: [{ member: 1, paid_cents: 2000 }, { member: 2, paid_cents: 2210 }] });
  const calls = mockApi(baseRoutes([multi]));
  renderPage();
  fireEvent.click(await screen.findByText("Rent"));
  expect(await screen.findByText("multiple payers — edit not supported yet")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
  expect(screen.getByRole("button", { name: "Delete" })).toBeInTheDocument();
  expect(calls.some((c) => c.method === "PATCH")).toBe(false);
});

test("test_single_payer_row_edit_sends_the_patch", async () => {
  const calls = mockApi(baseRoutes([row()], { "PATCH /groups/1/expenses/5/": () => ({ json: row() }) }));
  renderPage();
  fireEvent.click(await screen.findByText("Rent"));
  const dialog = await screen.findByRole("dialog", { name: "Edit expense" });
  fireEvent.change(within(dialog).getByLabelText("Description"), { target: { value: "Rent!" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
  await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
  expect(calls.find((c) => c.method === "PATCH")!.body).toEqual({ description: "Rent!", date: "2026-10-01", category: 12 });
});

test("test_description_chip_fills_its_category_and_last_split", async () => {
  mockApi(
    baseRoutes([row({ description: "Weekly shop", category: 12 })], {
      "GET /groups/1/descriptions/": () => ({ json: [{ description: "Weekly shop", category: 12, split: { preset: "personal", params: {} }, payer: 1, last_date: "2026-10-01" }] }),
    }),
  );
  renderPage();
  await screen.findByText("Weekly shop");
  const dialog = within(await openAdd());
  fireEvent.click(await dialog.findByRole("button", { name: "Weekly shop" }));
  expect(dialog.getByLabelText("Description")).toHaveValue("Weekly shop");
  expect(dialog.getByRole("button", { name: /Food and drink › Groceries/ })).toBeInTheDocument();
  expect(dialog.getByRole("button", { name: "Only me" })).toHaveAttribute("aria-pressed", "true");
});

test("test_category_picker_orders_children_by_use_then_seed_order", () => {
  const onPick = vi.fn();
  render(<CategoryPicker tree={tree} counts={new Map([[12, 3]])} current={12} onPick={onPick} />);
  const options = screen.getAllByRole("option").map((o) => o.textContent);
  expect(options).toEqual(["Groceries", "Dining out"]);
  expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual(["Food and drink", "Uncategorized"]);
  fireEvent.click(screen.getByRole("option", { name: "Dining out" }));
  expect(onPick).toHaveBeenCalledWith(11);
});

test("test_settings_percent_default_roundtrips_percent_payer", async () => {
  const calls = mockApi({
    "GET /categories/": () => ({ json: tree }),
    "GET /groups/1/category-defaults/": () => ({ json: {} }),
    "PUT /groups/1/category-defaults/": () => ({ json: {} }),
  });
  renderPage("settings");
  const select = await screen.findByLabelText("Default split for Food and drink › Groceries");
  fireEvent.change(select, { target: { value: "custom" } });
  await waitFor(() => expect(calls.some((c) => c.method === "PUT")).toBe(true));
  expect(calls.find((c) => c.method === "PUT")!.body).toEqual({ "12": { preset: "percentage", params: { percent_payer: 50 } } });
});

test("test_settings_unmapped_default_is_preserved_in_put", async () => {
  const exact = { preset: "exact", params: { cents: { "1": 100 } } };
  const calls = mockApi({
    "GET /categories/": () => ({ json: tree }),
    "GET /groups/1/category-defaults/": () => ({ json: { "11": exact } }),
    "PUT /groups/1/category-defaults/": () => ({ json: {} }),
  });
  renderPage("settings");
  expect(await screen.findByRole("option", { name: "Other (kept)" })).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Default split for Food and drink › Groceries"), { target: { value: "personal" } });
  await waitFor(() => expect(calls.some((c) => c.method === "PUT")).toBe(true));
  expect(calls.find((c) => c.method === "PUT")!.body).toEqual({ "11": exact, "12": { preset: "personal", params: {} } });
});

test("test_month_total_comes_from_the_api_not_the_loaded_rows", async () => {
  mockApi(baseRoutes([row({ amount_cents: 100 })]));
  renderPage();
  expect(await screen.findByTestId("month-total-2026-10")).toHaveTextContent("42.10 EUR");
});

test("test_default_chip_is_general_in_a_group_without_expenses", async () => {
  mockApi(baseRoutes([]));
  renderPage();
  await openAdd();
  expect(screen.getByRole("button", { name: /Uncategorized › General/ })).toBeInTheDocument();
});

test("test_same_currency_row_has_no_original_amount_text_but_foreign_row_has", async () => {
  mockApi(
    baseRoutes([
      row({ id: 1, description: "Local", original_currency: "EUR", original_amount_cents: 4210 }),
      row({ id: 2, description: "Abroad", original_currency: "USD", original_amount_cents: 10000, amount_cents: 9091 }),
    ]),
  );
  renderPage();
  const local = (await screen.findByText("Local")).closest("li")!;
  const abroad = screen.getByText("Abroad").closest("li")!;
  expect(local).not.toHaveTextContent("EUR");
  expect(abroad).toHaveTextContent("100.00 USD");
});

const threeMembers = {
  ...group,
  members: [...group.members, { id: 3, display_name: "Cy", profile_id: 3, is_guest: false }],
} as unknown as GroupDetail;

test("test_custom_split_row_amount_change_keeps_save_disabled_until_advanced_sums", async () => {
  const custom = row({ splits: [{ member: 1, owed_cents: 2000 }, { member: 2, owed_cents: 2210 }] });
  const calls = mockApi(baseRoutes([custom], { "PATCH /groups/1/expenses/5/": () => ({ json: custom }) }));
  renderPage();
  fireEvent.click(await screen.findByText("Rent"));
  const dialog = within(await screen.findByRole("dialog", { name: "Edit expense" }));
  expect(dialog.getByText("Custom split — edit it below")).toBeInTheDocument();
  fireEvent.change(dialog.getByLabelText(/Amount/), { target: { value: "40" } });
  expect(dialog.getByRole("button", { name: "Save" })).toBeDisabled();
  fireEvent.change(dialog.getByLabelText("Exact Bea"), { target: { value: "20" } });
  expect(dialog.getByRole("button", { name: "Save" })).toBeEnabled();
  fireEvent.click(dialog.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
  const body = calls.find((c) => c.method === "PATCH")!.body as { amount_cents: number; preset: string; params: { cents: Record<string, number> } };
  expect(body.amount_cents).toBe(4000);
  expect(body.preset).toBe("exact");
  expect(Object.values(body.params.cents).reduce((a, b) => a + b, 0)).toBe(4000);
});

test.each([
  ["percentage", { preset: "percentage", params: { basis_points: { "1": 7000, "2": 3000 } } }],
  ["full_for_other", { preset: "full_for_other", params: {} }],
])("test_three_member_group_falls_back_to_equal_for_%s_default", async (_name, stored) => {
  const calls = mockApi(
    baseRoutes([], {
      "GET /groups/1/category-defaults/": () => ({ json: { "21": stored } }),
      "POST /groups/1/expenses/": () => ({ status: 201, json: row({ id: 77 }) }),
    }),
  );
  renderPage("expenses", threeMembers);
  const dialog = within(await openAdd());
  expect(dialog.getByRole("combobox", { name: "Who paid" })).toBeInTheDocument();
  expect(dialog.getByRole("button", { name: "Equal among everyone" })).toHaveAttribute("aria-pressed", "true");
  expect(dialog.queryByRole("button", { name: "Custom %" })).toBeNull();
  fireEvent.change(dialog.getByLabelText(/Amount/), { target: { value: "30" } });
  fireEvent.change(dialog.getByLabelText("Description"), { target: { value: "Dinner" } });
  fireEvent.click(dialog.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
  expect(calls.find((c) => c.method === "POST")!.body).toMatchObject({ preset: "equal", amount_cents: 3000 });
});

test("test_settings_in_three_member_group_keeps_percentage_default_as_other_and_offers_no_custom", async () => {
  const stored = { preset: "percentage", params: { basis_points: { "1": 7000, "2": 3000 } } };
  mockApi({
    "GET /categories/": () => ({ json: tree }),
    "GET /groups/1/category-defaults/": () => ({ json: { "12": stored } }),
  });
  renderPage("settings", threeMembers);
  const select = (await screen.findByLabelText("Default split for Food and drink › Groceries")) as HTMLSelectElement;
  expect(select.value).toBe("kept");
  expect(within(select).queryByRole("option", { name: "Custom %" })).toBeNull();
  expect(within(select).queryByRole("option", { name: "All the other" })).toBeNull();
  expect(within(select).getByRole("option", { name: "Other (kept)" })).toBeInTheDocument();
});

test("test_notice_moves_into_the_sheet_that_opens", async () => {
  mockApi(baseRoutes([row()], { "POST /groups/1/expenses/": () => ({ status: 201, json: row({ id: 77 }) }) }));
  renderPage();
  const dialog = within(await openAdd());
  fireEvent.change(dialog.getByLabelText(/Amount/), { target: { value: "5" } });
  fireEvent.change(dialog.getByLabelText("Description"), { target: { value: "Tea" } });
  fireEvent.click(dialog.getByRole("button", { name: "Save" }));
  await screen.findByRole("button", { name: "Undo" });
  fireEvent.click(await screen.findByText("Rent"));
  // Never on top of the sheet's Save button, and not lost either (069 §7).
  const sheet = await screen.findByRole("dialog", { name: "Edit expense" });
  expect(screen.getAllByRole("button", { name: "Undo" })).toHaveLength(1);
  const notice = within(sheet).getByRole("button", { name: "Undo" }).closest("[role=status]")!;
  expect(notice.className).not.toMatch(/fixed/);
});

test("test_repeat_icon_only_for_rule_expenses", async () => {
  mockApi(baseRoutes([row({ id: 1, description: "Rent", recurring_rule: 9 } as Partial<ExpenseRow>), row({ id: 2, description: "Taxi" })]));
  renderPage();
  const rows = await screen.findAllByTestId("expense-row");
  const icon = within(rows[0]).getByLabelText("Created by a recurring rule");
  expect(icon).toHaveAttribute("href", "/g/1/recurring#rule-9");
  expect(within(rows[1]).queryByLabelText("Created by a recurring rule")).toBeNull();
});

test("test_settings_shows_last_run_date_or_never", async () => {
  mockApi(baseRoutes([], { "GET /groups/1/recurring/status/": () => ({ json: { last_run_at: "2026-01-15T07:13:00Z" } }) }));
  renderPage("settings");
  expect(await screen.findByText(/last run: 2026-01-15/)).toBeInTheDocument();
});

test("test_settings_says_never_before_the_first_run", async () => {
  mockApi(baseRoutes([], { "GET /groups/1/recurring/status/": () => ({ json: { last_run_at: null } }) }));
  renderPage("settings");
  expect(await screen.findByText(/last run: never/)).toBeInTheDocument();
});

test("test_merchant_filter_chip_filters_and_clears", async () => {
  const shop = [row({ id: 41, description: "ESSELUNGA SPA 4417" }), row({ id: 42, description: "Esselunga 0921" })];
  const all = [...shop, row({ id: 43, description: "Bar Mario" })];
  const calls = mockApi(
    baseRoutes([], {
      "GET /groups/1/expenses/": (call) =>
        call.path.includes("merchant=")
          ? { json: { count: 2, page: 1, month_totals: { "2026-10": 8420 }, results: shop } }
          : { json: { count: 3, page: 1, month_totals: { "2026-10": 12630 }, results: all } },
    }),
  );
  renderPage("expenses?merchant=esselunga&shop=Esselunga&from=2026-10-01&to=2026-10-31");
  // 032: the 031 shop chip is one of the filter chips; its period is the date chip next to it
  const chip = await screen.findByTestId("chip-merchant");
  expect(chip).toHaveTextContent("Shop: Esselunga");
  expect(screen.getByTestId("chip-date")).toBeInTheDocument(); // its words depend on today (preset names)
  expect(await screen.findByText("Esselunga 0921")).toBeInTheDocument();
  expect(screen.queryByText("Bar Mario")).not.toBeInTheDocument();
  expect(calls.some((c) => c.path === "/groups/1/expenses/?from=2026-10-01&to=2026-10-31&merchant=esselunga&page=1")).toBe(true);

  fireEvent.click(screen.getByRole("button", { name: "Remove filter Shop: Esselunga" }));
  expect(await screen.findByText("Bar Mario")).toBeInTheDocument();
  expect(screen.queryByTestId("chip-merchant")).not.toBeInTheDocument();
});

test("test_failed_undo_keeps_the_expense_and_offers_undo_again", async () => {
  const calls = mockApi(
    baseRoutes([], {
      "POST /groups/1/expenses/": () => ({ status: 201, json: row({ id: 77 }) }),
      "DELETE /groups/1/expenses/77/": () => ({ status: 500, json: { code: "server_error", detail: "boom" } }),
    }),
  );
  renderPage();
  await openAdd();
  fireEvent.change(screen.getByLabelText(/Amount/), { target: { value: "5" } });
  fireEvent.change(screen.getByLabelText("Description"), { target: { value: "Tea" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
  expect(await screen.findByText("Could not undo")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Undo" })).toBeInTheDocument();
  expect(calls.filter((c) => c.method === "DELETE")).toHaveLength(1);
});

test("test_failed_categories_show_a_notice_with_retry_not_a_dead_button", async () => {
  let fail = true;
  mockApi(baseRoutes([], { "GET /categories/": () => (fail ? { status: 500, json: { code: "server_error" } } : { json: tree }) }));
  renderPage();
  expect(await screen.findByText("Could not load categories.")).toBeInTheDocument();
  fail = false;
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(screen.queryByText("Could not load categories.")).toBeNull());
  await waitFor(() => expect(screen.getByLabelText("Add expense")).toBeEnabled());
});

// ---- 039: an edit never blanks what it did not touch; the preview is the saved figure ----

const foreignRow = (over: Partial<ExpenseRow> = {}) =>
  row({
    id: 6,
    description: "Taxi NYC",
    amount_cents: 1100,
    original_amount_cents: 2200,
    original_currency: "USD",
    rate_used: "0.50000000",
    notes: "keep me",
    split_type: "percentage",
    payers: [{ member: 2, paid_cents: 1100 }],
    splits: [{ member: 1, owed_cents: 660 }, { member: 2, owed_cents: 440 }],
    ...over,
  });

test("test_edit_of_one_field_sends_no_other_stored_field", async () => {
  const calls = mockApi(baseRoutes([foreignRow()], { "PATCH /groups/1/expenses/6/": () => ({ json: foreignRow({ description: "Cab" }) }) }));
  renderPage();
  fireEvent.click(await screen.findByText("Taxi NYC"));
  const dialog = await screen.findByRole("dialog", { name: "Edit expense" });
  fireEvent.change(within(dialog).getByLabelText("Description"), { target: { value: "Cab" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
  await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
  const body = calls.find((c) => c.method === "PATCH")!.body!;
  // Only what changed, plus date and category restated with their stored values.
  expect(body).toEqual({ description: "Cab", date: "2026-10-01", category: 12 });
});

test("test_edit_preview_converts_at_the_stored_rate_like_the_server", async () => {
  // Expected cents from ledger.services.rates.convert_with_rate (see the 039 REPORT):
  // (1225, '0.50000000') -> 612, a half-cent tie that rounds half-even (half-up gives 613);
  // (1225, '0.45') -> 551.
  const calls = mockApi(baseRoutes([foreignRow()], { "GET /groups/1/rate/": () => ({ json: { currency: "USD", date: "2026-10-02", rate: "0.45" } }) }));
  renderPage();
  fireEvent.click(await screen.findByText("Taxi NYC"));
  const dialog = await screen.findByRole("dialog", { name: "Edit expense" });
  fireEvent.change(within(dialog).getByLabelText(/Amount/), { target: { value: "12.25" } });
  expect(await within(dialog).findByTestId("converted")).toHaveTextContent("≈ 6.12 EUR");
  expect(calls.some((c) => c.path.startsWith("/groups/1/rate/"))).toBe(false);
  // The edit sheet has no rate field while currency and date are unchanged.
  expect(within(dialog).queryByLabelText("Manual rate")).toBeNull();
  fireEvent.change(within(dialog).getByLabelText("Date"), { target: { value: "2026-10-02" } });
  await waitFor(() => expect(within(dialog).getByTestId("converted")).toHaveTextContent("≈ 5.51 EUR"));
  expect(calls.some((c) => c.path === "/groups/1/rate/?currency=USD&date=2026-10-02")).toBe(true);
});

// ---- 044 ----

test("test_settings_last_run_is_the_server_zone_date_not_utc", async () => {
  // 23:30 UTC on the 15th is 00:30 on the 16th in Rome (/api/me time_zone).
  mockApi(
    baseRoutes([], {
      "GET /me": () => ({ json: { time_zone: "Europe/Rome" } }),
      "GET /groups/1/recurring/status/": () => ({ json: { last_run_at: "2026-01-15T23:30:00Z" } }),
    }),
  );
  renderPage("settings");
  expect(await screen.findByText(/last run: 2026-01-16/)).toBeInTheDocument();
});

test("test_big_amounts_are_grouped_on_expense_rows", async () => {
  mockApi(baseRoutes([row({ id: 9, description: "Car", amount_cents: 1234567, payers: [{ member: 1, paid_cents: 1234567 }], splits: [{ member: 1, owed_cents: 617284 }, { member: 2, owed_cents: 617283 }] })]));
  renderPage();
  const r = await screen.findByTestId("expense-row");
  expect(r).toHaveTextContent("12,345.67");
  expect(r).not.toHaveTextContent("12345.67");
});

test("test_one_rate_request_per_foreign_amount_and_one_more_per_date_change", async () => {
  const calls = mockApi(baseRoutes([], { "GET /groups/1/rate/": () => ({ json: { currency: "USD", date: "2026-10-01", rate: "0.90000000" } }) }));
  renderPage();
  const dialog = await openAdd();
  fireEvent.change(within(dialog).getByLabelText(/Amount/), { target: { value: "10" } });
  fireEvent.change(within(dialog).getByRole("combobox", { name: "Currency" }), { target: { value: "USD" } });
  await waitFor(() => expect(within(dialog).getByTestId("converted")).toHaveTextContent("≈ 9.00 EUR"));
  // Typing (re-renders) must not refetch the same (currency, date).
  fireEvent.change(within(dialog).getByLabelText(/Amount/), { target: { value: "20" } });
  fireEvent.change(within(dialog).getByLabelText("Description"), { target: { value: "Cab" } });
  await act(async () => {});
  const rate = () => calls.filter((c) => c.path.startsWith("/groups/1/rate/"));
  expect(rate()).toHaveLength(1);
  fireEvent.change(within(dialog).getByLabelText("Date"), { target: { value: "2026-10-02" } });
  await waitFor(() => expect(rate()).toHaveLength(2));
  await act(async () => {});
  expect(rate()).toHaveLength(2);
});

test("test_filter_sheet_fetches_nothing_on_open_and_once_on_apply", async () => {
  const calls = mockApi(baseRoutes());
  renderPage();
  const filters = await screen.findByRole("button", { name: "Filters" });
  await waitFor(() => expect(filters).toBeEnabled());
  const before = calls.length;
  fireEvent.click(filters);
  const sheet = await screen.findByRole("dialog", { name: "Filters" });
  fireEvent.change(within(sheet).getByLabelText("Lowest amount"), { target: { value: "5" } });
  await act(async () => {});
  expect(calls.length).toBe(before);
  fireEvent.click(within(sheet).getByRole("button", { name: "Show results" }));
  await waitFor(() => expect(calls.filter((c) => c.path.includes("min_amount=500"))).toHaveLength(1));
  await act(async () => {});
  expect(calls.length).toBe(before + 1);
});

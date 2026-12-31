import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Outlet, Route, Routes } from "react-router-dom";

import type { GroupDetail } from "./api";
import { lookAhead } from "./lib/lookAhead.fixture";
import Insights from "./pages/Insights";
import InsightsCategory from "./pages/InsightsCategory";
import BudgetSettings from "./pages/BudgetSettings";

const group = { id: 7, name: "Home", currency: "EUR", is_main: true, my_member_id: 1, members: [] } as unknown as GroupDetail;
const ME = { authenticated: true, profile: { id: 1, display_name: "Ann", main_group_id: 7 }, guest_memberships: [] };
const report = { currency: "EUR", from: "2026-11-01", to: "2026-11-30", total_cents: 50000, per_month_cents: null, rows: [{ key: "20", label: "Food and drink", cents: 50000, compare_cents: 0, diff_cents: 50000 }], changes: [] };
const statusRow = (over: object) => ({
  period: "monthly",
  period_from: "2026-11-01",
  period_to: "2026-11-30",
  person_id: null,
  budget_id: 1,
  category_id: 21,
  category_label: "Food and drink › Groceries",
  level: 2,
  limit_cents: 40000,
  spent_cents: 31280,
  remaining_cents: 8720,
  over_by_cents: 0,
  percent_tenths: 782,
  state: "ok",
  projected_cents: null,
  projected_over: false,
  projected_estimated: false,
  ...over,
});
const STATUS = {
  currency: "EUR",
  month: "2026-11",
  rows: [
    statusRow({}),
    statusRow({ budget_id: 2, category_id: 20, category_label: "Food and drink", level: 1, limit_cents: 50000, spent_cents: 40350, percent_tenths: 807, state: "warning" }),
    statusRow({ budget_id: 3, category_id: 30, category_label: "Transportation", level: 1, limit_cents: 40000, spent_cents: 42310, over_by_cents: 2310, percent_tenths: 1057, state: "over", projected_cents: 51240, projected_over: true, projected_estimated: true }),
  ],
};
const TREE = [{ id: 20, name: "Food and drink", children: [{ id: 21, name: "Groceries" }] }];

type Call = { method: string; path: string; body: unknown };

function mockApi(map: (method: string, path: string) => { status?: number; body?: unknown }) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      const method = init?.method ?? "GET";
      calls.push({ method, path, body: init?.body ? JSON.parse(String(init.body)) : undefined });
      const { status = 200, body = {} } = map(method, path);
      return new Response(status === 204 ? null : JSON.stringify(body), { status });
    }),
  );
  return calls;
}

function insightsRoutes(status: unknown) {
  return (_m: string, path: string) => {
    if (path === "/me") return { body: ME };
    if (path.startsWith("/groups/7/budgets/status/")) return { body: status };
    if (path.includes("by=top_expenses")) return { body: { ...report, rows: [] } };
    if (path.includes("/look-ahead/")) return { body: lookAhead() };
    return { body: report };
  };
}

function renderAt(url: string, element: JSX.Element) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[url]}>
        <Routes>
          <Route path="/g/7" element={<Outlet context={group} />}>
            <Route path="insights" element={<Insights />} />
            <Route path="insights/category/:cat" element={<InsightsCategory />} />
            <Route path="settings" element={element} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 10, 28, 12));
  window.localStorage.clear();
  // 051: Insights here are the Home scope (budgets and trips are Home cards).
  window.localStorage.setItem("sharelo.insights.scope", "home");
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

test("test_budgets_card_sits_below_the_hero_with_one_row_per_budget", async () => {
  const calls = mockApi(insightsRoutes(STATUS));
  renderAt("/g/7/insights", <div />);
  const card = await screen.findByRole("region", { name: "Budgets" });
  expect(within(card).getAllByTestId("budget-row")).toHaveLength(3);
  expect(within(card).getByText("312.80 / 400.00")).toBeInTheDocument();
  const headings = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
  expect(headings.slice(0, 3)).toEqual(["Insights", "Look ahead", "Budgets"]);
  expect(calls.some((c) => c.path === "/groups/7/budgets/status/?month=2026-11")).toBe(true);
});

test("test_warning_and_over_rows_carry_icon_and_words_not_colour_alone", async () => {
  mockApi(insightsRoutes(STATUS));
  renderAt("/g/7/insights", <div />);
  const rows = await screen.findAllByTestId("budget-row");
  const [ok, warning, over] = ["ok", "warning", "over"].map((s) => rows.find((r) => r.dataset.state === s)!);
  expect(within(ok).getByTestId("budget-state").querySelector("svg")).toBeNull();
  expect(within(warning).getByTestId("budget-state")).toHaveTextContent("80.7% · almost used");
  expect(within(warning).getByTestId("budget-state").querySelector("svg")).not.toBeNull();
  expect(within(over).getByTestId("budget-state")).toHaveTextContent("105.7% · over by 23.10");
  expect(within(over).getByTestId("budget-state").querySelector("svg")).not.toBeNull();
  expect(within(over).getByText("expected 512.40")).toBeInTheDocument();
  expect(within(over).getByRole("img")).toHaveAccessibleName("Transportation: 423.10 of 400.00, 105.7%, over by 23.10, expected 512.40");
});

test("test_budgets_card_absent_without_budgets", async () => {
  mockApi(insightsRoutes({ currency: "EUR", month: "2026-11", rows: [] }));
  renderAt("/g/7/insights", <div />);
  await screen.findByTestId("hero-total");
  await waitFor(() => expect(screen.getAllByRole("heading", { level: 2 }).length).toBeGreaterThan(2));
  expect(screen.queryByRole("region", { name: "Budgets" })).toBeNull();
});

// 071: the year view asks for that year's yearly budgets; before, it asked for none and showed none.
test("test_year_view_shows_only_the_yearly_budgets_it_asked_for", async () => {
  const calls = mockApi(insightsRoutes({ currency: "EUR", month: null, year: 2026, rows: [] }));
  renderAt("/g/7/insights?view=year&period=2026", <div />);
  await screen.findByTestId("hero-total");
  expect(screen.queryByRole("region", { name: "Budgets" })).toBeNull();
  await waitFor(() => expect(calls.filter((c) => c.path.includes("/budgets/")).map((c) => c.path)).toEqual(["/groups/7/budgets/status/?year=2026"]));
});

test("test_category_page_shows_its_bar_only_when_it_has_a_budget", async () => {
  mockApi(insightsRoutes(STATUS));
  renderAt("/g/7/insights/category/20?view=month&period=2026-11", <div />);
  const card = await screen.findByRole("region", { name: "Budget" });
  expect(within(card).getAllByTestId("budget-row")).toHaveLength(1);
  expect(within(card).getByTestId("budget-state")).toHaveTextContent("almost used");
});

test("test_category_page_without_budget_has_no_bar", async () => {
  mockApi(insightsRoutes(STATUS));
  renderAt("/g/7/insights/category/99?view=month&period=2026-11", <div />);
  await screen.findByTestId("hero-total");
  await waitFor(() => expect(screen.queryByText("Loading…")).toBeNull());
  expect(screen.queryByRole("region", { name: "Budget" })).toBeNull();
});

function settingsRoutes(list: unknown[], post?: { status: number; body: unknown }) {
  return (method: string, path: string) => {
    if (path.startsWith("/categories/")) return { body: TREE };
    if (method === "POST" && path === "/groups/7/budgets/") return post ?? { status: 201, body: {} };
    if (method === "PATCH") return { body: {} };
    if (method === "DELETE") return { status: 204 };
    if (path === "/groups/7/budgets/") return { body: list };
    return { body: {} };
  };
}

const BUDGET = { id: 5, category: 21, category_label: "Food and drink › Groceries", level: 2, amount_cents: 40000 };

test("test_settings_add_budget_posts_category_and_cents", async () => {
  const calls = mockApi(settingsRoutes([]));
  renderAt("/g/7/settings", <BudgetSettings group={group} />);
  fireEvent.click(await screen.findByRole("button", { name: "Add budget" }));
  fireEvent.change(screen.getByLabelText("Budget category"), { target: { value: "21" } });
  fireEvent.change(screen.getByLabelText("Monthly limit"), { target: { value: "400" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ category: 21, amount_cents: 40000 }));
});

test("test_settings_shows_budget_exists_refusal", async () => {
  mockApi(settingsRoutes([], { status: 400, body: { code: "budget_exists", detail: "x" } }));
  renderAt("/g/7/settings", <BudgetSettings group={group} />);
  fireEvent.click(await screen.findByRole("button", { name: "Add budget" }));
  fireEvent.change(screen.getByLabelText("Budget category"), { target: { value: "21" } });
  fireEvent.change(screen.getByLabelText("Monthly limit"), { target: { value: "400" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("That category already has a budget.");
});

test("test_settings_edit_and_delete_call_the_budget_endpoints", async () => {
  const calls = mockApi(settingsRoutes([BUDGET]));
  renderAt("/g/7/settings", <BudgetSettings group={group} />);
  expect(await screen.findByTestId("budget")).toHaveTextContent("Food and drink › Groceries · 400.00 a month");
  fireEvent.click(screen.getByRole("button", { name: "Edit" }));
  const form = screen.getByRole("form", { name: "Edit budget Food and drink › Groceries" });
  fireEvent.change(within(form).getByLabelText("Monthly limit"), { target: { value: "450,50" } });
  fireEvent.click(within(form).getByRole("button", { name: "Save" }));
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH")).toEqual({ method: "PATCH", path: "/groups/7/budgets/5/", body: { amount_cents: 45050 } }));
  fireEvent.click(screen.getByRole("button", { name: "Delete" }));
  fireEvent.click(screen.getByRole("button", { name: "Delete it" }));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.path === "/groups/7/budgets/5/")).toBe(true));
});

test("test_editing_one_limit_sends_only_it_and_the_other_budget_survives_the_refetch", async () => {
  // 039: two budgets; only the first one's limit is edited.
  const other = { id: 6, category: 11, category_label: "Food and drink › Dining out", level: 2, amount_cents: 15000 };
  let first = BUDGET;
  const calls = mockApi((method: string, path: string) => {
    if (path.startsWith("/categories/")) return { body: TREE };
    if (method === "PATCH") {
      first = { ...first, amount_cents: 45050 };
      return { body: first };
    }
    if (path === "/groups/7/budgets/") return { body: [first, other] };
    return { body: {} };
  });
  renderAt("/g/7/settings", <BudgetSettings group={group} />);
  await screen.findAllByTestId("budget");
  fireEvent.click(screen.getAllByRole("button", { name: "Edit" })[0]);
  const form = screen.getByRole("form", { name: "Edit budget Food and drink › Groceries" });
  fireEvent.change(within(form).getByLabelText("Monthly limit"), { target: { value: "450,50" } });
  fireEvent.click(within(form).getByRole("button", { name: "Save" }));
  await waitFor(() => expect(calls.filter((c) => c.method === "PATCH")).toEqual([{ method: "PATCH", path: "/groups/7/budgets/5/", body: { amount_cents: 45050 } }]));
  await waitFor(() => expect(screen.getAllByTestId("budget")[0]).toHaveTextContent("450.50 a month"));
  expect(screen.getAllByTestId("budget")[1]).toHaveTextContent("Food and drink › Dining out · 150.00 a month");
});

// ---- 071 ----

test("test_suggest_fills_the_limit_and_saves_nothing", async () => {
  const suggestion = { currency: "EUR", months: [{ month: "2026-10", cents: 31280 }], average_cents: 31280, suggested_cents: 31280 };
  const base = settingsRoutes([]);
  const calls = mockApi((method, path) => (path.includes("/budgets/suggestion/") ? { body: suggestion } : base(method, path)));
  renderAt("/g/7/settings", <BudgetSettings group={group} />);
  fireEvent.click(await screen.findByRole("button", { name: "Add budget" }));
  expect(screen.getByRole("button", { name: "Suggest a limit" })).toBeDisabled(); // no category yet
  fireEvent.change(screen.getByLabelText("Budget category"), { target: { value: "21" } });
  fireEvent.change(screen.getByLabelText("For"), { target: { value: "me" } });
  fireEvent.click(screen.getByRole("button", { name: "Suggest a limit" }));
  fireEvent.click(await screen.findByRole("button", { name: "Use 312.80" }));
  expect(calls.find((c) => c.path.includes("suggestion"))?.path).toBe("/groups/7/budgets/suggestion/?category=21&person=me&period=monthly");
  expect(screen.getByLabelText("Monthly limit")).toHaveValue("312.80");
  expect(calls.some((c) => c.method === "POST")).toBe(false);
  // Another question: the old answer goes away.
  fireEvent.change(screen.getByLabelText("Period"), { target: { value: "yearly" } });
  expect(screen.queryByTestId("budget-suggestion")).toBeNull();
  expect(screen.queryByLabelText("Carry over what is left or overspent")).toBeNull();
  fireEvent.click(screen.getByLabelText("Others in Home can see it"));
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ category: 21, amount_cents: 31280, period: "yearly", person: "me", visible_to_others: true }));
});

test("test_a_failed_suggestion_is_said_and_the_form_still_saves", async () => {
  const base = settingsRoutes([]);
  const calls = mockApi((method, path) => (path.includes("/budgets/suggestion/") ? { status: 500, body: { code: "x", detail: "broken" } } : base(method, path)));
  renderAt("/g/7/settings", <BudgetSettings group={group} />);
  fireEvent.click(await screen.findByRole("button", { name: "Add budget" }));
  fireEvent.change(screen.getByLabelText("Budget category"), { target: { value: "21" } });
  fireEvent.click(screen.getByRole("button", { name: "Suggest a limit" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("broken");
  fireEvent.change(screen.getByLabelText("Monthly limit"), { target: { value: "5" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
});

test("test_a_home_of_one_person_is_not_asked_for_whom", async () => {
  mockApi(settingsRoutes([]));
  renderAt("/g/7/settings", <BudgetSettings group={{ ...group, is_solo: true }} />);
  fireEvent.click(await screen.findByRole("button", { name: "Add budget" }));
  expect(screen.queryByLabelText("For")).toBeNull();
  expect(screen.getByLabelText("Period")).toBeInTheDocument();
});

test("test_a_budget_shared_with_me_has_no_edit_or_delete", async () => {
  const shared = { ...BUDGET, id: 8, period: "monthly", person_id: 2, person_name: "Bea", mine: false, visible_to_others: true };
  const mine = { ...BUDGET, id: 9, period: "yearly", person_id: 1, person_name: "Ann", mine: true, visible_to_others: false };
  const calls = mockApi(settingsRoutes([shared, mine]));
  renderAt("/g/7/settings", <BudgetSettings group={group} />);
  const rows = await screen.findAllByTestId("budget");
  expect(rows.map((r) => within(r).queryByRole("button", { name: "Edit" }) !== null)).toEqual([true, false]);
  expect(rows.map((r) => within(r).queryByRole("button", { name: "Delete" }) !== null)).toEqual([true, false]);
  expect(rows[0]).toHaveTextContent("400.00 a year");
  fireEvent.click(within(rows[0]).getByRole("button", { name: "Edit" }));
  fireEvent.click(screen.getByLabelText("Others in Home can see it"));
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH")).toMatchObject({ path: "/groups/7/budgets/9/", body: { visible_to_others: true } }));
});

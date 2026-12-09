import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Outlet, Route, Routes } from "react-router-dom";

import type { GroupDetail } from "./api";
import { ROUTER_FUTURE } from "./lib/router";
import { groupTabs, TABS } from "./pages/GroupShell";
import Insights from "./pages/Insights";
import InsightsCategory from "./pages/InsightsCategory";

const group = { id: 7, name: "Home", currency: "EUR", is_main: true, my_member_id: 1, members: [] } as unknown as GroupDetail;

const NOV = {
  currency: "EUR",
  from: "2026-11-01",
  to: "2026-11-30",
  total_cents: 184230,
  projection_cents: 197389,
  per_month_cents: null,
  compare: { from: "2026-10-01", to: "2026-10-31", total_cents: 170510 },
  rows: [
    { key: "10", label: "Home", cents: 95000, compare_cents: 95000, diff_cents: 0 },
    { key: "20", label: "Food and drink", cents: 48640, compare_cents: 46100, diff_cents: 2540 },
    { key: "trip:5", label: "Rome", cents: 14000, compare_cents: 0, diff_cents: 14000 },
    { key: "30", label: "Transportation", cents: 0, compare_cents: 7400, diff_cents: -7400 },
  ],
  changes: [
    { key: "trip:5", label: "Rome", cents: 14000, compare_cents: 0, diff_cents: 14000 },
    { key: "30", label: "Transportation", cents: 0, compare_cents: 7400, diff_cents: -7400 },
    { key: "20", label: "Food and drink", cents: 48640, compare_cents: 46100, diff_cents: 2540 },
  ],
};
const LAST_YEAR = { ...NOV, compare: { from: "2025-11-01", to: "2025-11-30", total_cents: 190000 }, changes: [{ key: "20", label: "Food and drink", cents: 48640, compare_cents: 40000, diff_cents: 8640 }] };
const empty = (over: object = {}) => ({ currency: "EUR", from: "2026-11-01", to: "2026-11-30", rows: [], total_cents: 0, projection_cents: null, per_month_cents: null, ...over });

function mockApi(map: (path: string) => unknown) {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      const path = url.replace(/^\/api/, "");
      calls.push(path);
      return new Response(JSON.stringify(map(path)), { status: 200 });
    }),
  );
  return calls;
}

const SUBS = empty({
  rows: [
    { key: "rule:3", label: "Rent", cents: 570000, rule_id: 3, group_id: 7, group_name: "Home", frequency: "monthly" },
    { key: "rule:9", label: "Locker", cents: 9600, rule_id: 9, group_id: 5, group_name: "Rome", frequency: "yearly" },
  ],
  total_cents: 579600,
  per_month_cents: 48300,
});
const SHOPS = empty({
  rows: [
    { key: "merchant:esselunga", label: "Esselunga", cents: 10000, count: 2, merchant: "esselunga" },
    { key: "merchant:bar mario", label: "Bar Mario", cents: 1500, count: 1, merchant: "bar mario" },
  ],
});

const TRIP_DAYS = empty({
  from: "2026-11-03",
  to: "2026-11-07",
  rows: ["03", "04", "05", "06", "07"].map((d, i) => ({ key: `2026-11-${d}`, label: `2026-11-${d}`, cents: [4000, 0, 12000, 2500, 6000][i] })),
  total_cents: 24500,
  days: 5,
  per_day_cents: 4900,
  tallest: ["2026-11-05", "2026-11-07", "2026-11-03"],
});

function defaultRoutes(path: string): unknown {
  if (path.includes("by=day")) return path.startsWith("/groups/7/") ? empty({ from: "2026-01-02", to: "2026-11-20", rows: [], days: 323, per_day_cents: null, tallest: [] }) : TRIP_DAYS;
  if (path === "/me") return { authenticated: true, profile: { main_group_id: 7 }, guest_memberships: [] };
  if (path.includes("/budgets/status/")) return { month: "2026-11", currency: "EUR", rows: [] };
  if (path.includes("by=subscriptions")) return SUBS;
  if (path.includes("by=top_merchants")) return SHOPS;
  if (path.includes("by=fixed_flexible")) return empty({ rows: [{ key: "fixed", label: "Fixed", cents: 108440 }, { key: "flexible", label: "Flexible", cents: 75790 }], total_cents: 184230 });
  if (path.includes("by=month")) return empty({ rows: [{ key: "2026-10", label: "2026-10", cents: 170510 }, { key: "2026-11", label: "2026-11", cents: 184230 }] });
  if (path.includes("by=year")) return empty({ rows: [{ key: "2025", label: "2025", cents: 2288000 }, { key: "2026", label: "2026", cents: 2066200 }], projection_cents: 2250000 });
  if (path.includes("by=trip")) return empty({ rows: [{ key: "trip:5", label: "Rome", cents: 162000, first: "2026-07-01", last: "2026-07-05", days: 5, per_day_cents: 32400 }] });
  if (path.includes("compare=last_year")) return LAST_YEAR;
  return NOV;
}

function renderAt(url: string, routes = defaultRoutes) {
  const calls = mockApi(routes);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter future={ROUTER_FUTURE} initialEntries={[url]}>
        <Routes>
          <Route path="/g/7" element={<Outlet context={group} />}>
            <Route path="insights" element={<Insights />} />
            <Route path="insights/category/:cat" element={<InsightsCategory />} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return calls;
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 10, 28, 12));
  window.localStorage.clear();
  // The tests above 051 are the Home scope's; the group scope has its own tests below.
  window.localStorage.setItem("sharelo.insights.scope", "home");
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

test("test_month_view_shows_cards_in_board_order", async () => {
  renderAt("/g/7/insights");
  expect(await screen.findByTestId("hero-total")).toHaveTextContent("1,842.30");
  expect(screen.getByTestId("hero-subtitle")).toHaveTextContent("spent in November · 137.20 more than October");
  const titles = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
  await waitFor(() => expect(screen.getAllByRole("heading", { level: 2 }).length).toBeGreaterThan(6));
  expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual([
    "Insights",
    "Where it went",
    "Fixed vs flexible",
    "Subscriptions",
    "Top shops",
    "Biggest changes vs October",
    "Last 6 months",
    "Year over year",
    "Trips this year",
  ]);
  expect(titles[0]).toBe("Insights");
  expect(screen.getByText(/On track for ~1,973.89/)).toBeInTheDocument();
});

test("test_bars_have_accessible_labels_and_trip_tag", async () => {
  renderAt("/g/7/insights");
  expect(await screen.findByRole("link", { name: "Food and drink: 486.40" })).toHaveAttribute("href", "/g/7/insights/category/20?view=month&period=2026-11&trips=lines&scope=home");
  const rome = screen.getByRole("link", { name: "Rome: 140.00" });
  expect(within(rome).getByText("trip")).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: /Transportation/ })).toBeNull(); // zero this month: no bar
  expect(await screen.findByRole("img", { name: "2026-11: 1,842.30" })).toBeInTheDocument();
});

test("test_show_as_table_renders_the_same_numbers", async () => {
  renderAt("/g/7/insights");
  const card = await screen.findByRole("region", { name: "Where it went" });
  fireEvent.click(within(card).getByRole("button", { name: "Show as table" }));
  const table = within(card).getByRole("table");
  expect(within(table).getByRole("rowheader", { name: "Food and drink" }).nextSibling).toHaveTextContent("486.40");
  expect(within(table).getAllByRole("row")).toHaveLength(1 + 3);
});

test("test_switch_to_last_year_changes_subtitle_and_changes_and_is_remembered", async () => {
  const calls = renderAt("/g/7/insights");
  fireEvent.click(await screen.findByRole("button", { name: "vs Nov 2025" }));
  await waitFor(() => expect(screen.getByTestId("hero-subtitle")).toHaveTextContent("57.70 less than November 2025"));
  expect(screen.getByRole("heading", { name: "Biggest changes vs November 2025" })).toBeInTheDocument();
  expect(screen.getAllByTestId("change-row")).toHaveLength(1);
  expect(calls.some((c) => c.includes("compare=last_year"))).toBe(true);
  expect(window.localStorage.getItem("sharelo.insights.compare")).toBe("last_year");
});

test("test_remembered_compare_is_used_on_open", async () => {
  window.localStorage.setItem("sharelo.insights.compare", "last_year");
  const calls = renderAt("/g/7/insights");
  await screen.findByTestId("hero-total");
  expect(calls.find((c) => c.includes("compare="))).toContain("compare=last_year");
});

test("test_page_renders_when_storage_throws", async () => {
  const get = vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
    throw new Error("denied");
  });
  renderAt("/g/7/insights");
  expect(await screen.findByTestId("hero-total")).toHaveTextContent("1,842.30");
  get.mockRestore();
});

test("test_year_view_order_and_requests", async () => {
  const calls = renderAt("/g/7/insights?view=year&period=2026");
  await screen.findByTestId("hero-total");
  await waitFor(() => expect(screen.getAllByRole("heading", { level: 2 }).length).toBeGreaterThan(6));
  expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual([
    "Insights",
    "Month by month",
    "Where it went",
    "Fixed vs flexible",
    "Subscriptions",
    "Top shops",
    "Biggest changes vs last year",
    "Year over year",
    "Trips this year",
  ]);
  expect(screen.getByRole("button", { name: "vs last year" })).toBeInTheDocument();
  expect(calls.some((c) => c.includes("from=2026-01-01&to=2026-12-31&compare=prev"))).toBe(true);
});

test("test_empty_month_says_nothing_spent", async () => {
  renderAt("/g/7/insights?view=month&period=2026-10", (path) => (path.includes("by=") ? empty() : empty({ compare: { from: "2026-09-01", to: "2026-09-30", total_cents: 0 }, changes: [] })));
  expect(await screen.findByText("Nothing spent in October 2026 yet.")).toBeInTheDocument();
  expect(screen.queryByRole("region", { name: "Where it went" })).toBeNull();
});

test("test_next_is_disabled_on_the_current_period", async () => {
  renderAt("/g/7/insights");
  expect(await screen.findByRole("button", { name: "Next month" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Previous month" }));
  expect(await screen.findByTestId("period")).toHaveTextContent("October 2026");
  expect(screen.getByRole("button", { name: "Next month" })).toBeEnabled();
});

test("test_category_screen_shows_children_trend_and_biggest", async () => {
  renderAt("/g/7/insights/category/20?view=month&period=2026-11&trips=lines", (path) => {
    if (path.includes("by=top_expenses")) return empty({ rows: [{ key: "expense:1", label: "Esselunga", cents: 16820, date: "2026-11-18", category: "Groceries" }] });
    if (path.includes("by=month")) return empty({ rows: [{ key: "2026-11", label: "2026-11", cents: 48640 }] });
    if (path.includes("level=2")) return empty({ rows: [{ key: "21", label: "Groceries", cents: 31280 }, { key: "22", label: "Dining out", cents: 17360 }], total_cents: 48640 });
    return NOV;
  });
  expect(await screen.findByRole("heading", { name: "Food and drink" })).toBeInTheDocument();
  expect(screen.getByTestId("hero-subtitle")).toHaveTextContent("26% of November · 25.40 more than October");
  // 032: a sub-category row opens the expense list filtered to it
  expect(await screen.findByRole("link", { name: "Groceries: 312.80" })).toHaveAttribute("href", expect.stringMatching(/^\/g\/\d+\/expenses\?from=2026-11-01&to=2026-11-30&category=\d+$/));
  expect(await screen.findByText("Groceries · 18 Nov")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Back to Insights" })).toHaveAttribute("href", "/g/7/insights?view=month&period=2026-11");
});

test("test_insights_tab_in_every_group_for_everyone", () => {
  // 051 replaces "only for profiles with a main group": guests and profiles without Home see the
  // group's own Insights.
  expect(groupTabs(false).map(([path]) => path)).toContain("insights");
  expect(groupTabs(true).map(([path]) => path)).toEqual(["expenses", "insights", "recurring", "settings"]);
});

test("test_insights_tab_sits_between_balances_and_recurring", () => {
  expect(TABS.map(([, label]) => label)).toEqual(["Expenses", "Balances", "Insights", "Recurring", "Settings"]);
});

test("test_subscriptions_card_shows_year_and_month_totals_and_links_rules", async () => {
  renderAt("/g/7/insights");
  const card = await screen.findByRole("region", { name: "Subscriptions" });
  await waitFor(() => expect(within(card).getByTestId("subscriptions-total")).toHaveTextContent("5,796.00 / year · 483.00 / month"));
  const rows = within(card).getAllByTestId("subscription-row");
  expect(rows.map((r) => r.textContent)).toEqual(["Rentmonthly5,700.00", "Lockeryearly · Rome96.00"]);
  expect(within(rows[0]).getByRole("link")).toHaveAttribute("href", "/g/7/recurring#rule-3");
  expect(within(rows[1]).getByRole("link")).toHaveAttribute("href", "/g/5/recurring#rule-9");
});

test("test_top_shops_card_shows_visits_and_links_filtered_list", async () => {
  // Opened inside a trip (/g/5): the tap still opens the MAIN group's (7) expense list.
  const calls = mockApi(defaultRoutes);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const trip = { ...group, id: 5, name: "Rome", is_main: false, link_active: true } as unknown as GroupDetail; // 051: Home scope needs an active link
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter future={ROUTER_FUTURE} initialEntries={["/g/5/insights"]}>
        <Routes>
          <Route path="/g/5" element={<Outlet context={trip} />}>
            <Route path="insights" element={<Insights />} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const card = await screen.findByRole("region", { name: "Top shops" });
  await waitFor(() => expect(within(card).getAllByTestId("shop-row")).toHaveLength(2));
  const first = within(card).getAllByTestId("shop-row")[0];
  expect(first).toHaveTextContent("Esselunga2 visits100.00");
  await waitFor(() => expect(within(first).getByRole("link")).toHaveAttribute("href", "/g/7/expenses?merchant=esselunga&shop=Esselunga&from=2026-11-01&to=2026-11-30"));
  expect(calls.some((c) => c.includes("from=2026-11-01&to=2026-11-30&by=top_merchants"))).toBe(true);
});

test("test_cards_show_empty_text", async () => {
  renderAt("/g/7/insights", (path) => (path.includes("by=subscriptions") || path.includes("by=top_merchants") ? empty() : defaultRoutes(path)));
  expect(await screen.findByText("No active recurring rules.")).toBeInTheDocument();
  expect(await screen.findByText("No shop expenses in November 2026.")).toBeInTheDocument();
});

// ---- 051: a group's own Insights ----

function renderGroup(url: string, g: object, me: object, routes = defaultRoutes) {
  const calls = mockApi((path) => (path === "/me" ? me : routes(path)));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter future={ROUTER_FUTURE} initialEntries={[url]}>
        <Routes>
          <Route path="/g/5" element={<Outlet context={{ ...group, id: 5, name: "Rome", is_main: false, link_active: true, is_solo: false, ...g }} />}>
            <Route path="insights" element={<Insights />} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return calls;
}
const PROFILE = { authenticated: true, profile: { id: 1, main_group_id: 7 }, guest_memberships: [] };

test("test_trip_group_insights_read_the_group_and_show_by_day", async () => {
  window.localStorage.removeItem("sharelo.insights.scope");
  const calls = renderGroup("/g/5/insights", {}, PROFILE);
  expect(await screen.findByTestId("insights-title")).toHaveTextContent("Rome");
  const card = await screen.findByRole("region", { name: "By day" });
  expect(within(card).getByTestId("day-span")).toHaveTextContent("5 days · 3 Nov – 7 Nov · 49.00 / day on average");
  expect(within(card).getAllByTestId("tallest-day").map((r) => r.textContent)).toEqual(["5 Nov120.00", "7 Nov60.00", "3 Nov40.00"]);
  expect(calls.some((c) => c.startsWith("/groups/5/analytics/?by=day"))).toBe(true);
  expect(calls.some((c) => c.startsWith("/home/"))).toBe(false);
  expect(screen.queryByRole("region", { name: "Trips this year" })).toBeNull();
  expect(screen.queryByRole("region", { name: "Subscriptions" })).toBeNull();
});

test("test_home_scope_has_no_by_day_card_and_is_remembered", async () => {
  window.localStorage.removeItem("sharelo.insights.scope");
  renderGroup("/g/5/insights", {}, PROFILE);
  await screen.findByRole("region", { name: "By day" });
  fireEvent.click(screen.getByRole("button", { name: "Home" }));
  expect(await screen.findByRole("region", { name: "Trips this year" })).toBeInTheDocument();
  expect(screen.queryByRole("region", { name: "By day" })).toBeNull();
  expect(window.localStorage.getItem("sharelo.insights.scope")).toBe("home");
});

test("test_guest_sees_the_group_scope_without_a_home_option", async () => {
  renderGroup("/g/5/insights", { link_active: null }, { authenticated: false, profile: null, guest_memberships: [] });
  expect(await screen.findByTestId("insights-title")).toHaveTextContent("Rome");
  expect(screen.queryByRole("group", { name: "Insights scope" })).toBeNull();
  expect(screen.queryByTestId("needs-main")).toBeNull();
});

test("test_profile_without_main_group_is_pointed_to_the_setting", async () => {
  renderGroup("/g/5/insights", { link_active: null }, { authenticated: true, profile: { id: 2, main_group_id: null }, guest_memberships: [] });
  const card = await screen.findByTestId("needs-main");
  expect(card).toHaveTextContent("Choose your main group to see Home Insights");
  expect(within(card).getByRole("link", { name: "Choose" })).toHaveAttribute("href", "/account#main-group");
  expect(await screen.findByTestId("insights-title")).toHaveTextContent("Rome");
});

test("test_group_scope_hides_year_over_year_under_thirteen_months_and_folds_member_split", async () => {
  window.localStorage.removeItem("sharelo.insights.scope");
  const calls = renderGroup("/g/5/insights", {}, PROFILE, (path) => (path.includes("by=member_category") ? empty({ rows: [{ key: "1", label: "Kamran", cents: 100, rows: [{ key: "20", label: "Food and drink", cents: 100 }] }] }) : defaultRoutes(path)));
  const members = await screen.findByRole("region", { name: "Who spent on what" });
  expect(within(members).queryByTestId("member-split")).toBeNull();
  fireEvent.click(within(members).getByRole("button", { name: "Who spent on what" }));
  expect(within(members).getByTestId("member-split")).toHaveTextContent("Kamran1.00Food and drink1.00");
  expect(screen.queryByRole("region", { name: "Year over year" })).toBeNull();
  expect(calls.some((c) => c.includes("by=year"))).toBe(false);
});

test("test_solo_group_scope_says_my_spending", async () => {
  window.localStorage.removeItem("sharelo.insights.scope");
  renderGroup("/g/5/insights", { is_solo: true, link_active: null }, PROFILE);
  expect(await screen.findByText(/This group · my spending · EUR/)).toBeInTheDocument();
});

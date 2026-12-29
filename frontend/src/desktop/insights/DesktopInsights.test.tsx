// Ticket 054: the desktop Insights dashboard. Same API, same period default as the phone.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Outlet, Route, Routes, useLocation } from "react-router-dom";

import type { GroupDetail } from "../../api";
import Insights from "../../pages/Insights";
import { lookAhead } from "../../lib/lookAhead.fixture";
import DesktopInsights from "../screens/DesktopInsights";

const HOME_GROUP = { id: 7, name: "Home", currency: "EUR", is_main: true, link_active: null, is_solo: false, my_member_id: 1, members: [] } as unknown as GroupDetail;
const TRIP_GROUP = { id: 5, name: "Rome", currency: "EUR", is_main: false, link_active: true, is_solo: false, my_member_id: 1, members: [] } as unknown as GroupDetail;
const ME = { authenticated: true, profile: { id: 1, main_group_id: 7 }, guest_memberships: [] };

const empty = (over: object = {}) => ({ currency: "EUR", from: "2026-11-01", to: "2026-11-30", rows: [], total_cents: 0, per_month_cents: null, ...over });
const NOV = empty({
  total_cents: 184230,
  compare: { from: "2026-10-01", to: "2026-10-31", total_cents: 170510 },
  rows: [
    { key: "10", label: "Home", cents: 95000, compare_cents: 95000, diff_cents: 0 },
    { key: "20", label: "Food and drink", cents: 48640, compare_cents: 46100, diff_cents: 2540 },
    { key: "trip:5", label: "Rome", cents: 14000, compare_cents: 0, diff_cents: 14000 },
  ],
  changes: [{ key: "20", label: "Food and drink", cents: 48640, compare_cents: 46100, diff_cents: 2540 }],
});
const LAST_YEAR = { ...NOV, compare: { from: "2025-11-01", to: "2025-11-30", total_cents: 190000 } };
const YEAR_2026 = empty({ from: "2026-01-01", to: "2026-12-31", total_cents: 2066200, per_month_cents: 187836, compare: { from: "2025-01-01", to: "2025-12-31", total_cents: 2288000 }, rows: NOV.rows });
const LIST = (over: object = {}) => ({
  count: 2,
  next: null,
  previous: null,
  month_totals: {},
  results: [
    { id: 1, description: "Esselunga", amount_cents: 6000, currency: "EUR", date: "2026-11-03", category: 21, split_type: "equal", source: "manual", payers: [], splits: [], group_name: "Home" },
    { id: 2, description: "Coop", amount_cents: 3000, currency: "EUR", date: "2026-11-09", category: 21, split_type: "equal", source: "manual", payers: [], splits: [], group_name: "Home" },
  ],
  summary: { count: 2, total_cents: 9000, our_share_cents: 4500 },
  ...over,
});
const TRIP_DAYS = empty({
  from: "2026-07-01",
  to: "2026-07-05",
  rows: ["01", "02", "03", "04", "05"].map((d, i) => ({ key: `2026-07-${d}`, label: `2026-07-${d}`, cents: [4000, 0, 12000, 2500, 6000][i] })),
  total_cents: 24500,
  days: 5,
  per_day_cents: 4900,
  tallest: ["2026-07-03", "2026-07-05", "2026-07-01"],
});
const STATUS_ROW = (over: object) => ({ budget_id: 1, category_id: 21, category_label: "Food and drink › Groceries", level: 2, limit_cents: 40000, spent_cents: 31280, remaining_cents: 8720, over_by_cents: 0, percent_tenths: 782, state: "ok", projected_cents: null, projected_over: false, ...over });

type Router = (path: string) => { status?: number; body: unknown } | unknown;

function routes(path: string): unknown {
  if (path === "/me") return ME;
  if (path === "/groups/") return [{ id: 7, name: "Home", currency: "EUR", is_main: true, link_active: null, is_solo: false }, { id: 5, name: "Rome", currency: "EUR", is_main: false, link_active: true, is_solo: false }];
  if (path.startsWith("/categories/")) return [{ id: 20, name: "Food and drink", children: [{ id: 21, name: "Groceries" }] }];
  if (path.includes("/budgets/status/")) return { month: "2026-11", currency: "EUR", rows: [] };
  if (path.includes("/expenses/")) return path.startsWith("/home/") ? LIST({ currency: "EUR" }) : LIST();
  if (path.includes("by=day")) return path.startsWith("/groups/5/") ? TRIP_DAYS : empty({ from: "2025-01-02", to: "2026-11-20", days: 688, per_day_cents: null, tallest: [] });
  if (path.includes("/look-ahead/")) return lookAhead();
  if (path.includes("by=subscriptions")) return empty();
  if (path.includes("by=top_merchants")) return empty();
  if (path.includes("by=top_expenses")) return empty({ rows: [{ key: "expense:9", label: "Hotel", cents: 30000, date: "2026-07-02", category: "Hotel" }] });
  if (path.includes("by=fixed_flexible")) return empty({ rows: [{ key: "fixed", label: "Fixed", cents: 108440 }, { key: "flexible", label: "Flexible", cents: 75790 }], total_cents: 184230 });
  if (path.includes("by=month")) return empty({ rows: [{ key: "2026-10", label: "2026-10", cents: 170510 }, { key: "2026-11", label: "2026-11", cents: 184230 }] });
  if (path.includes("by=year")) return empty({ rows: [{ key: "2025", label: "2025", cents: 2288000 }, { key: "2026", label: "2026", cents: 2066200 }] });
  if (path.includes("by=trip")) return empty({ rows: [{ key: "trip:5", label: "Rome", cents: 162000, first: "2026-07-01", last: "2026-07-05", days: 5, per_day_cents: 32400 }] });
  if (path.includes("by=member_category")) return empty({ rows: [{ key: "1", label: "Ann", cents: 9000, rows: [{ key: "20", label: "Food and drink", cents: 9000 }] }] });
  if (path.includes("by=category")) return empty({ rows: [{ key: "20", label: "Food and drink", cents: 9000 }], total_cents: 9000 });
  if (path.includes("level=2")) return empty({ rows: [{ key: "21", label: "Groceries", cents: 48640 }], total_cents: 48640 });
  if (path.includes("from=2026-01-01&to=2026-12-31")) return YEAR_2026;
  if (path.includes("compare=last_year")) return LAST_YEAR;
  return NOV;
}

function mockApi(router: Router) {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      const path = url.replace(/^\/api/, "");
      calls.push(path);
      const out = router(path) as { status?: number; body?: unknown };
      if (out && typeof out === "object" && "status" in out && typeof out.status === "number") return new Response(JSON.stringify(out.body ?? {}), { status: out.status });
      return new Response(JSON.stringify(out), { status: 200 });
    }),
  );
  return calls;
}

let location = "";
function Probe() {
  const l = useLocation();
  location = l.pathname + l.search;
  return null;
}

function renderAt(url: string, { desktop = true, group = HOME_GROUP, router = routes as Router } = {}) {
  const calls = mockApi(router);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[url]}>
        <Probe />
        <Routes>
          <Route path={`/g/${group.id}`} element={<Outlet context={group} />}>
            <Route path="insights" element={desktop ? <DesktopInsights /> : <Insights />} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return calls;
}

/** The first `by=category` report (no `by` parameter) of an analytics path: its from and to. */
const firstCategoryRange = (calls: string[], prefix: string) => {
  const call = calls.find((c) => c.startsWith(prefix) && !c.includes("by=") && !c.includes("level="));
  if (!call) return null;
  const p = new URLSearchParams(call.split("?")[1]);
  return `${p.get("from")}..${p.get("to")}`;
};

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 10, 28, 12));
  window.localStorage.clear();
  window.localStorage.setItem("sharelo.insights.scope", "home");
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

// ---- KEY ------------------------------------------------------------------------------------

test("desktop and phone request the same default period", async () => {
  const seen: Record<string, string | null> = {};
  for (const [name, desktop, group, scope, prefix] of [
    ["phone home", false, HOME_GROUP, "home", "/home/analytics/"],
    ["desktop home", true, HOME_GROUP, "home", "/home/analytics/"],
    ["phone past trip", false, TRIP_GROUP, "group", "/groups/5/analytics/"],
    ["desktop past trip", true, TRIP_GROUP, "group", "/groups/5/analytics/"],
  ] as const) {
    window.localStorage.setItem("sharelo.insights.scope", scope);
    const calls = renderAt(`/g/${group.id}/insights`, { desktop, group });
    await waitFor(() => expect(firstCategoryRange(calls, prefix)).not.toBeNull());
    seen[name] = firstCategoryRange(calls, prefix);
    document.body.innerHTML = "";
    vi.unstubAllGlobals();
  }
  expect(seen["phone home"]).toBe("2026-11-01..2026-11-30");
  expect(seen["desktop home"]).toBe(seen["phone home"]);
  // 051: a past trip opens on the month of its last expense, on both layouts.
  expect(seen["phone past trip"]).toBe("2026-07-01..2026-07-31");
  expect(seen["desktop past trip"]).toBe(seen["phone past trip"]);
});

// ---- charts ---------------------------------------------------------------------------------

test("every desktop chart has a show-as-table toggle", async () => {
  renderAt("/g/7/insights?view=month&period=2026-11");
  for (const title of ["Spending over time", "Where it went", "Fixed vs flexible", "Year over year"]) {
    const card = await screen.findByRole("region", { name: title });
    fireEvent.click(within(card).getByRole("button", { name: "Show as table" }));
    expect(within(card).getByRole("table")).toBeInTheDocument();
  }
  const where = screen.getByRole("region", { name: "Where it went" });
  expect(within(where).getAllByRole("row").slice(1).map((r) => r.textContent)).toEqual(["Home950.00", "Food and drink486.40", "Rome140.00"]);
  const time = screen.getByRole("region", { name: "Spending over time" });
  expect(within(time).getAllByRole("row")).toHaveLength(13); // header + 12 months
  expect(within(time).getByRole("row", { name: /November 2026/ })).toHaveTextContent("1,842.30");
});

test("the group chart by day has a show-as-table toggle", async () => {
  window.localStorage.setItem("sharelo.insights.scope", "group");
  renderAt("/g/5/insights", { group: TRIP_GROUP });
  // "Who spent on what" moved to Compare people (063); its charts' tables: insightsPeople.test.tsx.
  const card = await screen.findByRole("region", { name: "By day" });
  fireEvent.click(within(card).getByRole("button", { name: "Show as table" }));
  expect(within(card).getByRole("table")).toBeInTheDocument();
  expect(within(screen.getByRole("region", { name: "By day" })).getAllByRole("row")).toHaveLength(6);
});

test("tooltip shows label and amount on hover and on focus", async () => {
  renderAt("/g/7/insights?view=month&period=2026-11");
  const bar = await screen.findByRole("button", { name: "Food and drink · 486.40 · 26%" });
  fireEvent.mouseEnter(bar);
  expect(screen.getByRole("tooltip")).toHaveTextContent("Food and drink · 486.40 · 26%");
  expect(bar).toHaveAttribute("aria-describedby", screen.getByRole("tooltip").id);
  fireEvent.mouseLeave(bar);
  expect(screen.queryByRole("tooltip")).toBeNull();
  const month = screen.getByRole("button", { name: "October 2026 · 1,705.10" });
  fireEvent.focus(month);
  expect(screen.getByRole("tooltip")).toHaveTextContent("October 2026 · 1,705.10");
});

test("clicking a month column selects that month", async () => {
  renderAt("/g/7/insights?view=month&period=2026-11");
  fireEvent.click(await screen.findByRole("button", { name: "October 2026 · 1,705.10" }));
  await waitFor(() => expect(location).toContain("view=month&period=2026-10"));
  expect(await screen.findByTestId("period")).toHaveTextContent("October 2026");
});

test("clicking a year column selects that year", async () => {
  renderAt("/g/7/insights?view=month&period=2026-11");
  fireEvent.click(await screen.findByRole("button", { name: "2025 · 22,880.00" }));
  await waitFor(() => expect(location).toContain("view=year&period=2025"));
});

test("clicking a day column opens the day panel", async () => {
  window.localStorage.setItem("sharelo.insights.scope", "group");
  const calls = renderAt("/g/5/insights", { group: TRIP_GROUP });
  fireEvent.click(await screen.findByRole("button", { name: "3 Jul 2026 · 120.00" }));
  const panel = await screen.findByTestId("day-panel");
  expect(location).toContain("panel=day%3A2026-07-03");
  expect(within(panel).getByTestId("panel-figure")).toHaveTextContent("120.00");
  await waitFor(() => expect(calls).toContain("/groups/5/expenses/?from=2026-07-03&to=2026-07-03&page=1"));
  expect(await within(panel).findByTestId("panel-footer")).toHaveTextContent("90.00"); // total_cents: every member
});

// ---- KPI strip ------------------------------------------------------------------------------

test("kpi strip takes every figure from the api", async () => {
  renderAt("/g/7/insights?view=month&period=2026-11");
  const strip = await screen.findByTestId("kpi-strip");
  expect(within(strip).getByTestId("kpi-total")).toHaveTextContent("1,842.30");
  expect(within(strip).getByTestId("kpi-total").closest("a")).toHaveAttribute("href", "/g/7/expenses?from=2026-11-01&to=2026-11-30&home=1");
  expect(within(strip).getByTestId("kpi-prev")).toHaveTextContent("+137.20");
  await waitFor(() => expect(within(strip).getByTestId("kpi-last_year")).toHaveTextContent("−57.70"));
  await waitFor(() => expect(within(strip).getByTestId("kpi-average")).toHaveTextContent("1,878.36"));
  expect(within(strip).getByText("vs October")).toBeInTheDocument();
  expect(within(strip).getByText("vs November 2025")).toBeInTheDocument();
  // No budgets: the expected end of the running month takes the last tile (080).
  expect(within(strip).getByTestId("kpi-expected")).toHaveTextContent("~1,828.76");
});

test("month view shows both compare tiles", async () => {
  renderAt("/g/7/insights?view=month&period=2026-11");
  const strip = await screen.findByTestId("kpi-strip");
  await waitFor(() => expect(within(strip).getAllByTestId("kpi-tile").map((t) => t.dataset.kpi)).toEqual(["total", "prev", "last_year", "average", "expected"]));
  expect(within(strip).queryByText("Compare needs a whole month or year")).toBeNull();
});

test("range view shows no compare tiles", async () => {
  renderAt("/g/7/insights?view=range&from=2026-03-01&to=2026-04-15");
  const strip = await screen.findByTestId("kpi-strip");
  expect(within(strip).getAllByText("Compare needs a whole month or year")).toHaveLength(2);
  expect(within(strip).getByText("Averages need a whole year")).toBeInTheDocument();
  expect(within(strip).queryByTestId("kpi-prev")).toBeNull();
});

test("budget tile counts states and never sums limits", async () => {
  const status = { month: "2026-11", currency: "EUR", rows: [STATUS_ROW({}), STATUS_ROW({ budget_id: 2, category_id: 20, level: 1, state: "warning" }), STATUS_ROW({ budget_id: 3, category_id: 30, level: 1, state: "over" })] };
  renderAt("/g/7/insights?view=month&period=2026-11", { router: (p) => (p.includes("/budgets/status/") ? status : routes(p)) });
  const tile = await screen.findByTestId("kpi-budgets");
  expect(tile).toHaveTextContent("3 budgets");
  const card = tile.closest("[data-kpi]") as HTMLElement;
  expect(card).toHaveTextContent("1 over · 1 almost used");
  expect(card.textContent).not.toMatch(/\d+\.\d\d/);
});

// ---- panels ---------------------------------------------------------------------------------

test("category panel footer uses the figure that equals the bar", async () => {
  // Home, trips as one line → the main group's list, our share.
  let calls = renderAt("/g/7/insights?view=month&period=2026-11&panel=category:20::lines");
  let panel = await screen.findByTestId("category-panel");
  expect(await within(panel).findByTestId("panel-footer")).toHaveTextContent("45.00");
  expect(within(panel).getByTestId("panel-footer-label")).toHaveTextContent("Our share of 2 expenses");
  expect(calls).toContain("/groups/7/expenses/?from=2026-11-01&to=2026-11-30&category=20&page=1");
  expect(within(panel).getByRole("link", { name: "Open in Expenses" })).toHaveAttribute("href", "/g/7/expenses?from=2026-11-01&to=2026-11-30&category=20");
  document.body.innerHTML = "";

  // Home, trips spread → home/expenses/, our share.
  calls = renderAt("/g/7/insights?view=month&period=2026-11&panel=category:20::spread");
  panel = await screen.findByTestId("category-panel");
  expect(await within(panel).findByTestId("panel-footer")).toHaveTextContent("45.00");
  expect(calls).toContain("/home/expenses/?from=2026-11-01&to=2026-11-30&category=20&page=1");
  expect(within(panel).getByRole("link", { name: "Open in Expenses" })).toHaveAttribute("href", "/g/7/expenses?from=2026-11-01&to=2026-11-30&category=20&home=1");
  document.body.innerHTML = "";

  // Group scope → the group's list, every member's amount.
  window.localStorage.setItem("sharelo.insights.scope", "group");
  calls = renderAt("/g/5/insights?view=month&period=2026-07&panel=category:20::lines", { group: TRIP_GROUP });
  panel = await screen.findByTestId("category-panel");
  expect(await within(panel).findByTestId("panel-footer")).toHaveTextContent("90.00");
  expect(within(panel).getByTestId("panel-footer-label")).toHaveTextContent("All 2 expenses");
  expect(calls).toContain("/groups/5/expenses/?from=2026-07-01&to=2026-07-31&category=20&page=1");
});

test("a sub-category narrows the panel table", async () => {
  const calls = renderAt("/g/7/insights?view=month&period=2026-11&panel=category:20::lines");
  const panel = await screen.findByTestId("category-panel");
  fireEvent.click(await within(panel).findByRole("button", { name: /^Groceries · 486.40/ }));
  await waitFor(() => expect(calls).toContain("/groups/7/expenses/?from=2026-11-01&to=2026-11-30&category=21&page=1"));
  expect(location).toContain("panel=category%3A20%3A21%3Alines");
});

test("panel state lives in the url", async () => {
  renderAt("/g/7/insights?view=month&period=2026-11");
  fireEvent.click(await screen.findByRole("button", { name: "Food and drink · 486.40 · 26%" }));
  expect(await screen.findByTestId("category-panel")).toBeInTheDocument();
  expect(location).toContain("panel=category%3A20%3A%3Alines");
  fireEvent.keyDown(document, { key: "Escape" });
  await waitFor(() => expect(screen.queryByTestId("side-panel")).toBeNull());
  expect(location).not.toContain("panel=");
});

test("fixed opens the recurring expenses of the period", async () => {
  let calls = renderAt("/g/7/insights?view=month&period=2026-11");
  const card = await screen.findByRole("region", { name: "Fixed vs flexible" });
  expect(within(card).queryByRole("button", { name: /Flexible/ })).toBeNull();
  fireEvent.click(within(card).getByRole("button", { name: "Fixed: 1,084.40, show expenses" }));
  let panel = await screen.findByTestId("fixed-panel");
  expect(within(panel).getByTestId("panel-figure")).toHaveTextContent("1,084.40");
  expect(await within(panel).findByTestId("panel-footer")).toHaveTextContent("45.00");
  expect(calls).toContain("/home/expenses/?from=2026-11-01&to=2026-11-30&source=recurring&page=1");
  document.body.innerHTML = "";

  window.localStorage.setItem("sharelo.insights.scope", "group");
  calls = renderAt("/g/5/insights?view=month&period=2026-07&panel=fixed", { group: TRIP_GROUP });
  panel = await screen.findByTestId("fixed-panel");
  expect(await within(panel).findByTestId("panel-footer")).toHaveTextContent("90.00");
  expect(calls).toContain("/groups/5/expenses/?from=2026-07-01&to=2026-07-31&source=recurring&page=1");
});

test("trip panel lists the trip's expenses with a labelled footer", async () => {
  const calls = renderAt("/g/7/insights?view=month&period=2026-11&panel=trip:5:2026-01-01:2026-12-31");
  let panel = await screen.findByTestId("trip-panel");
  expect(await within(panel).findByTestId("panel-footer-label")).toHaveTextContent("Our share of 2 expenses in EUR");
  expect(within(panel).getByTestId("panel-footer-label")).not.toHaveTextContent("before conversion");
  expect(calls).toContain("/groups/5/expenses/?from=2026-01-01&to=2026-12-31&page=1");
  expect(within(panel).getByRole("link", { name: "Open in Expenses" })).toHaveAttribute("href", "/g/5/expenses?from=2026-01-01&to=2026-12-31");
  document.body.innerHTML = "";

  const usd = (p: string) => (p === "/groups/" ? [{ id: 5, name: "Rome", currency: "USD", is_main: false, link_active: true, is_solo: false }] : routes(p));
  renderAt("/g/7/insights?view=month&period=2026-11&panel=trip:5:2026-01-01:2026-12-31", { router: usd });
  panel = await screen.findByTestId("trip-panel");
  expect(await within(panel).findByTestId("panel-footer-label")).toHaveTextContent("Our share of 2 expenses in USD before conversion; 90.00 EUR in Insights");
});

// ---- the period in the URL ------------------------------------------------------------------

test("range view sends the chosen from and to", async () => {
  const calls = renderAt("/g/7/insights?view=range&from=2026-03-01&to=2026-04-15");
  await waitFor(() => expect(calls).toContain("/home/analytics/?from=2026-03-01&to=2026-04-15&trips=lines"));
  expect(calls.some((c) => c.includes("compare="))).toBe(false);
  expect(screen.getByTestId("period")).toHaveTextContent("1 Mar 2026 – 15 Apr 2026");
  expect(screen.queryByTestId("range-invalid")).toBeNull();
});

test("an invalid range url says so and shows the stated month", async () => {
  let calls = renderAt("/g/7/insights?view=range&from=2026-04-15&to=2026-03-01");
  expect(await screen.findByTestId("range-invalid")).toHaveTextContent("That range is not valid: From is after To — showing April 2026.");
  await waitFor(() => expect(calls).toContain("/home/analytics/?from=2026-04-01&to=2026-04-30&compare=prev&trips=lines"));
  document.body.innerHTML = "";

  calls = renderAt("/g/7/insights?view=range&from=2020-01-01&to=2025-01-01");
  expect(await screen.findByTestId("range-invalid")).toHaveTextContent("a range is at most 5 years — showing January 2020");
  await waitFor(() => expect(calls).toContain("/home/analytics/?from=2020-01-01&to=2020-01-31&compare=prev&trips=lines"));
});

test("phone at a range url shows the range fallback notice and asks for the stated month", async () => {
  const calls = renderAt("/g/7/insights?view=range&from=2026-03-01&to=2026-04-15", { desktop: false });
  expect(await screen.findByTestId("range-fallback")).toHaveTextContent("Date ranges are shown on a wide screen; showing March 2026");
  await waitFor(() => expect(firstCategoryRange(calls, "/home/analytics/")).toBe("2026-03-01..2026-03-31"));
});

test("phone at a month url asks for that month", async () => {
  const calls = renderAt("/g/7/insights?view=month&period=2026-09", { desktop: false });
  await waitFor(() => expect(firstCategoryRange(calls, "/home/analytics/")).toBe("2026-09-01..2026-09-30"));
  expect(screen.queryByTestId("range-fallback")).toBeNull();
});

test("phone at a year url asks for that year", async () => {
  const calls = renderAt("/g/7/insights?view=year&period=2025", { desktop: false });
  await waitFor(() => expect(firstCategoryRange(calls, "/home/analytics/")).toBe("2025-01-01..2025-12-31"));
  expect(screen.queryByTestId("range-fallback")).toBeNull();
});

// ---- states ---------------------------------------------------------------------------------

test("no main group shows the banner and the group scope only", async () => {
  const noMain = (p: string) => (p === "/me" ? { authenticated: true, profile: { id: 1, main_group_id: null }, guest_memberships: [] } : routes(p));
  const calls = renderAt("/g/5/insights", { group: TRIP_GROUP, router: noMain });
  expect(await screen.findByTestId("needs-main")).toHaveTextContent("Choose your main group to see Home Insights");
  expect(screen.queryByRole("group", { name: "Insights scope" })).toBeNull();
  expect(await screen.findByTestId("insights-title")).toHaveTextContent("Rome");
  expect(calls.some((c) => c.startsWith("/home/"))).toBe(false);
});

test("a failed card shows retry and the others still render", async () => {
  renderAt("/g/7/insights?view=month&period=2026-11", { router: (p) => (p.includes("by=fixed_flexible") ? { status: 500, body: {} } : routes(p)) });
  expect(await screen.findByText("Could not load fixed vs flexible.")).toBeInTheDocument();
  expect(screen.getAllByRole("button", { name: "Retry" }).length).toBeGreaterThan(0);
  expect(screen.getByRole("region", { name: "Where it went" })).toBeInTheDocument();
});

test("an empty period keeps the strip and says nothing was spent", async () => {
  renderAt("/g/7/insights?view=month&period=2026-11", { router: (p) => (p.startsWith("/home/analytics/?") && !p.includes("by=") ? empty() : routes(p)) });
  expect(await screen.findByTestId("insights-empty")).toHaveTextContent("Nothing spent in November 2026 yet.");
  expect(screen.getByTestId("kpi-total")).toHaveTextContent("0.00");
  expect(screen.getByRole("button", { name: "Previous month" })).toBeEnabled();
});

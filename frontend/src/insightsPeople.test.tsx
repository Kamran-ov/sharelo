// Ticket 063: the person filter and Compare people, on the phone and the desktop: the same
// requests, the same words, the same links.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Outlet, Route, Routes, useLocation } from "react-router-dom";

import type { GroupDetail } from "./api";
import DesktopInsights from "./desktop/screens/DesktopInsights";
import Insights from "./pages/Insights";
import InsightsCategory from "./pages/InsightsCategory";

const member = (id: number, display_name: string, profile_id: number | null, color_slot: number) => ({ id, display_name, profile_id, color_slot });
const HOME = { id: 7, name: "Life", currency: "EUR", is_main: true, link_active: null, is_solo: false, my_member_id: 1, members: [member(1, "Ann", 71, 1), member(2, "Bea", 72, 2)] } as unknown as GroupDetail;
const TRIP = { id: 5, name: "Rome", currency: "EUR", is_main: false, link_active: true, is_solo: false, my_member_id: 51, members: [member(52, "Bea", 72, 2), member(51, "Annie", 71, 1), member(53, "Tim", 73, 3)] } as unknown as GroupDetail;
const SOLO = { ...HOME, is_solo: true, members: [member(1, "Ann", 71, 1)] } as unknown as GroupDetail;
const ME = { authenticated: true, profile: { id: 71, main_group_id: 7 }, guest_memberships: [] };
const MONTH = "view=month&period=2026-11";

const base = (over: object = {}) => ({ currency: "EUR", from: "2026-11-01", to: "2026-11-30", rows: [], total_cents: 0, projection_cents: null, per_month_cents: null, ...over });
const CATS = base({
  total_cents: 9000,
  compare: { from: "2026-10-01", to: "2026-10-31", total_cents: 8000 },
  rows: [{ key: "20", label: "Food and drink", cents: 9000, compare_cents: 8000, diff_cents: 1000 }],
  changes: [],
});

/** A people report where Bea spent more than Ann on Food and the same on Home. */
function peopleReport(ids: [number, number, ...number[]], over: object = {}) {
  const [a, b, ...rest] = ids;
  const row = (key: string, label: string, x: number, y: number) => ({ key, label, cents: x + y, diff_cents: x - y, people: [{ person: a, cents: x }, { person: b, cents: y }, ...rest.map((person) => ({ person, cents: 0 }))] });
  const figure = (person: number, label: string, color_slot: number, spent: number, personal: number, paid: number) => ({ person, label, color_slot, spent_cents: spent, personal_cents: personal, shared_cents: spent - personal, paid_cents: paid });
  return {
    currency: "EUR",
    from: "2026-11-01",
    to: "2026-11-30",
    total_cents: 40000,
    people: [figure(a, "Ann", 1, 14000, 2000, 40000), figure(b, "Bea", 2, 26000, 0, 0), ...rest.map((id) => figure(id, "Tim", 3, 0, 0, 0))],
    over_time: { unit: "month", rows: [{ key: "2026-11", people: [{ person: a, cents: 14000 }, { person: b, cents: 26000 }] }] },
    categories: [row("20", "Food and drink", 4000, 16000), row("10", "Home", 10000, 10000)],
    pair: { a, b },
    differences: [{ key: "20", label: "Food and drink", a_cents: 4000, b_cents: 16000, diff_cents: -12000 }],
    ...over,
  };
}

const BUDGET = { budget_id: 1, category_id: 21, category_label: "Food and drink › Groceries", level: 2, limit_cents: 40000, spent_cents: 31280, remaining_cents: 8720, over_by_cents: 0, percent_tenths: 782, state: "ok", projected_cents: null, projected_over: false };

function routes(path: string): unknown {
  if (path === "/me") return ME;
  if (path === "/groups/7/") return HOME;
  if (path === "/groups/") return [{ id: 7, name: "Life", is_solo: false }, { id: 5, name: "Rome", is_solo: false }];
  if (path.startsWith("/categories/")) return [{ id: 20, name: "Food and drink", children: [{ id: 21, name: "Groceries" }] }];
  if (path.includes("/budgets/status/")) return { month: "2026-11", currency: "EUR", rows: [BUDGET] };
  if (path.startsWith("/home/analytics/people/")) return peopleReport([71, 72]);
  if (path.startsWith("/groups/5/analytics/people/")) return peopleReport([51, 52, 53]);
  if (path.includes("/analytics/people/")) return peopleReport([1, 2]);
  if (path.includes("by=day")) return base({ from: "2025-01-02", to: "2026-11-20", days: 688, per_day_cents: null, tallest: [] });
  if (path.includes("by=")) return base();
  return CATS;
}

let where = "";
function Probe() {
  const l = useLocation();
  where = decodeURIComponent(l.pathname + l.search);
  return null;
}

function renderAt(url: string, desktop: boolean, group = HOME, router: (path: string) => unknown = routes) {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (u: string) => {
      const path = u.replace(/^\/api/, "");
      calls.push(path);
      return new Response(JSON.stringify(router(path)), { status: 200 });
    }),
  );
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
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

const press = async (groupName: string, name: string) => fireEvent.click(within(await screen.findByRole("group", { name: groupName })).getByRole("button", { name }));
const reports = (calls: string[]) => calls.filter((c) => c.includes("/analytics/"));

beforeEach(() => window.localStorage.clear());
afterEach(() => vi.unstubAllGlobals());

describe.each([
  ["phone", false],
  ["desktop", true],
])("%s", (_name, desktop) => {
  test("test_choosing_a_person_asks_every_card_for_that_person", async () => {
    const calls = renderAt(`/g/7/insights?${MONTH}&scope=home`, desktop);
    await screen.findByText("Food and drink");
    expect(reports(calls).some((c) => c.includes("person="))).toBe(false);
    calls.length = 0;
    await press("Person", "Bea");
    await waitFor(() => expect(where).toContain("person=72"));
    expect(where).toContain("scope=home"); // the id means a profile only together with its scope
    await waitFor(() => expect(reports(calls).length).toBeGreaterThanOrEqual(7));
    expect(reports(calls).filter((c) => !c.includes("person=72"))).toEqual([]);
    expect(await screen.findByText(/Bea’s share · EUR/, { selector: "span.text-xs.text-muted" })).toBeInTheDocument();
  });

  test("test_paid_is_asked_and_named", async () => {
    const calls = renderAt(`/g/7/insights?${MONTH}&scope=group&person=1&measure=paid`, desktop);
    await screen.findByText("Food and drink");
    expect(reports(calls).filter((c) => !c.includes("person=1&measure=paid"))).toEqual([]);
    expect(screen.getAllByText(/paid by Ann/).length).toBeGreaterThan(0);
  });

  test("test_a_person_shows_their_budgets_never_the_groups_and_paid_hides_them", async () => {
    renderAt(`/g/7/insights?${MONTH}&scope=home&person=71`, desktop);
    // 071: the group's budget is not this person's figure, so it is still not shown here.
    expect(await screen.findByTestId("budgets-none")).toHaveTextContent("You have no budgets of your own. Add one in Settings");
    expect(screen.queryByRole("region", { name: "Budgets" })).toBeNull();
    await press("Person", "Bea");
    expect(await screen.findByText("No budgets to show for Bea.")).toBeInTheDocument();
    await press("Person", "Everyone");
    expect(await screen.findByRole("region", { name: "Budgets" })).toBeInTheDocument();
    expect(screen.queryByTestId("budgets-hidden")).toBeNull();
    await press("Spent or paid", "Paid");
    expect(await screen.findByTestId("budgets-hidden")).toHaveTextContent("Budgets count what was spent");
  });

  test("test_an_unknown_person_shows_everyone_and_says_so", async () => {
    const calls = renderAt(`/g/7/insights?${MONTH}&scope=home&person=999`, desktop);
    expect(await screen.findByTestId("unknown-person")).toBeInTheDocument();
    await screen.findByText("Food and drink");
    expect(reports(calls).some((c) => c.includes("person="))).toBe(false);
  });

  test("test_the_url_scope_wins_and_switching_scope_maps_the_person", async () => {
    window.localStorage.setItem("sharelo.insights.scope", "home");
    const calls = renderAt(`/g/5/insights?${MONTH}&scope=group&person=51`, desktop, TRIP);
    await screen.findByText("Food and drink");
    expect(reports(calls).every((c) => c.startsWith("/groups/5/") && c.includes("person=51"))).toBe(true);
    await press("Insights scope", "Home");
    await waitFor(() => expect(where).toContain("person=71"));
    await waitFor(() => expect(calls.some((c) => c.startsWith("/home/analytics/") && c.includes("person=71"))).toBe(true));
    expect(calls.some((c) => c.startsWith("/home/analytics/") && !c.includes("person=71"))).toBe(false);
  });

  test("test_switching_to_home_drops_someone_who_is_not_in_home", async () => {
    renderAt(`/g/5/insights?${MONTH}&scope=group&person=53`, desktop, TRIP);
    await screen.findByText("Food and drink");
    await press("Insights scope", "Home");
    await waitFor(() => expect(where).toContain("scope=home"));
    expect(where).not.toContain("person=");
    expect(screen.queryByTestId("unknown-person")).toBeNull();
  });

  test("test_solo_group_has_no_filter_and_no_tab_and_ignores_the_url", async () => {
    const calls = renderAt(`/g/7/insights?${MONTH}&scope=group&person=1&measure=paid&tab=compare`, desktop, SOLO);
    await screen.findByText("Food and drink");
    expect(screen.queryByTestId("person-filter")).toBeNull();
    expect(screen.queryByRole("group", { name: "Insights view" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Compare people" })).toBeNull();
    expect(reports(calls).some((c) => /person=|measure=|people/.test(c))).toBe(false);
  });

  test("test_compare_tab_shows_each_person_and_links_each_number_to_its_list", async () => {
    renderAt(`/g/7/insights?${MONTH}&scope=home`, desktop);
    await press("Insights view", "Compare people");
    const cards = await screen.findAllByTestId("person-card");
    expect(cards.map((c) => c.dataset.person)).toEqual(["Ann", "Bea"]); // member order, not rank
    expect(cards[0]).toHaveTextContent("140.00");
    expect(cards[0]).toHaveTextContent("35% of the total");
    const to = (name: RegExp) => screen.getByRole("link", { name }).getAttribute("href");
    const list = "/g/7/expenses?from=2026-11-01&to=2026-11-30";
    expect(to(/^Ann spent: 140.00/)).toBe(`${list}&share_of=71&home=1`);
    expect(to(/^Ann personal: 20.00/)).toBe(`${list}&share_of=71&kind=personal&home=1`);
    expect(to(/^Ann paid: 400.00/)).toBe(`${list}&payer=71&home=1`);
    expect(to(/^Bea, Food and drink: 160.00/)).toBe(`${list}&category=20&share_of=72&home=1`);
    expect(to(/^Bea, November 2026: 260.00/)).toBe(`${list}&share_of=72&home=1`);
  });

  test("test_compare_wording_is_neutral_and_equal_amounts_say_so", async () => {
    renderAt(`/g/7/insights?${MONTH}&scope=group&tab=compare`, desktop);
    const rows = await screen.findAllByTestId("people-category");
    expect(rows[0]).toHaveTextContent("Bea 120.00 more than Ann");
    expect(rows[1]).toHaveTextContent("The same for both");
    expect(screen.getAllByTestId("difference-row")).toHaveLength(1);
  });

  test("test_colours_stay_with_the_person_when_the_order_of_amounts_flips", async () => {
    renderAt(`/g/7/insights?${MONTH}&scope=group&tab=compare`, desktop);
    const [food, home] = await screen.findAllByTestId("people-category");
    for (const row of [food, home]) {
      const bars = within(row).getAllByTestId("people-bar");
      expect(bars.map((b) => [b.dataset.person, b.querySelector("[class*=bg-person-]")?.className.match(/bg-person-\d/)?.[0]])).toEqual([
        ["Ann", "bg-person-1"],
        ["Bea", "bg-person-2"],
      ]);
    }
  });

  test("test_pair_picker_only_above_two_people_and_writes_the_pair", async () => {
    const calls = renderAt(`/g/5/insights?${MONTH}&scope=group&tab=compare`, desktop, TRIP);
    const picker = await screen.findByTestId("pair-picker");
    expect(screen.getAllByTestId("person-card")).toHaveLength(3);
    fireEvent.change(within(picker).getByRole("combobox", { name: "Second person" }), { target: { value: "53" } });
    await waitFor(() => expect(calls.some((c) => c.includes("a=51&b=53"))).toBe(true));
  });

  test("test_two_people_have_no_pair_picker", async () => {
    renderAt(`/g/7/insights?${MONTH}&scope=group&tab=compare`, desktop);
    await screen.findAllByTestId("person-card");
    expect(screen.queryByTestId("pair-picker")).toBeNull();
  });

  test("test_personal_only_is_asked_and_kept_in_the_links", async () => {
    const calls = renderAt(`/g/7/insights?${MONTH}&scope=group&tab=compare`, desktop);
    await press("Which spending", "Personal only");
    await waitFor(() => expect(calls.some((c) => c.includes("people/") && c.includes("kind=personal"))).toBe(true));
    const bar = await screen.findByRole("link", { name: /^Bea, Food and drink/ });
    expect(bar.getAttribute("href")).toContain("kind=personal");
  });

  test("test_a_category_opens_its_level_two_and_back", async () => {
    const calls = renderAt(`/g/7/insights?${MONTH}&scope=group&tab=compare`, desktop);
    fireEvent.click(await screen.findByRole("button", { name: "Food and drink: open sub-categories" }));
    await waitFor(() => expect(calls.some((c) => c.includes("people/") && c.includes("category=20"))).toBe(true));
    fireEvent.click(await screen.findByRole("button", { name: "All categories" }));
    expect(await screen.findByRole("region", { name: "By category" })).toBeInTheDocument();
  });

  test("test_compare_charts_have_a_table", async () => {
    renderAt(`/g/7/insights?${MONTH}&scope=group&tab=compare`, desktop);
    for (const title of ["Over time", "By category"]) {
      const card = await screen.findByRole("region", { name: title });
      fireEvent.click(within(card).getByRole("button", { name: "Show as table" }));
      expect(within(card).getByRole("table")).toBeInTheDocument();
    }
  });

  test("test_an_empty_period_says_so", async () => {
    const none = peopleReport([1, 2], { total_cents: 0, categories: [], differences: [], over_time: { unit: "month", rows: [] } });
    renderAt(`/g/7/insights?${MONTH}&scope=group&tab=compare`, desktop, HOME, (p) => (p.includes("/people/") ? none : routes(p)));
    expect(await screen.findByTestId("compare-empty")).toHaveTextContent("Nothing spent in November 2026.");
  });
});

test("test_a_date_range_reaches_compare_people_and_its_links", async () => {
  const calls = renderAt("/g/7/insights?view=range&from=2026-10-10&to=2026-11-20&scope=home&tab=compare", true);
  await screen.findAllByTestId("people-category");
  const asked = calls.filter((c) => c.includes("/people/"));
  expect(asked.length).toBeGreaterThan(0);
  expect(asked.every((c) => c === "/home/analytics/people/?from=2026-10-10&to=2026-11-20")).toBe(true);
  // A month cut by the range links to the part that was counted.
  expect(screen.getByRole("link", { name: /^Bea, November 2026/ }).getAttribute("href")).toContain("from=2026-11-01&to=2026-11-20");
});

test("test_a_drill_down_never_shows_everyone_when_homes_people_fail_to_load", async () => {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (u: string) => {
      const path = u.replace(/^\/api/, "");
      calls.push(path);
      return path === "/groups/7/" ? new Response("{}", { status: 500 }) : new Response(JSON.stringify(routes(path)), { status: 200 });
    }),
  );
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[`/g/5/insights/category/20?${MONTH}&scope=home&person=72`]}>
        <Routes>
          <Route path="/g/5" element={<Outlet context={TRIP} />}>
            <Route path="insights/category/:cat" element={<InsightsCategory />} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  expect(await screen.findByRole("button", { name: "Retry" })).toBeInTheDocument();
  expect(screen.queryByTestId("hero-total")).toBeNull();
});

test("test_phone_and_desktop_ask_for_the_same_comparison", async () => {
  const asked: string[] = [];
  for (const desktop of [false, true]) {
    const calls = renderAt(`/g/7/insights?${MONTH}&scope=home&tab=compare`, desktop);
    await screen.findAllByTestId("people-category");
    asked.push(calls.find((c) => c.includes("people/?from=2026-11-01")) as string);
    document.body.innerHTML = "";
  }
  expect(asked[0]).toBe(asked[1]);
});

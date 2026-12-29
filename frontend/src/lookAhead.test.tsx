// Ticket 080: the Look ahead card, the desktop tile and Next 30 days, on both layouts.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Outlet, Route, Routes } from "react-router-dom";

import DesktopInsights from "./desktop/screens/DesktopInsights";
import DesktopRecurring from "./desktop/screens/DesktopRecurring";
import { resetWidth, setWidth } from "./desktop/testing";
import { makeGroup, mockApi, renderWith, tree, type Routes as ApiRoutes } from "./desktop/testkit";
import { lookAhead, planned, tooLittleData, upcoming } from "./lib/lookAhead.fixture";
import type { LookAhead } from "./lib/lookAhead";
import Insights from "./pages/Insights";
import Recurring from "./pages/Recurring";

const group = makeGroup();
const report = { currency: "EUR", from: "2026-12-01", to: "2026-12-31", rows: [], total_cents: 0, per_month_cents: null, changes: [] };

function routes(data: LookAhead | null, extra: ApiRoutes = {}): ApiRoutes {
  const look = () => (data ? { json: data } : { status: 500, json: {} });
  return {
    "GET /me": () => ({ json: { authenticated: true, profile: { id: 1, main_group_id: 1 }, guest_memberships: [] } }),
    "GET /categories/": () => ({ json: tree }),
    "GET /groups/1/analytics/": () => ({ json: report }),
    "GET /groups/1/analytics/?by=day": () => ({ json: { ...report, from: "2026-01-01", to: "2026-12-10", days: 340, tallest: [] } }),
    "GET /groups/1/analytics/look-ahead/": look,
    "GET /home/analytics/": () => ({ json: report }),
    "GET /home/analytics/look-ahead/": look,
    "GET /groups/1/budgets/status/": () => ({ json: { currency: "EUR", month: "2026-12", year: 2026, rows: [] } }),
    "GET /groups/1/recurring/": () => ({ json: [] }),
    "GET /groups/1/recurring/status/": () => ({ json: { last_run_at: null } }),
    "GET /groups/1/recurring/upcoming/": () => ({ json: upcoming({ rows: upcoming().rows.map((r) => ({ ...r, group_id: 1 })) }) }),
    "GET /groups/1/subscriptions/": () => ({ json: { currency: "EUR", suggestions: [], tracked: [], dismissed: [] } }),
    ...extra,
  };
}

const LAYOUTS = ["phone", "desktop"] as const;
type Layout = (typeof LAYOUTS)[number];

function open(layout: Layout, page: "insights" | "recurring", api: ApiRoutes, query = "?scope=home", outlet: object = group) {
  setWidth(layout === "desktop" ? 1440 : 390);
  const calls = mockApi(api);
  const element = { insights: { phone: <Insights />, desktop: <DesktopInsights /> }, recurring: { phone: <Recurring />, desktop: <DesktopRecurring /> } }[page][layout];
  renderWith(
    <Routes>
      <Route path="/g/1" element={<Outlet context={outlet} />}>
        <Route path={page} element={element} />
      </Route>
    </Routes>,
    `/g/1/${page}${query}`,
  );
  return calls;
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 11, 15, 12));
  window.localStorage.clear();
});
afterEach(() => {
  vi.useRealTimers();
  resetWidth();
  vi.unstubAllGlobals();
});

describe.each(LAYOUTS)("%s", (layout) => {
  test("test_the_card_shows_range_usual_month_parts_and_basis", async () => {
    open(layout, "insights", routes(lookAhead()));
    const card = await screen.findByTestId("look-ahead");
    expect(within(card).getByText("Expected by 31 December")).toBeInTheDocument();
    expect(within(card).getByTestId("expected-end")).toHaveTextContent("1,815.66 – 1,841.86");
    expect(within(card).getByTestId("usual-month")).toHaveTextContent("Usual month: 877.99");
    expect(within(card).getByTestId("part-spent")).toHaveTextContent("1,380.00");
    expect(within(card).getByTestId("part-known")).toHaveTextContent("17.99");
    expect(within(card).getByTestId("part-everyday")).toHaveTextContent("430.77");
    expect(within(card).getByText("Estimated from September to November, for 16 days left")).toBeInTheDocument();
    expect(within(card).getByTestId("left-out")).toHaveTextContent("Sofa 900.00 (14 Nov)");
    // Nothing was spent yet in this answer: the card is there all the same.
    expect(screen.getByText("Nothing spent in December 2026 yet.")).toBeInTheDocument();
  });

  test("test_too_little_data_shows_the_known_part_only", async () => {
    open(layout, "insights", routes(tooLittleData()));
    const card = await screen.findByTestId("look-ahead");
    expect(within(card).getByTestId("expected-end")).toHaveTextContent("at least 1,397.99");
    expect(within(card).getByTestId("no-estimate")).toHaveTextContent("it needs 2 full months");
    expect(within(card).queryByTestId("part-everyday")).toBeNull();
    expect(within(card).queryByTestId("usual-month")).toBeNull();
  });

  test("test_known_payments_link_to_their_rule_and_fold_after_five", async () => {
    const rows = Array.from({ length: 7 }, (_, i) => planned({ key: `rule:${i}:x`, label: `Bill ${i}`, rule_id: i, tracked_id: null, group_id: i === 1 ? 5 : 1, group_name: "Rome" }));
    open(layout, "insights", routes(lookAhead({ known: { total_cents: 12593, rows } })));
    const card = await screen.findByTestId("look-ahead");
    expect(within(card).getAllByTestId("planned-row")).toHaveLength(5);
    expect(within(card).getByRole("link", { name: /Bill 0/ })).toHaveAttribute("href", "/g/1/recurring#rule-0");
    expect(within(card).getByRole("link", { name: /Bill 1/ })).toHaveTextContent("20 December · Rome");
    fireEvent.click(within(card).getByRole("button", { name: "Show all 7" }));
    expect(within(card).getAllByTestId("planned-row")).toHaveLength(7);
  });

  test("test_payments_nobody_answered_are_named_with_a_link", async () => {
    open(layout, "insights", routes(lookAhead({ dated_later_cents: 5000, unanswered: [{ label: "Landlord", group_id: 1, group_name: "Home" }] })));
    const line = await screen.findByTestId("unanswered");
    expect(line).toHaveTextContent("1 payment looks recurring but is not tracked, so not counted here: Landlord");
    expect(within(line).getByRole("link", { name: "Check them" })).toHaveAttribute("href", "/g/1/recurring");
    expect(screen.getByText("of which 50.00 is dated after today")).toBeInTheDocument();
  });

  test("test_only_the_running_month_looks_ahead", async () => {
    const calls = open(layout, "insights", routes(lookAhead()), "?scope=home&view=month&period=2026-11");
    await screen.findByText("Nothing spent in November 2026 yet.");
    expect(screen.queryByTestId("look-ahead")).toBeNull();
    expect(calls.filter((c) => c.path.includes("look-ahead"))).toEqual([]);
  });

  test("test_the_card_follows_the_person_and_paid", async () => {
    const people = { ...group, members: [{ id: 1, display_name: "Ann", profile_id: 1, color_slot: 1 }, { id: 2, display_name: "Bea", profile_id: 2, color_slot: 2 }] };
    const calls = open(layout, "insights", routes(lookAhead()), "?scope=home&person=2&measure=paid", people);
    const card = await screen.findByTestId("look-ahead");
    expect(within(card).getByText("Paid so far")).toBeInTheDocument();
    expect(calls.map((c) => c.path)).toContain("/home/analytics/look-ahead/?person=2&measure=paid");
  });

  test("test_a_trip_without_known_payments_has_no_card", async () => {
    const calls = open(layout, "insights", routes(tooLittleData({ known: { total_cents: 0, rows: [] } })), "?scope=group", { ...group, kind: "trip" });
    await screen.findByText("Nothing spent in December 2026 yet.");
    await waitFor(() => expect(calls.some((c) => c.path === "/groups/1/analytics/look-ahead/")).toBe(true));
    expect(screen.queryByTestId("look-ahead")).toBeNull();
  });

  test("test_a_failed_look_ahead_says_so_and_can_be_retried", async () => {
    let ok = false;
    open(layout, "insights", routes(null, { "GET /home/analytics/look-ahead/": () => (ok ? { json: lookAhead() } : { status: 500, json: {} }) }));
    expect(await screen.findByText("Could not load look ahead.")).toBeInTheDocument();
    ok = true;
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByTestId("expected-end")).toHaveTextContent("1,815.66");
  });

  test("test_next_thirty_days_shows_whole_amounts_and_a_total", async () => {
    const rent = { id: 3, description: "Rent", amount_cents: 100000, payer: 1, split_type: "equal", split_params: {}, category: 12, frequency: "monthly", day_of_month: 1, month: null, start_date: "2026-01-01", next_date: "2027-01-01", end_date: null, paused: false };
    open(layout, "recurring", routes(null, { "GET /groups/1/recurring/": () => ({ json: [rent] }) }), "");
    const card = await screen.findByTestId("next-payments");
    expect(within(card).getByTestId("next-payments-total")).toHaveTextContent("1,017.99");
    expect(within(card).getAllByTestId("planned-row").map((r) => r.textContent)).toEqual(["Netflix20 December17.99", "Rent1 January 20271,000.00"]);
  });

  test("test_next_thirty_days_is_not_there_without_rules_or_tracked_payments", async () => {
    const calls = open(layout, "recurring", routes(null), "");
    await screen.findByText(/No recurring expenses yet/);
    expect(screen.queryByTestId("next-payments")).toBeNull();
    expect(calls.some((c) => c.path.endsWith("/upcoming/"))).toBe(false);
  });
});

test("test_the_desktop_tile_shows_the_middle_and_the_range", async () => {
  open("desktop", "insights", routes(lookAhead()));
  expect(await screen.findByTestId("kpi-expected")).toHaveTextContent("~1,828.76");
  const tile = screen.getByTestId("kpi-expected").closest("[data-kpi]")!;
  expect(tile).toHaveTextContent("Expected by 31 December");
  expect(tile).toHaveTextContent("1,815.66 – 1,841.86");
});

test("test_the_desktop_tile_says_at_least_without_an_estimate", async () => {
  open("desktop", "insights", routes(tooLittleData()));
  expect((await screen.findByTestId("kpi-expected")).closest("[data-kpi]")).toHaveTextContent("1,397.99at least: spent and known payments");
});

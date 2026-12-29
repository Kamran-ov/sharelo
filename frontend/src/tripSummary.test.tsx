// Ticket 082: the card "Trip finished", the summary and Compare trips, on both layouts.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Outlet, Route, Routes, useLocation } from "react-router-dom";

import type { GroupDetail } from "./api";
import { TripCard, TripSettingsCard } from "./components/TripCard";
import DesktopTripCompare from "./desktop/screens/DesktopTripCompare";
import DesktopTripSummary from "./desktop/screens/DesktopTripSummary";
import { resetWidth, setWidth } from "./desktop/testing";
import { makeGroup, mockApi, renderWith, type Routes as ApiRoutes } from "./desktop/testkit";
import type { Trip } from "./lib/trip";
import { nothingSet, trip } from "./lib/trip.fixture";
import { compare, summary } from "./lib/tripSummary.fixture";
import TripCompare from "./pages/TripCompare";
import TripSummary from "./pages/TripSummary";

const TRIP = makeGroup({ name: "Bea and Ann in Rome", is_main: false, kind: "trip", trip_start: "2026-12-10" }, ["Ann", "Bea Rossi", "Carl", "Dan"]);
const PROFILE = { authenticated: true, profile: { id: 1, main_group_id: 2 }, guest_memberships: [] };
const OPEN = { currency: "EUR", members: [], transfers: [{ from_member: 2, to_member: 1, amount_cents: 48883 }] };

const LAYOUTS = ["phone", "desktop"] as const;
type Layout = (typeof LAYOUTS)[number];

function Url() {
  const l = useLocation();
  return <output data-testid="url">{`${l.pathname}${l.search}${(l.state as { addExpense?: boolean } | null)?.addExpense ? " +add" : ""}`}</output>;
}

function open(layout: Layout, path: string, extra: ApiRoutes = {}, group: GroupDetail = TRIP) {
  setWidth(layout === "desktop" ? 1440 : 390);
  mockApi({
    "GET /me": () => ({ json: PROFILE }),
    "GET /groups/1/trip/": () => ({ json: trip() }),
    "GET /groups/1/trip/summary/": () => ({ json: summary() }),
    "GET /groups/1/balances/": () => ({ json: OPEN }),
    "GET /trips/compare/": () => ({ json: compare() }),
    ...extra,
  });
  return renderWith(
    <>
      <Url />
      <Routes>
        <Route path="/g/1" element={<Outlet context={group} />}>
          <Route path="expenses" element={<TripCard group={group} />} />
          <Route path="settings" element={<TripSettingsCard group={group} />} />
          <Route path="trip" element={layout === "desktop" ? <DesktopTripSummary /> : <TripSummary />} />
          <Route path="balances" element={<p>balances page</p>} />
        </Route>
        <Route path="/trips" element={layout === "desktop" ? <DesktopTripCompare /> : <TripCompare />} />
      </Routes>
    </>,
    path,
  );
}

/** Midday of that date on the phone. */
const at = (day: string) => vi.setSystemTime(new Date(`${day}T12:00:00`));

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  at("2026-12-20");
  window.localStorage.clear();
});
afterEach(() => {
  vi.useRealTimers();
  resetWidth();
});

const answer = (json: unknown) => () => ({ json });
const finished = () => screen.findByTestId("trip-finished");

describe("the card", () => {
  test("from the day after the last day, with the three ways on", async () => {
    open("phone", "/g/1/expenses");
    const card = await finished();
    expect(within(card).getByRole("link", { name: "Trip summary" })).toHaveAttribute("href", "/g/1/trip");
    expect(within(card).getByRole("link", { name: "Settle up" })).toHaveAttribute("href", "/g/1/balances");
    expect(card).not.toHaveTextContent("14 days");
    fireEvent.click(within(card).getByRole("button", { name: "Add missing expenses" }));
    expect(screen.getByTestId("url")).toHaveTextContent("/g/1/expenses +add");
  });

  test("on the last day the card of today is still there", async () => {
    at("2026-12-19");
    open("phone", "/g/1/expenses");
    expect(await screen.findByTestId("trip-card")).toBeInTheDocument();
    expect(screen.queryByTestId("trip-finished")).toBeNull();
  });

  test("a settled trip says so instead of offering to settle", async () => {
    open("phone", "/g/1/expenses", { "GET /groups/1/balances/": answer({ ...OPEN, transfers: [] }) });
    expect(await screen.findByTestId("trip-settled")).toHaveTextContent("Everyone is settled");
    expect(screen.queryByRole("link", { name: "Settle up" })).toBeNull();
  });

  test("alone there is nobody to settle with", async () => {
    open("phone", "/g/1/expenses", {}, makeGroup({ kind: "trip", is_main: false }, ["Ann"]));
    const card = await finished();
    expect(within(card).queryByRole("link", { name: "Settle up" })).toBeNull();
    expect(within(card).queryByTestId("trip-settled")).toBeNull();
  });

  test("without a last day it says why, and offers to set one", async () => {
    const quiet: Trip = { ...nothingSet(), finished_from: "2026-12-18" };
    open("phone", "/g/1/expenses", { "GET /groups/1/trip/": answer(quiet) });
    const card = await finished();
    expect(card).toHaveTextContent("The last expense was 14 days ago or more.");
    fireEvent.click(within(card).getByRole("button", { name: "Set the last day" }));
    expect(await screen.findByTestId("trip-form")).toBeInTheDocument();
  });

  test("dismissed it stays away, until a new expense moves the end; the settings keep the way", async () => {
    let from = "2026-12-18";
    const routes = { "GET /groups/1/trip/": () => ({ json: { ...nothingSet(), finished_from: from } }) };
    const first = open("phone", "/g/1/expenses", routes);
    fireEvent.click(within(await finished()).getByRole("button", { name: "Dismiss" }));
    expect(screen.queryByTestId("trip-finished")).toBeNull();
    first.unmount();

    const again = open("phone", "/g/1/expenses", routes);
    await waitFor(() => expect(again.qc.getQueryData(["trip", 1])).toBeDefined());
    expect(screen.queryByTestId("trip-finished")).toBeNull();
    again.unmount();

    const settings = open("phone", "/g/1/settings", routes);
    expect(await screen.findByRole("link", { name: "Trip summary" })).toHaveAttribute("href", "/g/1/trip");
    settings.unmount();

    from = "2026-12-19";
    open("phone", "/g/1/expenses", routes);
    expect(await finished()).toBeInTheDocument();
  });
});

describe.each(LAYOUTS)("%s", (layout) => {
  test("the summary shows the trip, and my own budget only there", async () => {
    open(layout, "/g/1/trip");
    expect(await screen.findByTestId("review-headline")).toHaveTextContent("The trip cost 1,011.00 EUR, 101.10 a day.");
    expect(screen.getByTestId("review-people")).toHaveTextContent("Dan has no share in any expense and is not counted.");
    expect(screen.getByTestId("summary-own-budget")).toHaveTextContent("543.21 planned, 488.84 spent: 54.37 under");
    expect(await screen.findByRole("link", { name: "Settle up" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "See in Insights" })).toHaveAttribute("href", expect.stringContaining(layout === "desktop" ? "from=2026-11-20&to=2026-12-19" : "view=year&period=2026"));
  });

  test("a day too early there are no figures", async () => {
    at("2026-12-19");
    open(layout, "/g/1/trip");
    expect(await screen.findByTestId("summary-not-yet")).toHaveTextContent("The summary comes on 20 Dec 2026.");
    expect(screen.queryByTestId("review-headline")).toBeNull();
    expect(document.body).not.toHaveTextContent("1,011.00");
  });

  test("a trip that may go on asks for its last day", async () => {
    open(layout, "/g/1/trip", { "GET /groups/1/trip/summary/": answer(summary({ finished_from: null, end_date: null })) });
    expect(await screen.findByText("Set the last day to get the summary.")).toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: "Set the last day" }));
    expect(await screen.findByTestId("trip-form")).toBeInTheDocument();
  });

  test("a trip without expenses says so", async () => {
    open(layout, "/g/1/trip", { "GET /groups/1/trip/summary/": answer(summary({ expense_count: 0, total_cents: 0 })) });
    expect(await screen.findByText("Nothing was recorded for this trip.")).toBeInTheDocument();
  });

  test("a failed read offers Retry and is not an empty trip", async () => {
    let fine = false;
    open(layout, "/g/1/trip", { "GET /groups/1/trip/summary/": () => (fine ? { json: summary() } : { status: 500, json: {} }) });
    expect(await screen.findByText("Could not load the trip summary.")).toBeInTheDocument();
    fine = true;
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByTestId("review-headline")).toBeInTheDocument();
  });

  test("sharing starts with everything hidden", async () => {
    vi.stubGlobal("print", vi.fn());
    open(layout, "/g/1/trip");
    await screen.findByTestId("review-headline");
    fireEvent.click(screen.getByRole("button", { name: "Share" }));
    expect(screen.getByRole("button", { name: "Only percentages" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "Hide other names" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("share-title")).toHaveTextContent("Trip summary – … and Ann in Rome");
    fireEvent.click(screen.getByRole("button", { name: "Print or save as PDF" }));
    const html = screen.getByTestId("review-print").outerHTML;
    expect(html).toContain("Person 1");
    expect(html).not.toMatch(/Bea|Rossi|Carl|\d\.\d{2}/);
  });

  test("the table holds finished trips only and names the others", async () => {
    open(layout, "/trips");
    const names = () => (layout === "desktop" ? screen.getAllByRole("row").slice(1).map((r) => r.querySelector("td")?.textContent) : screen.getAllByTestId("trip-row").map((r) => r.dataset.trip));
    expect(await screen.findByTestId("trips-open")).toHaveTextContent("Not finished yet: Bali, Next summer");
    expect(names()).toEqual(["Rome", "Tokyo", "Baku"]);
    expect(document.body).toHaveTextContent("≈ 25.00 EUR");
    if (layout === "desktop") fireEvent.click(screen.getByRole("button", { name: /^Total/ }));
    else {
      fireEvent.change(screen.getByRole("combobox", { name: "Sort by" }), { target: { value: "total" } });
      fireEvent.click(screen.getByRole("button", { name: "Descending" }));
    }
    expect(names()).toEqual(["Tokyo", "Rome", "Baku"]);
    expect(screen.getByTestId("url")).toHaveTextContent("/trips?sort=total");
  });

  test("the table follows the date of the phone", async () => {
    at("2026-12-19");
    open(layout, "/trips");
    expect(await screen.findByTestId("trips-open")).toHaveTextContent("Not finished yet: Rome, Bali, Next summer");
  });

  test("no trips, and a failed read, are two things", async () => {
    const none = open(layout, "/trips", { "GET /trips/compare/": answer({ currency: "EUR", trips: [] }) });
    expect(await screen.findByText("No finished trips yet.")).toBeInTheDocument();
    none.unmount();
    open(layout, "/trips", { "GET /trips/compare/": () => ({ status: 500, json: {} }) });
    expect(await screen.findByRole("button", { name: "Retry" })).toBeInTheDocument();
    expect(screen.queryByText("No finished trips yet.")).toBeNull();
  });
});

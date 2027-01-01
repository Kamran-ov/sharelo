// Ticket 081: the trip card, its form and "Count per day", on both layouts.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Outlet, Route, Routes } from "react-router-dom";

import type { ExpenseRow, GroupDetail } from "./api";
import DesktopExpenses from "./desktop/screens/DesktopExpenses";
import { resetWidth, setWidth } from "./desktop/testing";
import { makeGroup, mockApi, renderWith, row, tree, type Call, type Routes as ApiRoutes } from "./desktop/testkit";
import { buildCreateBody, buildPatchBody, type FormValues } from "./lib/expenseBody";
import { resolveLayers } from "./lib/formLayers";
import type { Trip, TripDay } from "./lib/trip";
import { advanceRow, day, mine, noBudget, nothingSet, tomorrow, trip, view } from "./lib/trip.fixture";
import { copyOfRow, editValues } from "./pages/expenseForm";
import Expenses from "./pages/Expenses";
import Settings from "./pages/Settings";

const TRIP = makeGroup({ is_main: false, link_active: true, kind: "trip", trip_start: "2026-12-10" });
const PROFILE = { authenticated: true, profile: { id: 1, main_group_id: 2 }, guest_memberships: [] };
const GUEST = { authenticated: false, profile: null, guest_memberships: [1] };

function api(answer: Trip | (() => { status?: number; json?: unknown }), extra: ApiRoutes = {}): ApiRoutes {
  return {
    "GET /me": () => ({ json: PROFILE }),
    "GET /categories/": () => ({ json: tree }),
    "GET /groups/": () => ({ json: [] }),
    "GET /groups/1/category-defaults/": () => ({ json: {} }),
    "GET /groups/1/descriptions/": () => ({ json: [] }),
    "GET /groups/1/bank-rows/": () => ({ json: { rows: [], counts: {}, category_splits: {} } }),
    "GET /groups/1/balances/": () => ({ json: { currency: "EUR", members: [], transfers: [] } }),
    "GET /groups/1/expenses/": () => ({ json: { count: 1, page: 1, month_totals: {}, summary: { count: 1, total_cents: 4210, our_share_cents: 0 }, results: [row({ per_day: null })] } }),
    "GET /groups/1/shop-rules/": () => ({ json: [] }),
    "GET /groups/1/merchants/": () => ({ json: [] }),
    "GET /groups/1/recurring/status/": () => ({ json: { last_run_at: null } }),
    "GET /groups/1/trip/": typeof answer === "function" ? answer : () => ({ json: answer }),
    ...extra,
  };
}

const LAYOUTS = ["phone", "desktop"] as const;
type Layout = (typeof LAYOUTS)[number];

function open(layout: Layout, routes: ApiRoutes, group: GroupDetail = TRIP, page: "expenses" | "settings" = "expenses"): Call[] {
  setWidth(layout === "desktop" ? 1440 : 390);
  const calls = mockApi(routes);
  const element = page === "settings" ? <Settings /> : layout === "desktop" ? <DesktopExpenses /> : <Expenses />;
  renderWith(
    <Routes>
      <Route path="/g/1" element={<Outlet context={group} />}>
        <Route path={page} element={element} />
      </Route>
    </Routes>,
    `/g/1/${page}`,
  );
  return calls;
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 11, 14, 12));
  window.localStorage.clear();
});
afterEach(() => {
  vi.useRealTimers();
  resetWidth();
});

const card = () => screen.findByTestId("trip-card");
const only = (over: Partial<TripDay>, extra = {}) => trip({ views: [view({ days: [day(over)], ...extra })] });

describe.each(LAYOUTS)("%s", (layout) => {
  test("the middle of the trip", async () => {
    open(layout, api(trip()));
    const c = await card();
    expect(within(c).getByTestId("trip-headline")).toHaveTextContent("You can still spend 30.00 EUR today");
    expect(within(c).getByTestId("trip-line")).toHaveTextContent("12.00 over the plan");
    expect(within(c).getByTestId("trip-advance")).toHaveTextContent("500.00");
    expect(within(c).getByTestId("trip-daily")).toHaveTextContent("230.00");
  });

  test.each<[string, Trip, string]>([
    ["over for today", only({ state: "over_today", can_spend_cents: null, over_cents: 4367 }), "43.67 EUR over for today"],
    ["over budget", only({ state: "over_budget", can_spend_cents: null, over_cents: 1100 }), "Over budget by 11.00 EUR"],
  ])("%s says how much over, never a negative number", async (_, answer, text) => {
    open(layout, api(answer));
    const c = await card();
    expect(within(c).getByTestId("trip-headline")).toHaveTextContent(text);
    expect(c.textContent).not.toMatch(/[-−]\d/);
  });

  test("no budget: the average, and an offer to set one", async () => {
    open(layout, api(only(noBudget, { budget: null })));
    const c = await card();
    expect(within(c).getByTestId("trip-headline")).toHaveTextContent("53.00 EUR a day so far");
    fireEvent.click(within(c).getByRole("button", { name: "Set a budget" }));
    expect(await screen.findByTestId("trip-form")).toBeInTheDocument();
  });

  test("before the trip", async () => {
    open(layout, api(only({ phase: "before", days_to_go: 12, days_left: null, can_spend_cents: null, average_cents: null, before_cents: 0, today_cents: 0, total_cents: 30000, plan_diff_cents: null, coming_days_cents: 6000 })));
    const c = await card();
    expect(within(c).getByTestId("trip-headline")).toHaveTextContent("12 days to go");
    expect(within(c).getByTestId("trip-total")).toHaveTextContent("300.00");
    expect(within(c).getByText("Already paid")).toBeInTheDocument();
  });

  test("a trip with nothing set, a trip that is over and another kind of group have no card", async () => {
    const calls = open(layout, api(nothingSet()));
    await waitFor(() => expect(calls.some((c) => c.path === "/groups/1/trip/")).toBe(true));
    await screen.findAllByText("Rent");
    expect(screen.queryByTestId("trip-card")).toBeNull();
    document.body.innerHTML = "";
    open(layout, api(only({ phase: "after", days_left: null })));
    await screen.findAllByText("Rent");
    expect(screen.queryByTestId("trip-card")).toBeNull();
    document.body.innerHTML = "";
    const home = open(layout, api(trip()), makeGroup({ kind: "home", trip_start: null }));
    await screen.findAllByText("Rent");
    expect(home.some((c) => c.path.includes("/trip/"))).toBe(false);
  });

  test("a failed load offers Retry", async () => {
    let fine = false;
    open(layout, api(() => (fine ? { json: trip() } : { status: 500, json: {} })));
    const failure = await screen.findByText("Could not load the trip.");
    fine = true;
    fireEvent.click(within(failure.parentElement as HTMLElement).getByRole("button", { name: "Retry" }));
    expect(await card()).toBeInTheDocument();
  });

  test("Count per day is in the form of a trip with a first day, and its choice is sent", async () => {
    const made = row({ id: 77, per_day: false } as Partial<ExpenseRow>);
    const calls = open(layout, api(trip(), { "PATCH /groups/1/expenses/5/": () => ({ json: made }) }));
    fireEvent.click(layout === "desktop" ? await screen.findByRole("row", { name: /^Rent,/ }) : (await screen.findAllByText("Rent"))[0]);
    const field = await screen.findByRole("group", { name: "Count per day" });
    expect(within(field).getByRole("button", { name: "Automatic" })).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(within(field).getByRole("button", { name: "No" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toMatchObject({ per_day: false }));
    // The card is asked again: an expense moved from one part to the other.
    await waitFor(() => expect(calls.filter((c) => c.path === "/groups/1/trip/").length).toBeGreaterThan(1));
  });
});

test("midnight while the page is open, and coming back to the app, take the next row", async () => {
  open("phone", api(trip({ end_date: null, finished_from: null }))); // not over: a finished trip has another card (082)
  expect(await screen.findByTestId("trip-headline")).toHaveTextContent("30.00 EUR today");
  vi.setSystemTime(new Date(2026, 11, 15, 0, 1));
  act(() => void document.dispatchEvent(new Event("visibilitychange")));
  expect(screen.getByTestId("trip-headline")).toHaveTextContent("54.00 EUR today");
  vi.setSystemTime(new Date(2027, 1, 1));
  act(() => void document.dispatchEvent(new Event("visibilitychange")));
  expect(screen.getByTestId("trip-no-row")).toHaveTextContent("They need internet");
});

test("Everyone and Me: other figures, and mine first when I have a budget", async () => {
  const own = mine({ budget: { id: 6, amount_cents: 40000, visible_to_others: false }, days: [day({ can_spend_cents: 700 }), tomorrow()] });
  open("phone", api(trip({ views: [view(), own] })));
  expect(await screen.findByTestId("trip-headline")).toHaveTextContent("7.00 EUR today");
  fireEvent.click(screen.getByRole("button", { name: "Everyone" }));
  expect(screen.getByTestId("trip-headline")).toHaveTextContent("30.00 EUR today");
});

test("what was paid in advance can be checked", async () => {
  const views = [view({ advance: { cents: 80000, count: 25, rows: [advanceRow({ description: "Flight & bags", reason: "by_hand" })] } })];
  open("phone", api(trip({ views })));
  fireEvent.click(await screen.findByRole("button", { name: /Paid in advance/ }));
  const rows = screen.getByTestId("trip-advance-rows");
  expect(rows).toHaveTextContent("20 Nov · chosen by hand");
  expect(rows).toHaveTextContent("The 1 largest of 25.");
  expect(within(rows).getByRole("link")).toHaveAttribute("href", "/g/1/expenses?q=Flight%20%26%20bags");
});

test("a guest sees the card and cannot change it", async () => {
  open("phone", api(only(noBudget, { budget: null }), { "GET /me": () => ({ json: GUEST }) }));
  await card();
  expect(screen.queryByRole("button", { name: "Edit trip" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Set a budget" })).toBeNull();
});

test("the form saves what changed, and a refusal stays in it", async () => {
  let refuse = true;
  const calls = open(
    "phone",
    api(trip(), {
      "PATCH /groups/1/trip/": () => (refuse ? { status: 400, json: { code: "invalid_range", detail: "x" } } : { json: trip() }),
      "POST /groups/1/trip/budgets/": () => ({ status: 201, json: trip() }),
    }),
  );
  fireEvent.click(await screen.findByRole("button", { name: "Edit trip" }));
  const form = within(await screen.findByTestId("trip-form"));
  expect(form.getByLabelText("First day")).toHaveValue("2026-12-10");
  expect(form.getByLabelText("Budget for everyone")).toHaveValue("1000.00");
  expect(form.queryByRole("checkbox")).toBeNull();
  fireEvent.change(form.getByLabelText("Budget for me"), { target: { value: "400" } });
  expect(form.getByRole("checkbox")).not.toBeChecked();
  expect(form.getByText("Nobody else sees that you have one.")).toBeInTheDocument();
  fireEvent.change(form.getByLabelText("Last day"), { target: { value: "2026-12-20" } });
  fireEvent.click(form.getByRole("button", { name: "Save" }));
  expect(await form.findByRole("alert")).toHaveTextContent("The trip ends before it starts.");
  refuse = false;
  await waitFor(() => expect(form.getByRole("button", { name: "Save" })).toBeEnabled());
  fireEvent.click(form.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(screen.queryByTestId("trip-form")).toBeNull());
  expect(calls.find((c) => c.method === "POST")?.body).toEqual({ amount_cents: 40000, person: "me", visible_to_others: false });
});

test("a group of one has one budget, only mine", async () => {
  const alone = makeGroup({ is_main: false, kind: "trip", trip_start: "2026-12-10" }, ["Ann"]);
  open("phone", api(trip({ views: [mine()] }), { "GET /groups/1/analytics/": () => ({ json: { currency: "EUR", total_cents: 0, rows: [] } }) }), alone);
  fireEvent.click(await screen.findByRole("button", { name: "Set a budget" }));
  const form = within(await screen.findByTestId("trip-form"));
  expect(form.queryByLabelText("Budget for everyone")).toBeNull();
  expect(form.getByLabelText("Budget")).toBeInTheDocument();
});

test("the settings form puts a message at its field, also the server's about one budget", async () => {
  const calls = open("phone", api(trip(), { "POST /groups/1/trip/budgets/": () => ({ status: 409, json: { code: "budget_exists", detail: "x", data: { person: "me" } } }) }));
  fireEvent.click(await screen.findByRole("button", { name: "Edit trip" }));
  const form = within(await screen.findByTestId("trip-form"));
  fireEvent.change(form.getByLabelText("Budget for everyone"), { target: { value: "lots" } });
  fireEvent.click(form.getByRole("button", { name: "Save" }));
  expect(within(form.getByTestId("trip-field-group")).getByRole("alert")).toHaveTextContent("Enter an amount like 800");
  expect(calls.filter((c) => c.method !== "GET")).toEqual([]);
  fireEvent.change(form.getByLabelText("Budget for everyone"), { target: { value: "1000" } });
  fireEvent.change(form.getByLabelText("Budget for me"), { target: { value: "400" } });
  fireEvent.click(form.getByRole("button", { name: "Save" }));
  expect(await within(form.getByTestId("trip-field-mine")).findByRole("alert")).toHaveTextContent("Somebody has just set this budget.");
  expect(form.getAllByRole("alert")).toHaveLength(1);
});

test("alone in a group with a budget for everyone (091): it is shown, and can be changed", async () => {
  const alone = makeGroup({ is_main: false, kind: "trip", trip_start: "2026-12-10" }, ["Ann"]);
  const calls = open(
    "phone",
    api(trip(), { "GET /groups/1/analytics/": () => ({ json: { currency: "EUR", total_cents: 0, rows: [] } }), "PATCH /groups/1/trip/budgets/5/": () => ({ json: trip() }) }),
    alone,
  );
  expect(await screen.findByTestId("trip-headline")).toHaveTextContent("You can still spend 30.00 EUR today");
  fireEvent.click(screen.getByRole("button", { name: "Edit trip" }));
  const form = within(await screen.findByTestId("trip-form"));
  fireEvent.change(form.getByLabelText("Budget for everyone"), { target: { value: "900" } });
  fireEvent.click(form.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(screen.queryByTestId("trip-form")).toBeNull());
  expect(calls.filter((c) => c.method !== "GET").map((c) => [c.method, c.body])).toEqual([["PATCH", { amount_cents: 90000 }]]);
});

test("alone with a budget of mine that I share (091): saving the dates keeps it shared", async () => {
  const alone = makeGroup({ is_main: false, kind: "trip", trip_start: "2026-12-10" }, ["Ann"]);
  const own = mine({ budget: { id: 6, amount_cents: 25050, visible_to_others: true } });
  const calls = open("phone", api(trip({ views: [own] }), { "GET /groups/1/analytics/": () => ({ json: { currency: "EUR", total_cents: 0, rows: [] } }), "PATCH /groups/1/trip/": () => ({ json: trip() }) }), alone);
  fireEvent.click(await screen.findByRole("button", { name: "Edit trip" }));
  const form = within(await screen.findByTestId("trip-form"));
  expect(form.queryByLabelText("Budget for everyone")).toBeNull();
  expect(form.getByRole("checkbox")).toBeChecked();
  fireEvent.change(form.getByLabelText("Last day"), { target: { value: "2026-12-20" } });
  fireEvent.click(form.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(screen.queryByTestId("trip-form")).toBeNull());
  expect(calls.filter((c) => c.method !== "GET").map((c) => c.path)).toEqual(["/groups/1/trip/"]);
});

test("the settings of a trip have the dates, those of another group do not", async () => {
  open("phone", api(trip()), TRIP, "settings");
  const settings = await screen.findByTestId("trip-settings");
  expect(settings).toHaveTextContent("10 Dec 2026 to 19 Dec 2026");
  expect(settings).toHaveTextContent("Budget, Everyone: 1,000.00 EUR");
  document.body.innerHTML = "";
  open("phone", api(trip()), makeGroup({ kind: "other", trip_start: null }), "settings");
  await screen.findByText("Members");
  expect(screen.queryByTestId("trip-settings")).toBeNull();
});

// ---- the request body ----

test("the choice is sent only when somebody made one", () => {
  const values = { ...editValues(TRIP, row({ per_day: null })), who: "half" } as FormValues;
  expect(buildCreateBody(values, TRIP, null)).not.toHaveProperty("per_day");
  // A form kept on the device by a version before 081 has no such field.
  const old = { ...values };
  delete old.perDay;
  expect(buildCreateBody(old, TRIP, null)).not.toHaveProperty("per_day");
  expect(buildCreateBody({ ...values, perDay: false }, TRIP, null)).toMatchObject({ per_day: false });

  expect(buildPatchBody({ ...values, notes: "x" } as FormValues, values, TRIP)).not.toHaveProperty("per_day");
  const no = { ...values, perDay: false };
  expect(buildPatchBody(no, no, TRIP)).not.toHaveProperty("per_day");
  expect(buildPatchBody(values, no, TRIP)).toMatchObject({ per_day: null });
});

test("Add again does not copy the choice", () => {
  const copied = copyOfRow(TRIP, row({ per_day: false }), tree);
  expect(copied).not.toHaveProperty("perDay");
  const ctx = { currency: "EUR", memberIds: [1, 2], tree, defaults: {}, lastCategory: null, suggestion: undefined };
  const layers = { hand: {}, line: {}, copied, start: { date: "2026-12-14", payerId: 1 } };
  expect(resolveLayers(layers, ctx).v.perDay).toBeUndefined();
  expect(resolveLayers({ ...layers, hand: { perDay: true } }, ctx).v.perDay).toBe(true);
});

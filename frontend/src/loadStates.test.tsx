// Ticket 038: a failed fetch shows "Could not load …" with Retry, never the empty state, and a
// failed action says so next to its button.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Outlet, Route, Routes } from "react-router-dom";

import type { GroupDetail } from "./api";
import { ROUTER_FUTURE } from "./lib/router";
import AccountSheet from "./pages/AccountSheet";
import BudgetSettings from "./pages/BudgetSettings";
import Groups from "./pages/Groups";
import GuestSignOutSheet from "./pages/GuestSignOutSheet";
import Insights from "./pages/Insights";
import InsightsCategory from "./pages/InsightsCategory";
import Login from "./pages/Login";

const group = { id: 7, name: "Home", currency: "EUR", is_main: true, my_member_id: 1, members: [], share_token: "tok" } as unknown as GroupDetail;

type Reply = { status?: number; json?: unknown };
type Call = { method: string; path: string };

/** First matching `METHOD /path` prefix wins; anything unmatched is a 404. */
function mockApi(routes: [string, (c: Call) => Reply][]) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const call = { method: init?.method ?? "GET", path: url.replace(/^\/api/, "") };
      calls.push(call);
      const hit = routes.find(([k]) => `${call.method} ${call.path}`.startsWith(k));
      const r = hit ? hit[1](call) : { status: 404, json: { code: "not_found", detail: "no route" } };
      const status = r.status ?? 200;
      return new Response(status === 204 ? null : JSON.stringify(r.json ?? {}), { status });
    }),
  );
  return calls;
}

const SERVER_ERROR: Reply = { status: 500, json: { code: "server_error", detail: "boom" } };
const report = (over: object = {}) => ({ currency: "EUR", from: "2026-11-01", to: "2026-11-30", rows: [], total_cents: 0, projection_cents: null, per_month_cents: null, ...over });
const ME = { authenticated: true, profile: { main_group_id: 7 }, guest_memberships: [], google_enabled: false, can_register: true };

function wrap(ui: React.ReactNode, url = "/") {
  document.cookie = "csrftoken=tok";
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter future={ROUTER_FUTURE} initialEntries={[url]}>
        {ui}
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function insightsAt(url: string) {
  return wrap(
    <Routes>
      <Route path="/g/7" element={<Outlet context={group} />}>
        <Route path="insights" element={<Insights />} />
        <Route path="insights/category/:cat" element={<InsightsCategory />} />
      </Route>
    </Routes>,
    url,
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

test("test_insights_category_failure_shows_retry_not_nothing_spent", async () => {
  let fail = true;
  const food = report({ rows: [{ key: "20", label: "Food and drink", cents: 48640, diff_cents: 0 }], total_cents: 48640 });
  mockApi([
    ["GET /me", () => ({ json: ME })],
    ["GET /groups/7/budgets/status/", () => ({ json: { month: "2026-11", currency: "EUR", rows: [] } })],
    ["GET /home/analytics/", (c) => (fail ? SERVER_ERROR : c.path.includes("by=top_expenses") ? { json: report({ rows: [{ key: "e1", label: "Esselunga", cents: 48640, category: "Groceries", date: "2026-11-03" }] }) } : { json: c.path.includes("level=2") ? report({ rows: [{ key: "21", label: "Groceries", cents: 48640 }], total_cents: 48640 }) : food })],
  ]);
  insightsAt("/g/7/insights/category/20");
  expect(await screen.findByText("Could not load this category.")).toBeInTheDocument();
  expect(screen.queryByText(/Nothing spent/)).toBeNull();
  expect(screen.queryByTestId("hero-total")).toBeNull();
  fail = false;
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByTestId("hero-total")).toHaveTextContent("486.40");
  expect(screen.queryByText(/Could not load/)).toBeNull();
});

test("test_insights_category_still_says_nothing_spent_when_it_really_is_zero", async () => {
  mockApi([
    ["GET /me", () => ({ json: ME })],
    ["GET /groups/7/budgets/status/", () => ({ json: { month: "2026-11", currency: "EUR", rows: [] } })],
    ["GET /home/analytics/", () => ({ json: report({ rows: [{ key: "20", label: "Food and drink", cents: 0, diff_cents: 0 }] }) })],
  ]);
  insightsAt("/g/7/insights/category/20");
  expect(await screen.findByText("Nothing spent in November 2026 yet.")).toBeInTheDocument();
  expect(screen.queryByText(/Could not load/)).toBeNull();
});

test("test_insights_trips_card_failure_shows_retry_not_no_trips", async () => {
  let fail = true;
  mockApi([
    ["GET /me", () => ({ json: ME })],
    ["GET /groups/7/budgets/status/", () => ({ json: { month: "2026-11", currency: "EUR", rows: [] } })],
    ["GET /home/analytics/?", (c) => (c.path.includes("by=trip") ? (fail ? SERVER_ERROR : { json: report({ rows: [{ key: "trip:5", label: "Rome", cents: 1000, first: "2026-07-01", last: "2026-07-02", days: 2, per_day_cents: 500 }] }) }) : { json: report({ rows: [{ key: "20", label: "Food", cents: 1000 }], total_cents: 1000 }) })],
  ]);
  insightsAt("/g/7/insights");
  expect(await screen.findByText("Could not load trips.")).toBeInTheDocument();
  expect(screen.queryByText(/No trips in/)).toBeNull();
  fail = false;
  const notice = screen.getByText("Could not load trips.").closest("[role=status]") as HTMLElement;
  fireEvent.click(within(notice).getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Rome")).toBeInTheDocument();
});

test("test_login_failure_to_load_options_shows_retry", async () => {
  let fail = true;
  mockApi([["GET /me", () => (fail ? SERVER_ERROR : { json: { authenticated: false, profile: null, guest_memberships: [], google_enabled: false, can_register: true } })]]);
  wrap(<Login />);
  expect(await screen.findByText("Could not load the sign-in options.")).toBeInTheDocument();
  fail = false;
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(screen.queryByText("Could not load the sign-in options.")).toBeNull());
  // can_register from the server now reaches the form.
  expect(screen.getByRole("button", { name: "Create account" })).toBeInTheDocument();
});

test("test_account_sheet_group_name_failure_shows_retry", async () => {
  let fail = true;
  mockApi([
    ["POST /auth/register", () => ({ status: 201, json: { ...ME, guest_refused: [{ member_id: 3, group_id: 9, code: "profile_already_in_group" }] } })],
    ["GET /groups/9/", () => (fail ? SERVER_ERROR : { json: { id: 9, name: "Rome trip" } })],
    ["GET /me", () => ({ json: ME })],
  ]);
  wrap(<AccountSheet googleEnabled={false} canRegister onClose={() => {}} />);
  fireEvent.change(screen.getByLabelText("Your name"), { target: { value: "Gus" } });
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "g@example.com" } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "correct-horse-battery-9" } });
  fireEvent.click(screen.getAllByRole("button", { name: "Create account" })[0]);
  expect(await screen.findByText("Could not load the group names.")).toBeInTheDocument();
  fail = false;
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText(/You already belong to Rome trip/)).toBeInTheDocument();
});

test("test_guest_sign_out_sheet_group_failure_shows_retry_not_an_empty_list", async () => {
  let fail = true;
  mockApi([
    ["GET /groups/9/", () => ({ json: { id: 9, name: "Rome trip", share_token: "t9" } })],
    ["GET /groups/", () => (fail ? SERVER_ERROR : { json: [{ id: 9, name: "Rome trip" }] })],
  ]);
  wrap(<GuestSignOutSheet onClose={() => {}} />);
  expect(await screen.findByText("Could not load your groups.")).toBeInTheDocument();
  fail = false;
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Rome trip")).toBeInTheDocument();
});

test("test_guest_sign_out_failure_is_shown_and_the_button_comes_back", async () => {
  mockApi([
    ["GET /groups/", () => ({ json: [] })],
    ["POST /auth/logout", () => SERVER_ERROR],
  ]);
  wrap(<GuestSignOutSheet onClose={() => {}} />);
  fireEvent.click(await screen.findByRole("button", { name: "Sign out anyway" }));
  expect(await screen.findByText(/Could not sign out/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Sign out anyway" })).toBeEnabled();
});

test("test_groups_sign_out_failure_is_shown_and_the_button_comes_back", async () => {
  mockApi([
    ["GET /me", () => ({ json: ME })],
    ["GET /groups/", () => ({ json: [] })],
    ["POST /auth/logout", () => SERVER_ERROR],
  ]);
  wrap(<Groups />);
  const button = await screen.findByRole("button", { name: "Sign out" });
  await waitFor(() => expect(screen.queryByText("Loading…")).toBeNull());
  fireEvent.click(button);
  expect(await screen.findByText(/Could not sign out/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Sign out" })).toBeEnabled();
});

test("test_groups_failure_shows_retry", async () => {
  let fail = true;
  mockApi([
    ["GET /me", () => ({ json: ME })],
    ["GET /groups/", () => (fail ? SERVER_ERROR : { json: [{ id: 7, name: "Home", currency: "EUR", is_main: true, is_solo: false, link_active: null }] })],
  ]);
  wrap(<Groups />);
  expect(await screen.findByText("Could not load your groups.")).toBeInTheDocument();
  fail = false;
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Home")).toBeInTheDocument();
});

test("test_budget_delete_failure_is_shown_next_to_the_budget", async () => {
  mockApi([
    ["GET /categories/", () => ({ json: [{ id: 10, name: "Food", children: [{ id: 11, name: "Groceries" }] }] })],
    ["GET /groups/7/budgets/", () => ({ json: [{ id: 3, category: 11, category_label: "Groceries", amount_cents: 40000 }] })],
    ["DELETE /groups/7/budgets/3/", () => ({ status: 409, json: { code: "conflict", detail: "try again" } })],
  ]);
  wrap(<BudgetSettings group={group} />);
  fireEvent.click(await screen.findByRole("button", { name: "Delete" }));
  fireEvent.click(screen.getByRole("button", { name: "Delete it" }));
  const budget = screen.getByTestId("budget");
  expect(await within(budget).findByText("Could not delete: try again")).toBeInTheDocument();
  expect(within(budget).getByRole("button", { name: "Delete it" })).toBeEnabled();
});

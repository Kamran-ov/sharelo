import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Outlet, Route, Routes } from "react-router-dom";

import Recurring from "../../pages/Recurring";
import { EXACT_REASON } from "../../lib/inlineAmount";
import { upcoming } from "../../lib/lookAhead.fixture";
import { resetWidth, setWidth } from "../testing";
import { makeGroup, mockApi, renderWith, tree, type Call, type Routes as ApiRoutes } from "../testkit";
import DesktopRecurring from "./DesktopRecurring";

const group = makeGroup();

const rule = (over: Record<string, unknown> = {}) => ({
  id: 3,
  description: "Rent",
  amount_cents: 95000,
  payer: 1,
  split_type: "equal",
  split_params: {},
  category: 12,
  frequency: "monthly",
  day_of_month: 5,
  month: null,
  start_date: "2026-11-05",
  next_date: "2099-01-05",
  end_date: null,
  paused: false,
  ...over,
});

function routes(rules: unknown[], extra: ApiRoutes = {}): ApiRoutes {
  return {
    "GET /me": () => ({ json: {} }),
    "GET /categories/": () => ({ json: tree }),
    "GET /groups/1/recurring/status/": () => ({ json: { last_run_at: "2026-12-08T06:13:00Z" } }),
    "GET /groups/1/recurring/": () => ({ json: rules }),
    "GET /groups/1/recurring/upcoming/": () => ({ json: upcoming({ total_cents: 0, rows: [] }) }),
    ...extra,
  };
}

function renderScreen(rules: unknown[], extra: ApiRoutes = {}, page = <DesktopRecurring />): Call[] {
  const calls = mockApi(routes(rules, extra));
  renderWith(
    <Routes>
      <Route path="/g/1" element={<Outlet context={group} />}>
        <Route path="recurring" element={page} />
      </Route>
    </Routes>,
    "/g/1/recurring",
  );
  return calls;
}

beforeEach(() => setWidth(1440));
afterEach(() => {
  resetWidth();
  vi.unstubAllGlobals();
});

async function rowOf(name: string) {
  const table = await screen.findByRole("table", { name: "Recurring expenses" });
  return within(table).getByRole("row", { name });
}

test("test_rule_row_shows_cadence_next_date_amount", async () => {
  renderScreen([rule(), rule({ id: 4, description: "Insurance", frequency: "yearly", month: 3, day_of_month: 15, amount_cents: 123456, split_type: "personal", paused: true })]);
  const rent = await rowOf("Rent");
  expect(within(rent).getByTestId("cadence")).toHaveTextContent("monthly on the 5th");
  expect(within(rent).getByTestId("next-date")).toHaveTextContent("2099-01-05");
  expect(within(rent).getByTestId("rule-amount")).toHaveTextContent("950.00");
  expect(rent).toHaveTextContent("Food and drink › Groceries");
  expect(rent).toHaveTextContent("Ann");
  expect(rent).toHaveTextContent("50/50");
  expect(within(rent).getByTestId("rule-status")).toHaveTextContent("Active");

  const insurance = await rowOf("Insurance");
  expect(within(insurance).getByTestId("cadence")).toHaveTextContent("yearly on 15 Mar");
  expect(within(insurance).getByTestId("rule-amount")).toHaveTextContent("1,234.56");
  expect(insurance).toHaveTextContent("personal");
  expect(within(insurance).getByTestId("rule-status")).toHaveTextContent("Paused");
  expect(screen.getByTestId("job-status")).toHaveTextContent("last run: 2026-12-08");
});

test("test_pause_resume_inline", async () => {
  let paused = false;
  const calls = renderScreen([], {
    "GET /groups/1/recurring/": () => ({ json: [rule({ paused })] }),
    "POST /groups/1/recurring/3/pause": () => {
      paused = true;
      return { json: rule({ paused: true }) };
    },
    "POST /groups/1/recurring/3/resume": () => {
      paused = false;
      return { json: rule({ paused: false }) };
    },
  });
  fireEvent.click(await screen.findByRole("button", { name: "Pause Rent" }));
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path === "/groups/1/recurring/3/pause")).toBe(true));
  expect(await screen.findByRole("button", { name: "Resume Rent" })).toBeInTheDocument();
  expect(within(await rowOf("Rent")).getByTestId("rule-status")).toHaveTextContent("Paused");
  expect(screen.queryByTestId("side-panel")).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "Resume Rent" }));
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path === "/groups/1/recurring/3/resume")).toBe(true));
  expect(await screen.findByRole("button", { name: "Pause Rent" })).toBeInTheDocument();
});

test("test_inline_amount_edit_sends_the_rule_body", async () => {
  const calls = renderScreen([rule()], { "PATCH /groups/1/recurring/3/": () => ({ json: rule({ amount_cents: 100000 }) }) });
  const row = await rowOf("Rent");
  fireEvent.doubleClick(within(row).getByRole("button", { name: "Edit Amount of Rent" }));
  const input = await screen.findByLabelText("Amount of Rent");
  fireEvent.change(input, { target: { value: "1000" } });
  fireEvent.keyDown(input, { key: "Enter" });
  await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
  const patch = calls.find((c) => c.method === "PATCH")!;
  expect(patch.path).toBe("/groups/1/recurring/3/");
  // rulePatchBody: only what changed, so the amount edit cannot reschedule or re-split the rule.
  expect(patch.body).toEqual({ amount_cents: 100000 });
});

test("test_inline_amount_on_an_exact_rule_is_refused_in_the_cell", async () => {
  const exact = rule({ split_type: "exact", split_params: { amounts: { "1": 50000, "2": 45000 } } });
  const calls = renderScreen([exact], { "PATCH /groups/1/recurring/3/": () => ({ json: exact }) });
  const row = await rowOf("Rent");
  fireEvent.doubleClick(within(row).getByRole("button", { name: "Edit Amount of Rent" }));
  const input = await screen.findByLabelText("Amount of Rent");
  fireEvent.change(input, { target: { value: "1000" } });
  fireEvent.keyDown(input, { key: "Enter" });
  expect(await screen.findByRole("alert")).toHaveTextContent(EXACT_REASON);
  expect(screen.getByLabelText("Amount of Rent")).toHaveValue("1000");
  expect(calls.some((c) => c.method === "PATCH")).toBe(false);
});

test("test_rule_panel_sends_the_same_body_as_the_phone_sheet", async () => {
  const bodies: Record<string, unknown>[] = [];
  for (const desktop of [false, true]) {
    if (!desktop) resetWidth();
    else setWidth(1440);
    const calls = renderScreen([rule()], { "PATCH /groups/1/recurring/3/": () => ({ json: rule() }) }, desktop ? <DesktopRecurring /> : <Recurring />);
    if (desktop) fireEvent.click(await rowOf("Rent"));
    else fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    const dialog = await screen.findByRole("dialog", { name: "Edit recurring expense" });
    expect(dialog).toHaveAttribute("aria-modal", desktop ? "false" : "true");
    fireEvent.change(within(dialog).getByLabelText(/^Amount/), { target: { value: "1000.50" } });
    fireEvent.change(within(dialog).getByLabelText("Description"), { target: { value: "Rent 2027" } });
    fireEvent.click(within(within(dialog).getByRole("group", { name: "Who it's for" })).getByRole("button", { name: "Custom %" }));
    fireEvent.change(within(dialog).getByLabelText("Payer's percent"), { target: { value: "60" } });
    fireEvent.change(within(dialog).getByLabelText("Day of month"), { target: { value: "10" } });
    fireEvent.change(within(dialog).getByLabelText("End date (optional)"), { target: { value: "2030-12-31" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
    const patch = calls.find((c) => c.method === "PATCH")!;
    expect(patch.path).toBe("/groups/1/recurring/3/");
    bodies.push(patch.body!);
    cleanup();
    vi.unstubAllGlobals();
  }
  expect(bodies[0]).toMatchObject({ amount_cents: 100050, description: "Rent 2027", split_type: "percentage", day_of_month: 10, end_date: "2030-12-31" });
  expect(bodies[1]).toEqual(bodies[0]);
});

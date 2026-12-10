import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Outlet, Route, Routes } from "react-router-dom";

import Balances from "../../pages/Balances";
import { resetWidth, setWidth } from "../testing";
import { makeGroup, mockApi, renderWith, type Call, type Routes as ApiRoutes } from "../testkit";
import DesktopBalances from "./DesktopBalances";

vi.mock("../../lib/summaryImage", () => ({ renderSummaryPng: vi.fn(async () => new Blob(["png"], { type: "image/png" })) }));

const group = makeGroup({ id: 7, name: "Rome trip", is_main: false, my_member_id: 2 } as never, ["Alice", "Bea", "Cleo"]);

const balances = {
  currency: "EUR",
  nets: { "1": 20000, "2": -15000, "3": -5000 },
  transfers: [
    { from_member: 2, to_member: 1, amount_cents: 15000, can_move_to_home: true, to_profile: 1 },
    { from_member: 3, to_member: 1, amount_cents: 5000, can_move_to_home: false, to_profile: null },
  ],
  members: [
    { member_id: 1, paid: 30000, owed_share: 10000, net: 20000 },
    { member_id: 2, paid: 0, owed_share: 15000, net: -15000 },
    { member_id: 3, paid: 5000, owed_share: 10000, net: -5000 },
  ],
};

const settlement = (over: Record<string, unknown> = {}) => ({
  id: 40,
  from_member: 3,
  to_member: 1,
  amount_cents: 2500,
  currency: "EUR",
  date: "2026-11-20",
  notes: "",
  twin: null,
  twin_group_name: null,
  is_home_side: false,
  created_at: "2026-11-20T10:00:00Z",
  ...over,
});

function routes(extra: ApiRoutes = {}): ApiRoutes {
  return {
    "GET /me": () => ({ json: {} }),
    "GET /groups/7/balances/": () => ({ json: balances }),
    "GET /groups/7/settlements/": () => ({ json: [settlement(), settlement({ id: 41, from_member: 2, amount_cents: 10000, twin: 90, twin_group_name: "Home" })] }),
    "POST /groups/7/settlements/": () => ({ status: 201, json: settlement({ id: 50 }) }),
    ...extra,
  };
}

function renderScreen(extra: ApiRoutes = {}, page = <DesktopBalances />): Call[] {
  const calls = mockApi(routes(extra));
  renderWith(
    <Routes>
      <Route path="/g/7" element={<Outlet context={group} />}>
        <Route path="balances" element={page} />
      </Route>
    </Routes>,
    "/g/7/balances",
  );
  return calls;
}

beforeEach(() => setWidth(1440));
afterEach(() => {
  resetWidth();
  vi.unstubAllGlobals();
});

test("test_transfers_table_settle_opens_the_panel", async () => {
  renderScreen();
  const table = await screen.findByRole("table", { name: "Who owes whom" });
  const row = within(table).getByRole("row", { name: "Bea pays Alice" });
  expect(row).toHaveTextContent("150.00");
  expect(row).toHaveTextContent("EUR");
  const perPerson = screen.getByRole("table", { name: "Balances per person" });
  const bea = within(perPerson).getByRole("row", { name: "Bea" });
  expect(bea).toHaveTextContent("150.00");
  expect(within(bea).getByTestId("member-net")).toHaveAttribute("data-tone", "owe");
  expect(within(within(perPerson).getByRole("row", { name: "Alice" })).getByTestId("member-net")).toHaveAttribute("data-tone", "owed");

  fireEvent.click(within(row).getByRole("button", { name: "Settle Bea to Alice" }));
  const panel = await screen.findByRole("dialog", { name: "Settle up" });
  expect(panel).toHaveAttribute("data-testid", "side-panel");
  expect(panel).toHaveAttribute("aria-modal", "false");
  expect(within(panel).getByLabelText("From")).toHaveValue("2");
  expect(within(panel).getByLabelText("To")).toHaveValue("1");
  expect(within(panel).getByLabelText(/^Amount/)).toHaveValue("150.00");
  expect(screen.queryByRole("dialog", { name: "Move to Home" })).toBeNull();
});

test("test_settle_panel_sends_the_same_body_as_the_phone_sheet", async () => {
  const bodies: Record<string, unknown>[] = [];
  for (const desktop of [false, true]) {
    if (desktop) setWidth(1440);
    else resetWidth();
    const calls = renderScreen({}, desktop ? <DesktopBalances /> : <Balances />);
    if (desktop) {
      const table = await screen.findByRole("table", { name: "Who owes whom" });
      fireEvent.click(within(table).getByRole("button", { name: "Settle Bea to Alice" }));
    } else {
      const transfer = (await screen.findAllByTestId("transfer"))[0];
      fireEvent.click(within(transfer).getByRole("button", { name: "Settle" }));
    }
    const sheet = await screen.findByRole("dialog", { name: "Settle up" });
    fireEvent.change(within(sheet).getByLabelText(/^Amount/), { target: { value: "120,50" } });
    fireEvent.change(within(sheet).getByLabelText("Date"), { target: { value: "2026-12-01" } });
    fireEvent.change(within(sheet).getByLabelText("Note"), { target: { value: "cash" } });
    fireEvent.click(within(sheet).getByRole("button", { name: "Settle" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    const post = calls.find((c) => c.method === "POST")!;
    expect(post.path).toBe("/groups/7/settlements/");
    bodies.push(post.body!);
    cleanup();
    vi.unstubAllGlobals();
  }
  expect(bodies[0]).toEqual({ from_member: 2, to_member: 1, amount_cents: 12050, date: "2026-12-01", notes: "cash" });
  expect(bodies[1]).toEqual(bodies[0]);
});

test("test_move_to_home_only_where_allowed", async () => {
  const calls = renderScreen({ "POST /groups/7/move-to-home": () => ({ json: {} }) });
  const table = await screen.findByRole("table", { name: "Who owes whom" });
  const allowed = within(table).getByRole("row", { name: "Bea pays Alice" });
  const refused = within(table).getByRole("row", { name: "Cleo pays Alice" });
  expect(within(refused).queryByRole("button", { name: /Move to Home/ })).toBeNull();
  fireEvent.click(within(allowed).getByRole("button", { name: "Move to Home Bea to Alice" }));
  const panel = await screen.findByRole("dialog", { name: "Move to Home" });
  expect(panel).toHaveTextContent("In Rome trip: Bea pays Alice 150.00 — settles the trip");
  expect(panel).toHaveTextContent("In Home: Bea owes Alice 150.00");
  fireEvent.click(within(panel).getByRole("button", { name: "Move to Home" }));
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path === "/groups/7/move-to-home")).toBe(true));
  const body = calls.find((c) => c.path === "/groups/7/move-to-home")!.body!;
  expect(body).toMatchObject({ to_profile: 1, amount_cents: 15000 });
});

test("test_history_delete_asks_in_a_dialog", async () => {
  const calls = renderScreen({ "DELETE /groups/7/settlements/40/": () => ({ status: 204 }) });
  const history = await screen.findByRole("table", { name: "History" });
  const plain = await within(history).findByRole("row", { name: "2026-11-20 Cleo to Alice" });
  const twinned = within(history).getByRole("row", { name: "2026-11-20 Bea to Alice" });
  expect(within(twinned).getByTestId("move-badge")).toHaveTextContent("Rome trip: moved to Home");
  expect(within(twinned).queryByRole("button", { name: /Delete/ })).toBeNull();

  fireEvent.click(within(plain).getByRole("button", { name: "Delete payment of 2026-11-20" }));
  const dialog = await screen.findByRole("alertdialog", { name: "Delete this payment?" });
  expect(dialog).toHaveAttribute("aria-modal", "true");
  expect(calls.some((c) => c.method === "DELETE")).toBe(false);
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("alertdialog")).toBeNull();
  expect(calls.some((c) => c.method === "DELETE")).toBe(false);

  fireEvent.click(within(plain).getByRole("button", { name: "Delete payment of 2026-11-20" }));
  fireEvent.click(within(await screen.findByRole("alertdialog", { name: "Delete this payment?" })).getByRole("button", { name: "Delete" }));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.path === "/groups/7/settlements/40/")).toBe(true));
  await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
});

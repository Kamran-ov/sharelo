import { QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

import type { ExpenseRow, GroupDetail } from "../api";
import ExpenseSheet, { type SheetSubmit } from "../pages/ExpenseSheet";
import AddExpensePanel from "./AddExpensePanel";
import ExpensePanel from "./ExpensePanel";
import { client, makeGroup, mockApi, renderWith, row, tree, type Routes } from "./testkit";

type UI = "phone" | "panel";

const TWO = makeGroup();
const THREE = makeGroup({}, ["Ann", "Bea", "Cid"]);
const SOLO = makeGroup({ name: "Diary" }, ["Ann"]);

const RATE: Routes = { "GET /groups/1/rate/": () => ({ json: { currency: "USD", date: "2026-11-02", rate: "0.90909091", source: "ecb" } }) };
const NO_RATE: Routes = { "GET /groups/1/rate/": () => ({ status: 404, json: { code: "no_rate", detail: "No rate" } }) };

function show(ui: UI, group: GroupDetail, editing?: ExpenseRow) {
  const onSubmit = vi.fn<(s: SheetSubmit) => void>();
  const props = { group, tree, defaults: {}, editing, onSubmit, onClose: () => {} };
  render(<QueryClientProvider client={client()}>{ui === "phone" ? <ExpenseSheet {...props} /> : <ExpensePanel {...props} />}</QueryClientProvider>);
  return onSubmit;
}

/** Each UI reaches the same inputs through its own controls. */
const drive = {
  amount: (text: string) => fireEvent.change(screen.getByLabelText(/^Amount/), { target: { value: text } }),
  description: (text: string) => fireEvent.change(screen.getByLabelText("Description"), { target: { value: text } }),
  currency: (c: string) => fireEvent.change(screen.getByLabelText("Currency"), { target: { value: c } }),
  split: (ui: UI, label: string) => {
    const name = ui === "phone" ? (["Exact amounts", "Shares", "Equal among some"].includes(label) ? "Split mode" : "Who it's for") : "Split type";
    fireEvent.click(within(screen.getByRole("group", { name })).getByRole("button", { name: label }));
  },
  text: (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } }),
  save: async (ui: UI) => {
    const button = screen.getByRole("button", { name: "Save" });
    await waitFor(() => expect(button).toBeEnabled());
    if (ui === "phone") fireEvent.click(button);
    else fireEvent.keyDown(screen.getByLabelText("Description"), { key: "Enter", ctrlKey: true });
  },
};

interface Case {
  name: string;
  group: GroupDetail;
  routes?: Routes;
  editing?: ExpenseRow;
  fill: (ui: UI) => Promise<void> | void;
}

const CASES: Case[] = [
  { name: "equal", group: THREE, fill: (ui) => (drive.amount("42.10"), drive.description("Pizza"), drive.split(ui, "Equal among everyone")) },
  { name: "equal (two people, 50/50)", group: TWO, fill: (ui) => (drive.amount("42.10"), drive.description("Pizza"), drive.split(ui, "50/50")) },
  { name: "personal", group: TWO, fill: (ui) => (drive.amount("12.00"), drive.description("Book"), drive.split(ui, "Payer only")) },
  { name: "full_for_other", group: TWO, fill: (ui) => (drive.amount("30.00"), drive.description("Gift"), drive.split(ui, "All Bea")) },
  {
    name: "percentage",
    group: TWO,
    fill: (ui) => {
      drive.amount("100.00");
      drive.description("Rent");
      drive.split(ui, "Custom %");
      drive.text("Payer's percent", "70");
    },
  },
  {
    name: "exact",
    group: THREE,
    fill: (ui) => {
      drive.amount("42.10");
      drive.description("Dinner");
      drive.split(ui, "Exact amounts");
      drive.text("Exact Ann", "10.00");
      drive.text("Exact Bea", "20.00");
      drive.text("Exact Cid", "12.10");
    },
  },
  {
    name: "shares",
    group: THREE,
    fill: (ui) => {
      drive.amount("40.00");
      drive.description("Cabin");
      drive.split(ui, "Shares");
      drive.text("Shares Ann", "2");
      drive.text("Shares Bea", "1");
      drive.text("Shares Cid", "1");
    },
  },
  {
    name: "equal among some (2 of 3)",
    group: THREE,
    fill: (ui) => {
      drive.amount("30.00");
      drive.description("Taxi");
      drive.split(ui, "Equal among some");
      // Every member starts ticked; leave out Cid.
      fireEvent.click(screen.getByRole("checkbox", { name: "Cid" }));
    },
  },
  {
    name: "foreign currency at the day's rate",
    group: TWO,
    routes: RATE,
    fill: async () => {
      drive.amount("100");
      drive.description("Tea");
      drive.currency("USD");
      expect(await screen.findByText("≈ 90.91 EUR")).toBeInTheDocument();
    },
  },
  {
    name: "foreign currency with a typed rate",
    group: TWO,
    routes: NO_RATE,
    fill: async () => {
      drive.amount("100");
      drive.description("Tea");
      drive.currency("USD");
      drive.text("Manual rate", await screen.findByLabelText("Manual rate").then(() => "0.95"));
    },
  },
  { name: "solo group", group: SOLO, fill: () => (drive.amount("8.50"), drive.description("Coffee beans")) },
  {
    name: "edit (PATCH)",
    group: TWO,
    editing: row(),
    fill: (ui) => {
      drive.amount("50.00");
      drive.description("Rent December");
      drive.split(ui, "Payer only");
    },
  },
];

afterEach(() => vi.unstubAllGlobals());

// KEY for the no-copy rule (ADR 017): the panel must send byte for byte what the phone sheet sends.
test.each(CASES)("test_panel_sends_the_same_body_as_the_phone_sheet: $name", async (c) => {
  const bodies: Record<UI, unknown> = { phone: null, panel: null };
  for (const ui of ["phone", "panel"] as UI[]) {
    mockApi(c.routes ?? {});
    const onSubmit = show(ui, c.group, c.editing);
    await c.fill(ui);
    await drive.save(ui);
    expect(onSubmit).toHaveBeenCalledTimes(1);
    bodies[ui] = onSubmit.mock.calls[0][0].body;
    cleanup();
    vi.unstubAllGlobals();
  }
  expect(bodies.phone).not.toBeNull();
  expect(bodies.panel).toEqual(bodies.phone);
});

test("test_every_field_visible_at_once", () => {
  mockApi({});
  show("panel", TWO);
  for (const label of [/^Amount/, "Currency", "Description", "Category", "Date", "Who paid"]) expect(screen.getByLabelText(label)).toBeVisible();
  const split = screen.getByRole("group", { name: "Split type" });
  expect(within(split).getAllByRole("button").map((b) => b.textContent)).toEqual(["50/50", "Payer only", "All Bea", "Custom %", "Exact amounts", "Shares", "Equal among some"]);
  expect(screen.queryByText("More")).toBeNull();
});

test("test_ctrl_enter_saves", async () => {
  mockApi({});
  const onSubmit = show("panel", TWO);
  drive.amount("5");
  drive.description("Milk");
  fireEvent.keyDown(screen.getByLabelText("Description"), { key: "Enter", ctrlKey: true });
  expect(onSubmit).toHaveBeenCalledTimes(1);
});

test("test_meta_enter_saves", async () => {
  mockApi({});
  const onSubmit = show("panel", TWO);
  drive.amount("5");
  drive.description("Milk");
  fireEvent.keyDown(screen.getByLabelText(/^Amount/), { key: "Enter", metaKey: true });
  expect(onSubmit).toHaveBeenCalledTimes(1);
});

test("test_plain_enter_in_a_field_does_not_save_an_invalid_form", () => {
  mockApi({});
  const onSubmit = show("panel", TWO);
  drive.description("Milk");
  fireEvent.keyDown(screen.getByLabelText("Description"), { key: "Enter", ctrlKey: true });
  expect(onSubmit).not.toHaveBeenCalled();
});

test("test_solo_group_panel_has_four_fields", () => {
  mockApi({});
  show("panel", SOLO);
  for (const label of [/^Amount/, "Description", "Category", "Date"]) expect(screen.getByLabelText(label)).toBeInTheDocument();
  expect(screen.queryByLabelText("Who paid")).toBeNull();
  expect(screen.queryByRole("group", { name: "Split type" })).toBeNull();
});

const GROUPS = [
  { id: 2, name: "Alps trip", currency: "CHF", is_main: false, link_active: true, is_solo: false },
  { id: 1, name: "Home", currency: "EUR", is_main: true, link_active: null, is_solo: false },
];

function panelRoutes(extra: Routes = {}): Routes {
  return {
    "GET /groups/": () => ({ json: GROUPS }),
    "GET /groups/1/": () => ({ json: TWO }),
    "GET /groups/2/": () => ({ json: makeGroup({ id: 2, name: "Alps trip", currency: "CHF", is_main: false }) }),
    "GET /categories/": () => ({ json: tree }),
    "GET /groups/1/category-defaults/": () => ({ json: {} }),
    "GET /groups/1/descriptions/": () => ({ json: [] }),
    "GET /groups/2/descriptions/": () => ({ json: [] }),
    "GET /groups/2/category-defaults/": () => ({ json: {} }),
    "GET /groups/1/expenses/": () => ({ json: { count: 0, page: 1, month_totals: {}, results: [] } }),
    "GET /groups/2/expenses/": () => ({ json: { count: 0, page: 1, month_totals: {}, results: [] } }),
    ...extra,
  };
}

test("test_outside_a_group_the_panel_asks_which_group", async () => {
  const calls = mockApi(panelRoutes({ "POST /groups/2/expenses/": () => ({ status: 201, json: row({ id: 9 }) }) }));
  const onSaved = vi.fn();
  renderWith(<AddExpensePanel groupId={null} onClose={() => {}} onSaved={onSaved} />);
  const choice = await screen.findByLabelText("Group");
  expect(choice).toHaveValue("1");
  expect(within(choice).getAllByRole("option").map((o) => o.textContent)).toEqual(["Home", "Alps trip"]);
  fireEvent.change(choice, { target: { value: "2" } });
  await waitFor(() => expect(screen.getByLabelText(/^Amount/)).toHaveAccessibleName(/CHF/));
  drive.amount("20");
  drive.description("Ski pass");
  await drive.save("panel");
  await waitFor(() => expect(onSaved).toHaveBeenCalled());
  expect(calls.find((c) => c.method === "POST")?.path).toBe("/groups/2/expenses/");
});

test("test_server_error_shown_above_save_and_panel_stays_open", async () => {
  mockApi(panelRoutes({ "POST /groups/1/expenses/": () => ({ status: 400, json: { code: "invalid_split", detail: "Split does not add up" } }) }));
  const onSaved = vi.fn();
  renderWith(<AddExpensePanel groupId={1} onClose={() => {}} onSaved={onSaved} />);
  drive.amount(await screen.findByLabelText(/^Amount/).then(() => "20"));
  drive.description("Ski pass");
  await drive.save("panel");
  expect(await screen.findByText("Split does not add up")).toBeInTheDocument();
  expect(screen.getByRole("dialog", { name: "Add expense" })).toBeInTheDocument();
  expect(screen.getByLabelText("Description")).toHaveValue("Ski pass");
  expect(onSaved).not.toHaveBeenCalled();
  await act(async () => {});
});

import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Outlet, Route, Routes, useLocation } from "react-router-dom";

import App from "../App";
import Expenses from "../pages/Expenses";
import { resetWidth, setWidth } from "./testing";
import { makeGroup, mockApi, renderWith, row, tree, type Call, type Routes as ApiRoutes } from "./testkit";

const group = makeGroup();

function routes(extra: ApiRoutes = {}): ApiRoutes {
  return {
    "GET /me": () => ({ json: {} }),
    "GET /categories/": () => ({ json: tree }),
    "GET /groups/1/category-defaults/": () => ({ json: {} }),
    "GET /groups/1/expenses/": () => ({ json: { count: 1, page: 1, month_totals: { "2026-10": 4210 }, results: [row()] } }),
    "GET /groups/1/bank-rows/": () => ({ json: { rows: [], counts: {}, category_splits: {} } }),
    "GET /groups/1/balances/": () => ({ json: { currency: "EUR", members: [], transfers: [] } }),
    "PATCH /groups/1/expenses/5/": () => ({ json: row() }),
    "DELETE /groups/1/expenses/5/": () => ({ status: 204 }),
    ...extra,
  };
}

function renderExpenses(width: number): Call[] {
  setWidth(width);
  const calls = mockApi(routes());
  renderWith(
    <Routes>
      <Route path="/g/1" element={<Outlet context={group} />}>
        <Route path="expenses" element={<Expenses />} />
      </Route>
    </Routes>,
    "/g/1/expenses",
  );
  return calls;
}

async function openRow() {
  const button = await screen.findByRole("button", { name: /Rent/ });
  fireEvent.click(button);
  return screen.findByRole("dialog", { name: "Edit expense" });
}

afterEach(() => {
  resetWidth();
  vi.unstubAllGlobals();
});

test("test_row_click_on_desktop_opens_the_edit_panel_not_the_sheet", async () => {
  renderExpenses(1440);
  const dialog = await openRow();
  expect(dialog).toHaveAttribute("aria-modal", "false");
  expect(dialog).toHaveAttribute("data-testid", "side-panel");
  expect(within(dialog).getByRole("group", { name: "Split type" })).toBeInTheDocument();
  expect(screen.queryByText("Advanced")).toBeNull();
});

test("test_row_click_on_phone_opens_the_sheet_not_the_panel", async () => {
  renderExpenses(390);
  const dialog = await openRow();
  expect(dialog).toHaveAttribute("aria-modal", "true");
  expect(screen.queryByTestId("side-panel")).toBeNull();
  expect(screen.getByText("Advanced")).toBeInTheDocument();
});

test("test_edit_panel_sends_the_patch_body_of_the_phone_sheet", async () => {
  const bodies: Record<string, unknown> = {};
  for (const width of [390, 1440]) {
    const calls = renderExpenses(width);
    const dialog = await openRow();
    fireEvent.change(within(dialog).getByLabelText(/^Amount/), { target: { value: "50.00" } });
    fireEvent.change(within(dialog).getByLabelText("Description"), { target: { value: "Rent December" } });
    const presets = within(dialog).getByRole("group", { name: width === 390 ? "Who it's for" : "Split type" });
    fireEvent.click(within(presets).getByRole("button", { name: "Only me" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
    const patch = calls.find((c) => c.method === "PATCH")!;
    expect(patch.path).toBe("/groups/1/expenses/5/");
    bodies[width] = patch.body;
    cleanup();
    resetWidth();
    vi.unstubAllGlobals();
  }
  expect(bodies[1440]).toEqual(bodies[390]);
  expect(bodies[1440]).toMatchObject({ amount_cents: 5000, description: "Rent December" });
});

test("test_edit_panel_delete_asks_in_a_dialog_then_deletes", async () => {
  const calls = renderExpenses(1440);
  await openRow();
  fireEvent.click(screen.getByRole("button", { name: "Delete" }));
  const confirm = screen.getByRole("alertdialog", { name: "Delete this expense?" });
  fireEvent.click(within(confirm).getByRole("button", { name: "Delete for good" }));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.path === "/groups/1/expenses/5/")).toBe(true));
});

test("test_edit_panel_delete_cancel_deletes_nothing", async () => {
  const calls = renderExpenses(1440);
  await openRow();
  fireEvent.click(screen.getByRole("button", { name: "Delete" }));
  fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("alertdialog")).toBeNull();
  expect(screen.getByRole("dialog", { name: "Edit expense" })).toBeInTheDocument();
  expect(calls.some((c) => c.method === "DELETE")).toBe(false);
});

test("test_fab_hidden_on_desktop_shown_on_phone", async () => {
  renderExpenses(390);
  expect(await screen.findByLabelText("Add expense")).toBeInTheDocument();
  cleanup();
  vi.unstubAllGlobals();
  renderExpenses(1440);
  await screen.findByRole("button", { name: /Rent/ });
  expect(screen.queryByLabelText("Add expense")).toBeNull();
});

// 059 — one search box on the desktop Expenses page.

const ME = {
  authenticated: true,
  profile: { id: 1, email: "ann@example.com", display_name: "Ann", main_group_id: 1, email_verified: true },
  guest_memberships: [],
  guest_refused: false,
  google_enabled: false,
  registration_open: true,
  can_register: true,
  email_enabled: false,
  push_public_key: null,
  time_zone: "Europe/Rome",
  version: null,
};

function Where() {
  const l = useLocation();
  return <p data-testid="where">{l.pathname + l.search}</p>;
}

function renderShell(path: string): Call[] {
  setWidth(1440);
  const calls = mockApi(
    routes({
      "GET /me": () => ({ json: ME }),
      "GET /groups/": () => ({ json: [{ id: 1, name: "Home", currency: "EUR", is_main: true, link_active: null, is_solo: false }] }),
      "GET /groups/1/": () => ({ json: group }),
      "GET /groups/1/expenses/": () => ({ json: { count: 1, page: 1, month_totals: {}, results: [row()], summary: { count: 1, total_cents: 4210, our_share_cents: 4210 } } }),
    }),
  );
  renderWith(
    <>
      <App />
      <Where />
    </>,
    path,
  );
  return calls;
}

// KEY (vitest half; the e2e half is e2e/desktop-sidebar-search.spec.ts): the Expenses page at
// desktop width has exactly one search box for expenses, and it is the top bar's.
test("test_expenses_page_has_exactly_one_search_box", async () => {
  renderShell("/g/1/expenses");
  await screen.findByRole("search", { name: "Filters" });
  const sidebar = screen.getByRole("navigation", { name: "Sidebar" });
  const boxes = Array.from(document.querySelectorAll<HTMLInputElement>("input[type=search]")).filter((el) => !sidebar.contains(el));
  expect(boxes).toHaveLength(1);
  // the top bar's: outside the page (main), in the shell's header
  expect(document.querySelector("main")!.contains(boxes[0])).toBe(false);
  expect(boxes[0].closest("header")).not.toBeNull();
  expect(boxes[0]).toHaveAccessibleName("Search");
});

test("test_search_chip_removes_q", async () => {
  renderShell("/g/1/expenses?q=pizza");
  const chips = await screen.findByRole("list", { name: "Other filters" });
  expect(chips).toHaveTextContent("“pizza”");
  expect(screen.getByRole("searchbox", { name: "Search" })).toHaveValue("pizza");
  fireEvent.click(within(chips).getByRole("button", { name: "Remove filter “pizza”" }));
  await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/g/1/expenses"));
  expect(screen.getByRole("searchbox", { name: "Search" })).toHaveValue("");
});

test("test_clear_all_empties_the_top_bar_box", async () => {
  renderShell("/g/1/expenses?q=pizza&category=12");
  const bar = await screen.findByRole("search", { name: "Filters" });
  expect(screen.getByRole("searchbox", { name: "Search" })).toHaveValue("pizza");
  fireEvent.click(within(bar).getByRole("button", { name: "Clear all" }));
  await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/g/1/expenses"));
  expect(screen.getByRole("searchbox", { name: "Search" })).toHaveValue("");
});

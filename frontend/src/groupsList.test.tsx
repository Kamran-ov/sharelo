// Ticket 056: the groups list on the phone and on desktop (overview + sidebar), and the group
// settings card (type + hide). Rendered through App so the layout choice is part of the test.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";

import App from "./App";
import type { GroupListRow } from "./api";
import { resetWidth, setWidth } from "./desktop/testing";
import { makeGroup, mockApi, renderWith, type Call, type Routes } from "./desktop/testkit";

const ME = {
  authenticated: true,
  profile: { id: 1, email: "ann@example.com", display_name: "Ann", main_group_id: 1, email_verified: true, has_password: true, google_linked: false },
  guest_memberships: [],
  guest_refused: false,
  google_enabled: false,
  registration_open: true,
  can_register: true,
  email_enabled: true,
  push_public_key: null,
  time_zone: "Europe/Rome",
  version: null,
};

function row(over: Partial<GroupListRow>): GroupListRow {
  return {
    id: 1,
    name: "G",
    currency: "EUR",
    is_main: false,
    link_active: true,
    is_solo: false,
    kind: "trip",
    pantry_on: false,
    member_count: 2,
    my_net_cents: 0,
    last_activity: "2025-05-01",
    first_date: "2025-05-01",
    last_date: "2025-05-01",
    years: [2025],
    settled: true,
    has_my_personal: false,
    hidden_for_me: false,
    section: "settled",
    ...over,
  };
}

const LIST: GroupListRow[] = [
  row({ id: 1, name: "Casa", is_main: true, link_active: null, kind: "home", settled: false, section: "main", last_activity: "2026-12-01", years: [2026] }),
  row({ id: 2, name: "Rome", settled: false, section: "active", last_activity: "2026-11-02", years: [2026] }),
  row({ id: 3, name: "Lisbon", last_activity: "2025-05-04" }),
  row({ id: 4, name: "Porto", last_activity: "2024-04-01", years: [2024] }),
  row({ id: 5, name: "Oslo", section: "hidden", hidden_for_me: true }),
  row({ id: 6, name: "Old home", kind: "home", section: "active", settled: false, last_activity: "2026-10-01" }),
];

function routes(over: Routes = {}, list: GroupListRow[] = LIST): Routes {
  return {
    "GET /me": () => ({ json: ME }),
    "GET /groups/": () => ({ json: list }),
    "GET /groups/1/": () => ({ json: makeGroup({ kind: "home" } as never) }),
    "GET /groups/3/": () => ({ json: makeGroup({ id: 3, name: "Lisbon", is_main: false, link_active: true, kind: "trip" } as never) }),
    "GET /groups/2/": () => ({ json: makeGroup({ id: 2, name: "Rome", is_main: false, link_active: true, kind: "trip" } as never) }),
    "GET /groups/2/trip/": () => ({ json: { currency: "EUR", start_date: null, end_date: null, views: [] } }),
    "GET /groups/3/trip/": () => ({ json: { currency: "EUR", start_date: null, end_date: null, views: [] } }),
    "GET /groups/3/recurring/status/": () => ({ json: { last_run_at: null } }),
    "GET /groups/2/recurring/status/": () => ({ json: { last_run_at: null } }),
    "GET /groups/3/category-defaults/": () => ({ json: {} }),
    "GET /groups/3/shop-rules/": () => ({ json: [] }),
    "GET /groups/3/merchants/": () => ({ json: [] }),
    "GET /groups/3/bank-formats/": () => ({ json: [] }),
    "GET /groups/2/category-defaults/": () => ({ json: {} }),
    "GET /groups/2/shop-rules/": () => ({ json: [] }),
    "GET /groups/2/merchants/": () => ({ json: [] }),
    "GET /groups/2/bank-formats/": () => ({ json: [] }),
    "GET /categories/": () => ({ json: [] }),
    "GET /notifications": () => ({ json: {} }),
    "POST /groups/5/hide": () => ({ json: { hidden: false } }),
    "POST /groups/3/hide": () => ({ json: { hidden: true } }),
    "PATCH /groups/3/": () => ({ json: makeGroup({ id: 3, kind: "other" } as never) }),
    ...over,
  };
}

function renderApp(path: string, api: Routes, width?: number): Call[] {
  if (width) setWidth(width);
  const calls = mockApi(api);
  renderWith(<App />, path);
  return calls;
}

const names = (scope: HTMLElement) => within(scope).queryAllByTestId("group-row").map((r) => r.getAttribute("data-group"));

afterEach(() => {
  resetWidth();
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

describe("phone /groups", () => {
  test("main group first with the Main · Home tag, then Active; Settled and Hidden collapsed with counts", async () => {
    renderApp("/groups", routes());
    await screen.findByText("Casa");
    const rows = screen.getAllByTestId("group-row");
    expect(rows[0]).toHaveAttribute("data-group", "Casa");
    expect(within(rows[0]).getByTestId("main-tag")).toHaveTextContent("Main · Home");
    // Active by last activity: Rome (Nov) before Old home (Oct)
    expect(names(screen.getByRole("region", { name: "Active" }))).toEqual(["Rome", "Old home"]);
    // a non-main home group keeps a grey Home type tag
    expect(within(screen.getByRole("region", { name: "Active" })).getAllByTestId("kind-tag").map((t) => t.textContent)).toEqual(["Trip", "Home"]);
    const settled = screen.getByTestId("section-settled");
    expect(settled).toHaveTextContent("Settled · 2");
    expect(settled).toHaveAttribute("aria-expanded", "false");
    expect(names(screen.getByRole("region", { name: "Settled" }))).toEqual([]);
    expect(screen.getByTestId("section-hidden")).toHaveTextContent("Hidden · 1");
  });

  test("expanding Settled shows its groups and is remembered on this device", async () => {
    renderApp("/groups", routes());
    fireEvent.click(await screen.findByTestId("section-settled"));
    expect(names(screen.getByRole("region", { name: "Settled" }))).toEqual(["Lisbon", "Porto"]);
    expect(window.localStorage.getItem("sharelo.groups.open.settled")).toBe("1");
  });

  test("the filter sheet combines filters, keeps the main group and clears all", async () => {
    renderApp("/groups", routes());
    fireEvent.click(await screen.findByRole("button", { name: "Filters" }));
    const sheet = screen.getByRole("dialog", { name: "Filter groups" });
    fireEvent.click(within(sheet).getByRole("button", { name: "Settled" }));
    fireEvent.change(within(sheet).getByLabelText("Year"), { target: { value: "2024" } });
    expect(within(sheet).getByRole("button", { name: "Show 2 groups" })).toBeInTheDocument();
    fireEvent.click(within(sheet).getByRole("button", { name: "Show 2 groups" }));
    expect(screen.getAllByTestId("group-row")[0]).toHaveAttribute("data-group", "Casa");
    expect(screen.queryByRole("region", { name: "Active" })).toBeNull();
    expect(screen.getByTestId("section-settled")).toHaveTextContent("Settled · 1");
    expect(screen.getByRole("button", { name: "Filters, 2 on" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Clear all" }));
    expect(screen.getByTestId("section-settled")).toHaveTextContent("Settled · 2");
  });

  test("Hidden: Unhide sends hidden false", async () => {
    const calls = renderApp("/groups", routes());
    fireEvent.click(await screen.findByTestId("section-hidden"));
    fireEvent.click(within(screen.getByRole("region", { name: "Hidden" })).getByRole("button", { name: "Unhide" }));
    await waitFor(() => expect(calls.filter((c) => c.method === "POST" && c.path === "/groups/5/hide").map((c) => c.body)).toEqual([{ hidden: false }]));
  });

  test("a search that matches nothing but the main group says so", async () => {
    renderApp("/groups", routes());
    fireEvent.change(await screen.findByRole("searchbox", { name: "Search groups" }), { target: { value: "zzz" } });
    expect(screen.getByTestId("no-match")).toBeInTheDocument();
    expect(screen.getAllByTestId("group-row").map((r) => r.getAttribute("data-group"))).toEqual(["Casa"]);
  });
});

describe("desktop /groups", () => {
  test("main group first, a filter row, Settled collapsed and Hide on settled rows", async () => {
    const calls = renderApp("/groups", routes(), 1440);
    const main = await screen.findByRole("table", { name: "Main group" });
    expect(within(main).getByTestId("main-tag")).toHaveTextContent("Main · Home");
    expect(screen.getByTestId("group-filter-row")).toBeInTheDocument();
    expect(screen.getByTestId("section-settled")).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("table", { name: "Settled groups" })).toBeNull();
    fireEvent.click(screen.getByTestId("section-settled"));
    const settled = screen.getByRole("table", { name: "Settled groups" });
    fireEvent.click(within(settled).getByRole("button", { name: "Hide Lisbon" }));
    await waitFor(() => expect(calls.filter((c) => c.path === "/groups/3/hide").map((c) => c.body)).toEqual([{ hidden: true }]));
    // the click hid the group, it did not open it: still on the overview
    expect(screen.getByRole("table", { name: "Main group" })).toBeInTheDocument();
  });

  test("the filter row's type + status keep the main group on top", async () => {
    renderApp("/groups", routes(), 1440);
    const row = await screen.findByTestId("group-filter-row");
    fireEvent.change(within(row).getByLabelText("Type"), { target: { value: "trip" } });
    fireEvent.change(within(row).getByLabelText("Status"), { target: { value: "open" } });
    expect(within(screen.getByRole("table", { name: "Main group" })).getByText("Casa")).toBeInTheDocument();
    expect(names(screen.getByRole("table", { name: "Active groups" }))).toEqual(["Rome"]);
    expect(screen.queryByTestId("section-settled")).toBeNull();
  });

  test("sidebar: search, sections, Settled collapsed; the current group is always reachable", async () => {
    renderApp("/g/3/expenses", routes({ "GET /groups/3/expenses/": () => ({ json: { results: [], next: null, count: 0, month_totals: [] } }) }), 1440);
    const sidebar = await screen.findByRole("navigation", { name: "Sidebar" });
    await within(sidebar).findByText("Casa");
    // Lisbon is settled but open, so its section is forced open
    expect(within(sidebar).getByTestId("sidebar-section-settled")).toHaveAttribute("aria-expanded", "true");
    expect(within(sidebar).getByRole("list", { name: "Lisbon sections" })).toBeInTheDocument();
    expect(within(sidebar).getByTestId("sidebar-section-hidden")).toHaveAttribute("aria-expanded", "false");
    fireEvent.change(within(sidebar).getByRole("searchbox", { name: "Search groups in the sidebar" }), { target: { value: "osl" } });
    const shown = within(sidebar).getAllByTestId("sidebar-group").map((li) => li.getAttribute("data-group"));
    expect(shown).toEqual(["Casa", "Oslo"]);
  });
});

describe("group settings: type and hide", () => {
  test("changing the type sends PATCH kind", async () => {
    const calls = renderApp("/g/3/settings", routes());
    const select = await screen.findByRole("combobox", { name: "Group type" });
    fireEvent.change(select, { target: { value: "other" } });
    await waitFor(() => expect(calls.filter((c) => c.method === "PATCH" && c.path === "/groups/3/").map((c) => c.body)).toEqual([{ kind: "other" }]));
  });

  test("hide is offered for a settled group and refused for an open one", async () => {
    let calls = renderApp("/g/3/settings", routes());
    const box = await screen.findByRole("checkbox", { name: "Hide this group from my list" });
    expect(box).toBeEnabled();
    fireEvent.click(box);
    await waitFor(() => expect(calls.filter((c) => c.path === "/groups/3/hide").map((c) => c.body)).toEqual([{ hidden: true }]));
    document.body.innerHTML = "";
    vi.unstubAllGlobals();
    calls = renderApp("/g/2/settings", routes());
    expect(await screen.findByRole("checkbox", { name: "Hide this group from my list" })).toBeDisabled();
    expect(screen.getByText("Only settled groups can be hidden.")).toBeInTheDocument();
  });
});

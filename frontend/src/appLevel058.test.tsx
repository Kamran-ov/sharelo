// Ticket 058: Settings → Categories (add, archive, merge dialog), the app-level Import page and the
// redirects from the old Splitwise URLs, rendered through App on phone and desktop widths.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { useLocation } from "react-router-dom";

import App from "./App";
import type { CategoryNode } from "./api";
import { resetWidth, setWidth } from "./desktop/testing";
import { makeGroup, mockApi, renderWith, type Call, type Routes } from "./desktop/testkit";

const PROFILE = { id: 1, email: "ann@example.com", display_name: "Ann", main_group_id: 1, email_verified: true, has_password: true, google_linked: false };
const ME = {
  authenticated: true,
  profile: PROFILE,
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
const LIST = [
  { id: 1, name: "Home", currency: "EUR", is_main: true, link_active: null, is_solo: false, member_count: 2, my_net_cents: 0, last_activity: "2026-11-30" },
  { id: 2, name: "Rome", currency: "EUR", is_main: false, link_active: true, is_solo: false, member_count: 3, my_net_cents: 0, last_activity: "2026-07-05" },
];
const n = (id: number, name: string, over: Partial<CategoryNode> = {}) => ({ id, name, own: false, archived: false, hidden: false, foreign: false, icon: "", color: "", ...over });
const TREE = [
  { ...n(10, "Food and drink"), children: [n(11, "Dining out"), n(12, "Groceries")] },
  { ...n(30, "Pets", { own: true, icon: "paw", color: "cat-3" }), children: [n(31, "Vet", { own: true }), n(32, "Old", { own: true, archived: true })] },
  { ...n(20, "Uncategorized"), children: [n(21, "General")] },
];
const PREVIEW = { expenses: 3, rules: 0, shop_rules: 0, memories: 0, defaults: 0, budget: null, left_out: [{ group_id: 2, name: "Rome", expenses: 1, shared_with: ["Bob"] }], source_after: "archived" };

function routes(over: Routes = {}): Routes {
  return {
    "GET /me": () => ({ json: ME }),
    "GET /groups/": () => ({ json: LIST }),
    "GET /groups/1/": () => ({ json: makeGroup() }),
    "GET /categories/": () => ({ json: TREE }),
    "POST /categories/": (c) => ({ status: 201, json: { ...n(40, (c.body as { name: string }).name, { own: true }), children: [] } }),
    "PATCH /categories/": () => ({ json: n(31, "Vet", { own: true, archived: true }) }),
    "GET /categories/31/merge/": () => ({ json: PREVIEW }),
    "POST /categories/31/merge/": () => ({ json: { moved_expenses: 3, rules: 0, shop_rules: 0, memories: 0, defaults: 0, budget: null } }),
    "GET /groups/1/recurring/status/": () => ({ json: { last_run_at: null } }),
    ...over,
  };
}

function Where() {
  const l = useLocation();
  return <p data-testid="where">{l.pathname + l.search}</p>;
}

function renderApp(path: string, api: Routes, width: number): Call[] {
  setWidth(width);
  const calls = mockApi(api);
  renderWith(
    <>
      <App />
      <Where />
    </>,
    path,
  );
  return calls;
}

const writes = (calls: Call[], method: string, path: string) => calls.filter((c) => c.method === method && c.path === path);

afterEach(() => {
  resetWidth();
  vi.unstubAllGlobals();
});

describe.each([
  ["phone", 390, "/settings/categories"],
  ["desktop", 1440, "/settings?section=categories"],
])("Settings → Categories on %s", (_, width, url) => {
  it("lists own and default categories, archived ones only under Restore", async () => {
    renderApp(url, routes(), width);
    const list = await screen.findByRole("list", { name: "Categories" });
    expect(within(list).getByTestId("category-row-31")).toHaveTextContent("Vetyours");
    expect(within(list).queryByTestId("category-row-32")).toBeNull();
    expect(screen.getByTestId("categories-archived")).toHaveTextContent("Pets › Old");
    // defaults: Hide, no Edit; own: Edit + Archive
    expect(within(list).getByTestId("category-hide-12")).toBeInTheDocument();
    expect(within(list).queryByTestId("category-edit-12")).toBeNull();
    expect(within(list).getByTestId("category-archive-31")).toBeInTheDocument();
  });

  it("adds a level-2 category under a parent and archives an own one", async () => {
    const calls = renderApp(url, routes(), width);
    fireEvent.click(await screen.findByTestId("category-add-child-30"));
    fireEvent.change(screen.getByTestId("category-name"), { target: { value: "Grooming" } });
    fireEvent.click(screen.getByTestId("category-save"));
    await waitFor(() => expect(writes(calls, "POST", "/categories/")).toHaveLength(1));
    expect(writes(calls, "POST", "/categories/")[0].body).toEqual({ name: "Grooming", parent: 30, icon: "", color: "" });
    fireEvent.click(screen.getByTestId("category-archive-31"));
    await waitFor(() => expect(writes(calls, "PATCH", "/categories/31/")).toHaveLength(1));
    expect(writes(calls, "PATCH", "/categories/31/")[0].body).toEqual({ archived: true });
  });

  it("merge dialog names the count and the left-out shared group before confirm", async () => {
    const calls = renderApp(url, routes(), width);
    fireEvent.click(await screen.findByTestId("category-merge-31"));
    const dialog = await screen.findByRole("alertdialog");
    const target = within(dialog).getByTestId("merge-target");
    // only pickable leaves, never the source itself
    expect(within(target).queryByRole("option", { name: "Pets › Vet" })).toBeNull();
    expect(within(target).queryByRole("option", { name: "Pets › Old" })).toBeNull();
    fireEvent.change(target, { target: { value: "12" } });
    const summary = await within(dialog).findByTestId("merge-summary");
    expect(summary).toHaveTextContent("Move 3 expenses from Pets › Vet to Food and drink › Groceries?");
    expect(summary).toHaveTextContent("Not changed: Rome, 1 expense (shared with Bob). They stay on Pets › Vet, which will be archived.");
    fireEvent.click(within(dialog).getByRole("button", { name: "Move 3" }));
    await waitFor(() => expect(writes(calls, "POST", "/categories/31/merge/")).toHaveLength(1));
    expect(writes(calls, "POST", "/categories/31/merge/")[0].body).toEqual({ into: 12, expected_expenses: 3 });
  });
});

describe.each([
  ["phone", 390],
  ["desktop", 1440],
])("Import on %s", (_, width) => {
  it("old group CSV URL redirects to the Import page with the group chosen", async () => {
    renderApp("/g/1/splitwise-import", routes(), width);
    await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("/import?source=splitwise-csv&group=1"));
    expect(await screen.findByTestId("import-group")).toHaveValue("1");
  });

  it("old API URL redirects to the Import page's Splitwise API choice", async () => {
    renderApp("/import/splitwise", routes(), width);
    await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("/import?source=splitwise-api"));
    expect(screen.getByTestId("import-source-splitwise-api")).toHaveAttribute("aria-pressed", "true");
  });

  it("bank import is reached through a group picker", async () => {
    renderApp("/import?source=bank", routes(), width);
    fireEvent.change(await screen.findByTestId("import-group"), { target: { value: "2" } });
    expect(await screen.findByTestId("import-open-bank")).toHaveAttribute("href", "/g/2/bank-import");
  });

  it("group settings have no Splitwise import and link to the app Settings", async () => {
    renderApp("/g/1/settings", routes(), width);
    expect(await screen.findByTestId("app-settings-link")).toHaveAttribute("href", "/settings");
    expect(screen.queryByTestId("splitwise-import-link")).toBeNull();
    expect(screen.queryByTestId("splitwise-api-import-link")).toBeNull();
  });
});

it("phone groups header menu reaches Settings and Import", async () => {
  renderApp("/groups", routes(), 390);
  fireEvent.click(await screen.findByTestId("groups-menu"));
  expect(screen.getByTestId("menu-settings")).toHaveAttribute("href", "/settings");
  expect(screen.getByTestId("menu-import")).toHaveAttribute("href", "/import");
});

it("an empty groups list offers Import from Splitwise first", async () => {
  renderApp("/groups", routes({ "GET /groups/": () => ({ json: [] }) }), 390);
  expect(await screen.findByTestId("groups-empty-import")).toHaveAttribute("href", "/import");
});

it("desktop /account opens the app Settings at Account", async () => {
  renderApp("/account", routes(), 1440);
  await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("/settings?section=account"));
  expect(await screen.findByTestId("settings-nav-categories")).toBeInTheDocument();
});

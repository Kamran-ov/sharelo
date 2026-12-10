import { fireEvent, screen, within } from "@testing-library/react";

import type { GroupSummary, Me } from "../api";
import Sidebar, { COLLAPSED_KEY, readCollapsed, writeCollapsed } from "./Sidebar";
import { renderWith } from "./testkit";

const groups = [
  { id: 3, name: "Alps trip", currency: "CHF", is_main: false, link_active: true, is_solo: false },
  { id: 2, name: "Diary", currency: "EUR", is_main: false, link_active: true, is_solo: true },
  { id: 1, name: "Zuhause", currency: "EUR", is_main: true, link_active: null, is_solo: false },
] as GroupSummary[];
const me = { authenticated: true, google_enabled: false, can_register: true } as unknown as Me;

function show(currentId: number | null, collapsed = false) {
  return renderWith(<Sidebar groups={groups} currentId={currentId} me={me} collapsed={collapsed} onToggle={() => {}} />, currentId ? `/g/${currentId}/expenses` : "/groups");
}

afterEach(() => {
  window.localStorage.clear();
  vi.restoreAllMocks();
});

test("test_main_group_first_and_solo_marked", () => {
  show(null);
  const items = screen.getAllByTestId("sidebar-group").map((li) => li.getAttribute("data-group"));
  expect(items).toEqual(["Zuhause", "Alps trip", "Diary"]);
  const diary = screen.getAllByTestId("sidebar-group")[2];
  expect(within(diary).getByText("just you")).toBeInTheDocument();
  expect(within(screen.getAllByTestId("sidebar-group")[0]).getByText("Main · Home")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Home" })).toHaveAttribute("href", "/groups");
});

test("test_sections_only_under_the_current_group", () => {
  show(3);
  const sections = screen.getByRole("list", { name: "Alps trip sections" });
  expect(within(sections).getAllByRole("link").map((a) => a.textContent)).toEqual(["Expenses", "Balances", "Recurring", "Insights", "Import"]);
  expect(within(sections).getByRole("link", { name: "Import" })).toHaveAttribute("href", "/g/3/bank-import");
  expect(screen.queryByRole("list", { name: "Zuhause sections" })).toBeNull();
  // 058: the group's settings and the app's Settings are two links.
  expect(screen.getByRole("link", { name: "Group settings" })).toHaveAttribute("href", "/g/3/settings");
  expect(screen.getByRole("link", { name: "Settings" })).toHaveAttribute("href", "/settings");
});

test("test_no_group_open_has_no_sections_and_no_settings", () => {
  show(null);
  expect(screen.queryByRole("list", { name: /sections/ })).toBeNull();
  expect(screen.queryByRole("link", { name: "Group settings" })).toBeNull();
  expect(screen.getByRole("link", { name: "Settings" })).toHaveAttribute("href", "/settings");
});

test("test_import_sits_under_home_above_the_groups", () => {
  show(null);
  const links = screen.getAllByRole("link").map((a) => a.getAttribute("href"));
  expect(links.indexOf("/import")).toBe(links.indexOf("/groups") + 1);
  expect(screen.getByTestId("sidebar-import")).toHaveTextContent("Import");
});

test("test_solo_group_has_no_balances_section", () => {
  show(2);
  const sections = screen.getByRole("list", { name: "Diary sections" });
  expect(within(sections).queryByRole("link", { name: "Balances" })).toBeNull();
  expect(within(sections).getByRole("link", { name: "Expenses" })).toBeInTheDocument();
});

test("test_collapsed_sidebar_keeps_every_link_named", () => {
  show(3, true);
  expect(screen.getByRole("navigation", { name: "Sidebar" })).toHaveAttribute("data-collapsed", "true");
  expect(screen.getByRole("link", { name: "Home" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Balances" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Expand sidebar" })).toHaveAttribute("aria-expanded", "false");
});

test("test_collapse_is_remembered_per_device", () => {
  expect(readCollapsed()).toBe(false);
  writeCollapsed(true);
  expect(window.localStorage.getItem(COLLAPSED_KEY)).toBe("1");
  expect(readCollapsed()).toBe(true);
  writeCollapsed(false);
  expect(readCollapsed()).toBe(false);
});

test("test_sidebar_works_when_storage_throws", () => {
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
    throw new Error("blocked");
  });
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new Error("blocked");
  });
  expect(readCollapsed()).toBe(false);
  expect(() => writeCollapsed(true)).not.toThrow();
  show(1);
  fireEvent.click(screen.getByRole("button", { name: "Collapse sidebar" }));
  expect(screen.getByRole("navigation", { name: "Sidebar" })).toBeInTheDocument();
});

test("test_guest_sees_create_account_which_opens_the_account_sheet", () => {
  const guest = { authenticated: false, google_enabled: false, can_register: true } as unknown as Me;
  renderWith(<Sidebar groups={groups} currentId={3} me={guest} collapsed={false} onToggle={() => {}} />, "/g/3/expenses");
  expect(screen.queryByRole("link", { name: "Account" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Create account" }));
  expect(screen.getByRole("dialog", { name: "Create account" })).toBeInTheDocument();
});

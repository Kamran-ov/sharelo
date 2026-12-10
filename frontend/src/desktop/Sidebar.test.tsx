import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { useLocation } from "react-router-dom";

import type { GroupSummary, Me } from "../api";
import { signOut } from "../lib/push";
import Sidebar, { clampWidth, COLLAPSED_KEY, effectiveWidth, readCollapsed, readWidth, WIDTH_KEY, writeCollapsed, writeWidth } from "./Sidebar";
import { renderWith } from "./testkit";

const groups = [
  { id: 3, name: "Alps trip", currency: "CHF", is_main: false, link_active: true, is_solo: false },
  { id: 2, name: "Diary", currency: "EUR", is_main: false, link_active: true, is_solo: true },
  { id: 1, name: "Zuhause", currency: "EUR", is_main: true, link_active: null, is_solo: false },
] as GroupSummary[];
const me = { authenticated: true, google_enabled: false, can_register: true, profile: { id: 1, display_name: "Ann Example", main_group_id: 1 } } as unknown as Me;
const guest = { authenticated: false, google_enabled: false, can_register: true, profile: null, guest_memberships: [7] } as unknown as Me;

vi.mock("../lib/push", () => ({ signOut: vi.fn(async () => {}) }));

function Where() {
  const l = useLocation();
  return <p data-testid="where">{l.pathname}</p>;
}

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

// 059 — resizable sidebar

test("test_width_is_clamped_to_200_480", () => {
  expect(clampWidth(150)).toBe(200);
  expect(clampWidth(600)).toBe(480);
  expect(clampWidth(321.6)).toBe(322);
  expect(clampWidth(Number.NaN)).toBeNull();
  expect(clampWidth(Number.POSITIVE_INFINITY)).toBeNull();
});

test("test_width_is_remembered_and_unreadable_storage_means_default", () => {
  expect(readWidth()).toBeNull();
  writeWidth(400);
  expect(window.localStorage.getItem(WIDTH_KEY)).toBe("400");
  expect(readWidth()).toBe(400);
  window.localStorage.setItem(WIDTH_KEY, "9999");
  expect(readWidth()).toBe(480);
  window.localStorage.setItem(WIDTH_KEY, "wide");
  expect(readWidth()).toBeNull();
  writeWidth(null);
  expect(window.localStorage.getItem(WIDTH_KEY)).toBeNull();
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
    throw new Error("blocked");
  });
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new Error("blocked");
  });
  expect(readWidth()).toBeNull();
  expect(() => writeWidth(300)).not.toThrow();
});

test("test_effective_width_caps_a_narrow_window", () => {
  expect(effectiveWidth(480, 1024)).toBe(264);
  expect(effectiveWidth(null, 1024)).toBe(248);
  expect(effectiveWidth(300, 900)).toBe(200);
  expect(effectiveWidth(480, 1440)).toBe(480);
});

test("test_collapsed_sidebar_ignores_the_remembered_width", () => {
  renderWith(<Sidebar groups={groups} currentId={null} me={me} collapsed onToggle={() => {}} width={400} onResize={() => {}} />, "/groups");
  expect(screen.queryByRole("separator", { name: "Resize sidebar" })).toBeNull();
  expect(screen.getByRole("navigation", { name: "Sidebar" })).toHaveClass("w-(--sidebar-width-collapsed)");
});

test("test_long_group_name_has_the_full_name_as_tooltip", () => {
  const long = "Weekend in Saint-Jean-de-Luz with the cousins and the dogs";
  renderWith(<Sidebar groups={[...groups, { ...groups[0], id: 9, name: long }]} currentId={null} me={me} collapsed={false} onToggle={() => {}} />, "/groups");
  const link = screen.getByRole("link", { name: new RegExp(long) });
  expect(link).toHaveAttribute("title", long);
  expect(within(link).getByText(long)).toHaveClass("truncate");
});

// 059 — the account area

test("test_account_area_shows_the_person_s_name", () => {
  show(null);
  const area = screen.getByTestId("sidebar-account");
  expect(within(area).getByTestId("sidebar-name")).toHaveTextContent("Ann Example");
  expect(within(area).getByTestId("sidebar-name")).toHaveAttribute("title", "Ann Example");
  expect(within(area).getByRole("link", { name: "Settings" })).toBeInTheDocument();
  expect(within(area).getByRole("button", { name: "Sign out" })).toBeInTheDocument();
});

test("test_sign_out_is_in_the_sidebar_and_uses_push_sign_out", async () => {
  vi.mocked(signOut).mockResolvedValueOnce();
  renderWith(
    <>
      <Sidebar groups={groups} currentId={1} me={me} collapsed={false} onToggle={() => {}} />
      <Where />
    </>,
    "/g/1/insights",
  );
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("/login"));
  expect(signOut).toHaveBeenCalledTimes(1);
});

test("test_sign_out_failure_is_shown_in_the_sidebar", async () => {
  vi.mocked(signOut).mockRejectedValueOnce(new Error("offline"));
  renderWith(
    <>
      <Sidebar groups={groups} currentId={1} me={me} collapsed={false} onToggle={() => {}} />
      <Where />
    </>,
    "/g/1/insights",
  );
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  expect(await within(screen.getByTestId("sidebar-account")).findByRole("alert")).toHaveTextContent("Could not sign out: offline.");
  expect(screen.getByTestId("where")).toHaveTextContent("/g/1/insights");
  expect(screen.getByRole("button", { name: "Sign out" })).toBeEnabled();
});

test("test_guest_sign_out_warns_first", async () => {
  vi.mocked(signOut).mockClear();
  vi.stubGlobal("fetch", vi.fn(async () => new Response("[]", { status: 200 })));
  renderWith(<Sidebar groups={groups} currentId={null} me={guest} collapsed={false} onToggle={() => {}} />, "/groups");
  expect(screen.getByTestId("sidebar-name")).toHaveTextContent("Guest");
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  const panel = await screen.findByRole("dialog", { name: "Sign out" });
  expect(panel).toHaveTextContent("You will lose access on this device");
  expect(signOut).not.toHaveBeenCalled();
  vi.unstubAllGlobals();
});

test("test_collapsed_account_area_keeps_sign_out", async () => {
  vi.mocked(signOut).mockClear();
  vi.mocked(signOut).mockResolvedValueOnce();
  show(null, true);
  const button = within(screen.getByTestId("sidebar-account")).getByRole("button", { name: "Sign out" });
  expect(button).toHaveAttribute("title", "Sign out");
  expect(within(button).getByText("Sign out")).toHaveClass("sr-only");
  fireEvent.click(button);
  await waitFor(() => expect(signOut).toHaveBeenCalledTimes(1));
});

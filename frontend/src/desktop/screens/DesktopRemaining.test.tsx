// Ticket 055: the remaining desktop screens — groups overview, Settings/Account sections and their
// editable tables, members, and the Insights drill-down redirects. Rendered through App so the
// route choice per layout is part of what is tested.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { useLocation } from "react-router-dom";

import App from "../../App";
import type { GroupDetail } from "../../api";
import { defaultsBody } from "../../lib/defaultSplits";
import { drillDownTarget } from "../insights/DrillDownRedirect";
import { resetWidth, setWidth } from "../testing";
import { makeGroup, mockApi, renderWith, tree, type Call, type Routes } from "../testkit";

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
const GUEST_ME = { ...ME, authenticated: false, profile: null, guest_memberships: [{ group_id: 1, member_id: 4 }] };

const LIST = [
  { id: 1, name: "Home", currency: "EUR", is_main: true, link_active: null, is_solo: false, member_count: 2, my_net_cents: 2500, last_activity: "2026-11-30" },
  { id: 2, name: "Rome", currency: "EUR", is_main: false, link_active: true, is_solo: false, member_count: 3, my_net_cents: -1234, last_activity: "2026-07-05" },
  { id: 3, name: "Me", currency: "CHF", is_main: false, link_active: true, is_solo: true, member_count: 1, my_net_cents: 0, last_activity: null },
];

const MEMBERS = [
  { id: 1, display_name: "Ann", profile_id: 1, is_guest: false, status: "joined" },
  { id: 2, display_name: "Bea", profile_id: 2, is_guest: false, status: "joined" },
  { id: 3, display_name: "Pia", profile_id: null, is_guest: true, status: "unclaimed" },
  { id: 4, display_name: "Gus", profile_id: null, is_guest: true, status: "guest" },
];

const RULE = { id: 7, match_text: "ESSELUNGA", category: 12, category_name: "Groceries", preset: "equal", params: {}, last_used_at: null };

function routes(over: Routes = {}, me: unknown = ME, group: GroupDetail = makeGroup({ members: MEMBERS } as Partial<GroupDetail>)): Routes {
  return {
    "GET /me": () => ({ json: me }),
    "GET /groups/": () => ({ json: LIST }),
    "GET /groups/1/": () => ({ json: group }),
    "GET /groups/2/": () => ({ json: { ...group, id: 2, name: "Rome", is_main: false, link_active: true } }),
    // The group that POST /groups/ makes; without it the list above would answer for it.
    "GET /groups/9/": () => ({ json: { ...group, id: 9, name: "Lisbon", is_main: false, link_active: true } }),
    // The longest matching prefix answers: without this line the group above is the "page" of expenses, and the list fails.
    "GET /groups/9/expenses/": () => ({ json: { count: 0, page: 1, month_totals: {}, summary: { count: 0, total_cents: 0, our_share_cents: 0 }, results: [] } }),
    "GET /categories/": () => ({ json: tree }),
    "GET /groups/1/category-defaults/": () => ({ json: { "11": { preset: "personal", params: {} } } }),
    "GET /groups/1/budgets/": () => ({ json: [{ id: 5, category: 12, category_label: "Food and drink › Groceries", amount_cents: 40000 }] }),
    "GET /groups/1/shop-rules/": () => ({ json: [RULE] }),
    "GET /groups/1/merchants/": () => ({ json: [] }),
    "GET /groups/1/bank-formats/": () => ({ json: [] }),
    "GET /groups/1/recurring/status/": () => ({ json: { last_run_at: null } }),
    "PATCH /groups/1/budgets/5/": () => ({ json: {} }),
    "PATCH /groups/1/shop-rules/7/": () => ({ json: RULE }),
    "PUT /groups/1/category-defaults/": () => ({ json: {} }),
    "POST /groups/1/members/": () => ({ status: 201, json: {} }),
    "POST /groups/": () => ({ status: 201, json: { ...makeGroup(), id: 9 } }),
    "POST /auth/logout": () => ({ json: {} }),
    ...over,
  };
}

function Where() {
  const l = useLocation();
  return <p data-testid="where">{l.pathname + l.search}</p>;
}

function renderApp(path: string, api: Routes, width = 1440): Call[] {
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

describe("groups overview (055 §2)", () => {
  it("shows every group with its marks, member count, my balance in words and last activity", async () => {
    renderApp("/groups", routes());
    // 056: the main group has its own table first, the others are Active (no section in this
    // older payload counts as active), newest activity first.
    const main = await screen.findByRole("table", { name: "Main group" });
    const active = screen.getByRole("table", { name: "Active groups" });
    const body = [main, active].flatMap((t) => within(t).getAllByRole("row").filter((r) => r.hasAttribute("data-row")));
    expect(body).toHaveLength(3);
    expect(within(body[0]).getByText("Main · Home", { selector: "span.rounded-pill" })).toBeInTheDocument();
    expect(within(body[0]).getByTestId("my-balance")).toHaveTextContent("you are owed 25.00");
    expect(within(body[1]).getByTestId("my-balance")).toHaveTextContent("you owe 12.34");
    expect(body[1]).toHaveTextContent("linked to Home");
    expect(within(body[1]).getByTestId("member-count")).toHaveTextContent("3");
    // a solo group has no balance: "—", never "settled up"
    expect(body[2]).toHaveTextContent("just you");
    expect(within(body[2]).queryByTestId("my-balance")).toBeNull();
    expect(body[2]).toHaveTextContent("—");
    expect(body[0]).toHaveTextContent("2026-11-30");
    expect(document.querySelector("[data-desktop-screen=groups]")).not.toBeNull();
  });

  it("New group in the side panel sends the phone sheet's body", async () => {
    const calls = renderApp("/groups", routes());
    fireEvent.click(await screen.findByRole("button", { name: "New group" }));
    const panel = await screen.findByRole("dialog", { name: "New group" });
    fireEvent.change(within(panel).getByLabelText("Name"), { target: { value: "Lisbon" } });
    fireEvent.change(within(panel).getByLabelText("Currency"), { target: { value: "CHF" } });
    fireEvent.click(within(panel).getByRole("button", { name: "Create group" }));
    await waitFor(() => expect(writes(calls, "POST", "/groups/")).toHaveLength(1));
    // has a main group: no as_main, exactly as the phone sheet
    expect(writes(calls, "POST", "/groups/")[0].body).toEqual({ name: "Lisbon", currency: "CHF" });
    await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("/g/9/expenses"));
    // Until the new group's list is drawn from its answer: leaving earlier hid that the answer was wrong.
    expect(await screen.findByText("No expenses yet")).toBeInTheDocument();
  });

  it("test_groups_header_has_no_sign_out", async () => {
    renderApp("/groups", routes());
    const screenEl = await waitFor(() => {
      const el = document.querySelector<HTMLElement>("[data-desktop-screen=groups]");
      expect(el).not.toBeNull();
      return el!;
    });
    await within(screenEl).findByRole("button", { name: "New group" });
    // 059: Sign out lives in the sidebar's account area only.
    expect(within(screenEl).queryByRole("button", { name: /Sign out/ })).toBeNull();
    expect(within(screen.getByRole("navigation", { name: "Sidebar" })).getByRole("button", { name: "Sign out" })).toBeInTheDocument();
  });

  it("a profile's sidebar Sign out signs out (033 signOut); a guest's opens the warning first", async () => {
    let calls = renderApp("/groups", routes());
    fireEvent.click(await screen.findByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(writes(calls, "POST", "/auth/logout")).toHaveLength(1));
    resetWidth();
    vi.unstubAllGlobals();
    document.body.innerHTML = "";

    calls = renderApp("/groups", routes({}, GUEST_ME));
    fireEvent.click(await screen.findByRole("button", { name: "Sign out" }));
    const panel = await screen.findByRole("dialog", { name: "Sign out" });
    expect(panel).toHaveTextContent("You will lose access on this device");
    expect(writes(calls, "POST", "/auth/logout")).toHaveLength(0);
  });

  it("the phone keeps its list page", async () => {
    renderApp("/groups", routes(), 390);
    expect(await screen.findByRole("heading", { name: "Groups" })).toBeInTheDocument();
    expect(screen.queryByRole("table", { name: "Groups" })).toBeNull();
  });
});

describe("settings (055 §3)", () => {
  it("the section follows the URL and the list writes it", async () => {
    renderApp("/g/1/settings?section=shop-rules", routes());
    expect(await screen.findByTestId("settings-section-shop-rules")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("settings-nav-budgets"));
    expect(await screen.findByTestId("settings-section-budgets")).toBeInTheDocument();
    expect(screen.getByTestId("where")).toHaveTextContent("/g/1/settings?section=budgets");
    expect(screen.getByTestId("settings-nav-budgets")).toHaveAttribute("aria-current", "page");
  });

  it("an unknown section shows the first one", async () => {
    renderApp("/g/1/settings?section=nope", routes());
    expect(await screen.findByTestId("settings-section-members")).toBeInTheDocument();
  });

  it("Budgets is listed in the main group only", async () => {
    renderApp("/g/1/settings", routes());
    expect(await screen.findByTestId("settings-nav-budgets")).toBeInTheDocument();
    resetWidth();
    vi.unstubAllGlobals();
    document.body.innerHTML = "";
    renderApp("/g/2/settings", routes());
    expect(await screen.findByTestId("settings-nav-members")).toBeInTheDocument();
    expect(screen.queryByTestId("settings-nav-budgets")).toBeNull();
  });

  it("/settings shows the app sections only (058: /account redirects there)", async () => {
    renderApp("/settings", routes());
    expect(await screen.findByTestId("settings-nav-account")).toBeInTheDocument();
    const keys = [...document.querySelectorAll("[data-testid^=settings-nav-]")].map((e) => e.getAttribute("data-testid")!.replace("settings-nav-", ""));
    expect(keys).toEqual(["account", "payment-details", "main-group", "categories", "bank-formats", "imports", "export", "danger"]);
  });

  it("a group's settings hold only the group's sections (058)", async () => {
    renderApp("/g/1/settings", routes());
    expect(await screen.findByTestId("settings-nav-members")).toBeInTheDocument();
    const keys = [...document.querySelectorAll("[data-testid^=settings-nav-]")].map((e) => e.getAttribute("data-testid")!.replace("settings-nav-", ""));
    expect(keys).not.toContain("imports");
    expect(keys).not.toContain("account");
    expect(screen.getByTestId("app-settings-link")).toHaveAttribute("href", "/settings");
  });

  it("a guest sees the group sections and no account section", async () => {
    renderApp("/g/1/settings", routes({}, GUEST_ME));
    expect(await screen.findByTestId("settings-nav-members")).toBeInTheDocument();
    expect(screen.queryByTestId("settings-nav-account")).toBeNull();
    expect(screen.queryByTestId("settings-nav-imports")).toBeNull();
    expect(screen.queryByTestId("settings-nav-budgets")).toBeNull();
  });
});

describe("editable settings tables (055 §3)", () => {
  async function editLimit(text: string) {
    fireEvent.doubleClick(await screen.findByRole("button", { name: "Edit Monthly limit of Food and drink › Groceries" }));
    const input = screen.getByRole("textbox", { name: "Monthly limit of Food and drink › Groceries" });
    fireEvent.change(input, { target: { value: text } });
    fireEvent.keyDown(input, { key: "Enter" });
  }

  it("a carry over tick shows at once, and goes back when saving fails", async () => {
    renderApp("/g/1/settings?section=budgets", routes({ "PATCH /groups/1/budgets/5/": () => ({ status: 409, json: { code: "conflict", detail: "try again" } }) }));
    const box = await screen.findByRole("checkbox", { name: "Carry over: Food and drink › Groceries" });
    fireEvent.click(box);
    expect(box).toBeChecked();
    expect(await screen.findByText("try again")).toBeInTheDocument();
    expect(box).not.toBeChecked();
  });

  it("a budget limit edited inline sends amount_cents", async () => {
    const calls = renderApp("/g/1/settings?section=budgets", routes());
    await editLimit("450");
    await waitFor(() => expect(writes(calls, "PATCH", "/groups/1/budgets/5/")).toHaveLength(1));
    expect(writes(calls, "PATCH", "/groups/1/budgets/5/")[0].body).toEqual({ amount_cents: 45000 });
  });

  it("an unparseable limit says Enter an amount and sends nothing", async () => {
    const calls = renderApp("/g/1/settings?section=budgets", routes());
    await editLimit("lots");
    expect(await screen.findByText("Enter an amount")).toBeInTheDocument();
    expect(writes(calls, "PATCH", "/groups/1/budgets/5/")).toHaveLength(0);
  });

  it("a refused limit shows the phone's words under the cell and keeps the editor", async () => {
    renderApp("/g/1/settings?section=budgets", routes({ "PATCH /groups/1/budgets/5/": () => ({ status: 400, json: { code: "invalid_amount", detail: "amount" } }) }));
    await editLimit("450");
    expect(await screen.findByText("Enter an amount above zero.")).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Monthly limit of Food and drink › Groceries" })).toHaveValue("450");
  });

  it("a shop rule's category edited inline sends the phone form's body", async () => {
    const calls = renderApp("/g/1/settings?section=shop-rules", routes());
    fireEvent.doubleClick(await screen.findByRole("button", { name: "Edit Category of ESSELUNGA" }));
    const combo = screen.getByRole("combobox", { name: "Category of ESSELUNGA" });
    fireEvent.change(combo, { target: { value: "Dining" } });
    fireEvent.keyDown(combo, { key: "Enter" });
    await waitFor(() => expect(writes(calls, "PATCH", "/groups/1/shop-rules/7/")).toHaveLength(1));
    // the phone RuleEditor sends match_text, category, preset and params together
    expect(writes(calls, "PATCH", "/groups/1/shop-rules/7/")[0].body).toEqual({ match_text: "ESSELUNGA", category: 11, preset: "equal", params: {} });
  });

  it("deleting a shop rule asks first; Cancel sends nothing", async () => {
    const calls = renderApp("/g/1/settings?section=shop-rules", routes());
    fireEvent.click(await screen.findByRole("button", { name: "Delete rule ESSELUNGA" }));
    const dialog = await screen.findByRole("alertdialog", { name: "Delete this shop rule?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(calls.filter((c) => c.method === "DELETE")).toHaveLength(0);
  });

  it("a default split chosen in the table sends the phone's PUT body", async () => {
    const calls = renderApp("/g/1/settings?section=default-splits", routes());
    const select = await screen.findByRole("combobox", { name: "Default split for Food and drink › Groceries" });
    fireEvent.change(select, { target: { value: "half" } });
    await waitFor(() => expect(writes(calls, "PUT", "/groups/1/category-defaults/")).toHaveLength(1));
    const stored = { "11": { preset: "personal", params: {} } } as never;
    expect(writes(calls, "PUT", "/groups/1/category-defaults/")[0].body).toEqual(defaultsBody(stored, 12, "half", 50));
    expect(writes(calls, "PUT", "/groups/1/category-defaults/")[0].body).toEqual({ "11": { preset: "personal", params: {} }, "12": { preset: "equal", params: {} } });
  });
});

describe("members (055 §4)", () => {
  it("shows each status in words and offers the invite link on a placeholder only", async () => {
    renderApp("/g/1/settings?section=members", routes());
    const table = await screen.findByRole("table", { name: "Members" });
    expect(within(table).getAllByTestId("member-status").map((e) => e.textContent)).toEqual(["Account", "Account", "Placeholder · not joined yet", "Guest (no account)"]);
    expect(within(table).getByText("(you)")).toBeInTheDocument();
    expect(within(table).getAllByRole("button", { name: /Copy invite link/ })).toHaveLength(1);
    expect(within(table).getByRole("button", { name: "Copy invite link for Pia" })).toBeInTheDocument();
    expect(screen.getByTestId("share-url")).toHaveTextContent("/join/tok");
  });

  it("Add person posts the name; a refusal is shown and the name kept", async () => {
    let calls = renderApp("/g/1/settings?section=members", routes());
    const form = await screen.findByRole("form", { name: "Add person" });
    fireEvent.change(within(form).getByRole("textbox"), { target: { value: "Pia" } });
    fireEvent.click(within(form).getByRole("button", { name: "Add" }));
    await waitFor(() => expect(writes(calls, "POST", "/groups/1/members/")).toHaveLength(1));
    expect(writes(calls, "POST", "/groups/1/members/")[0].body).toEqual({ display_name: "Pia" });
    await waitFor(() => expect(within(form).getByRole("textbox")).toHaveValue(""));
    resetWidth();
    vi.unstubAllGlobals();
    document.body.innerHTML = "";

    calls = renderApp("/g/1/settings?section=members", routes({ "POST /groups/1/members/": () => ({ status: 400, json: { code: "name_taken", detail: "That name is taken." } }) }));
    const again = await screen.findByRole("form", { name: "Add person" });
    fireEvent.change(within(again).getByRole("textbox"), { target: { value: "Bea" } });
    fireEvent.click(within(again).getByRole("button", { name: "Add" }));
    expect(await within(again).findByText("That name is taken.")).toBeInTheDocument();
    expect(within(again).getByRole("textbox")).toHaveValue("Bea");
  });

  it("a solo group shows the note that adding makes it shared", async () => {
    const solo = makeGroup({ is_solo: true } as Partial<GroupDetail>, ["Ann"]);
    renderApp("/g/1/settings?section=members", routes({}, ME, solo));
    const form = await screen.findByRole("form", { name: "Add person" });
    expect(form).toHaveTextContent("The group becomes shared. Past expenses stay yours.");
  });
});

describe("insights drill-down URLs on desktop (055 §6)", () => {
  it("a category drill-down opens the dashboard with the category panel", async () => {
    renderApp("/g/1/insights/category/7?view=month&period=2026-11", routes({ "GET /home/": () => ({ json: {} }), "GET /groups/1/analytics/": () => ({ json: { currency: "EUR", from: null, to: null, rows: [] } }) }));
    await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("/g/1/insights?view=month&period=2026-11&panel=category%3A7%3A%3Alines"));
  });

  it("the target keeps the period and adds the panel", () => {
    expect(drillDownTarget("1", new URLSearchParams("view=year&period=2026&trips=spread"), { kind: "category", id: "7", child: null, trips: "spread" })).toBe("/g/1/insights?view=year&period=2026&panel=category%3A7%3A%3Aspread");
    expect(drillDownTarget("1", new URLSearchParams("from=2026-07-01&to=2026-07-05"), { kind: "trip", id: "2", from: "2026-07-01", to: "2026-07-05" })).toBe("/g/1/insights?panel=trip%3A2%3A2026-07-01%3A2026-07-05");
    expect(drillDownTarget("1", new URLSearchParams("view=range&from=2026-03-01&to=2026-04-15"), null)).toBe("/g/1/insights?view=range&from=2026-03-01&to=2026-04-15");
  });

  it("the phone still renders the drill-down page", async () => {
    renderApp("/g/1/insights/category/7?view=month&period=2026-11", routes({ "GET /home/": () => ({ json: {} }), "GET /groups/1/analytics/": () => ({ json: { currency: "EUR", from: null, to: null, rows: [] } }) }), 390);
    await screen.findByRole("navigation", { name: "Group" });
    expect(screen.getByTestId("where")).toHaveTextContent("/g/1/insights/category/7?view=month&period=2026-11");
  });
});
